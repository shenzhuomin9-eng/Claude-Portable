#!/usr/bin/env node
// Claude Portable backend supervisor.
// One Windows-side process hosts the display bridge and the control console,
// and manages the per-instance runtime through short-lived Runner commands.
"use strict";
const fs=require("fs");
const path=require("path");
const os=require("os");
const net=require("net");
const crypto=require("crypto");
const {spawn,spawnSync,execFile}=require("child_process");
const {createDisplayServer}=require("./local_server");
const {createControlServer}=require("./control_server");

function argument(name,fallback=null){
 const index=process.argv.indexOf(name);
 if(index<0||index+1>=process.argv.length)return fallback;
 return process.argv[index+1];
}
const APP_ROOT=path.resolve(__dirname,"..");
const INSTANCE_ROOT=path.join(APP_ROOT,"instances");
const INSTANCE_NAME=String(argument("--instance","Claude-Portable"));
if(!/^Claude-Portable(-[A-Za-z0-9-]+)?$/.test(INSTANCE_NAME))throw new Error("Invalid instance name");
const MANIFEST_PATH=path.join(INSTANCE_ROOT,INSTANCE_NAME+".json");
const WEB_CONFIG_PATH=path.join(INSTANCE_ROOT,INSTANCE_NAME+"-web.json");
const BACKEND_CONFIG_PATH=path.join(INSTANCE_ROOT,INSTANCE_NAME+"-backend.json");
const RUNNER_PATH=path.join(APP_ROOT,"windows","Runner.ps1");
const MANIFEST=JSON.parse(fs.readFileSync(MANIFEST_PATH,"utf8").replace(/^\uFEFF/,""));
if(MANIFEST.schema!==1||MANIFEST.name!==INSTANCE_NAME){throw new Error("Invalid instance manifest");}
const DISPLAY_PORT=MANIFEST.port;
if(!Number.isInteger(DISPLAY_PORT)||DISPLAY_PORT<18775||DISPLAY_PORT>19775)throw new Error("Invalid display port");
const WSL_DISTRO=INSTANCE_NAME;
const LOG_DIR=path.join(process.env.LOCALAPPDATA||path.join(os.homedir(),"AppData","Local"),"ClaudePortable","logs");
fs.mkdirSync(LOG_DIR,{recursive:true});
const LOG_FILE=path.join(LOG_DIR,INSTANCE_NAME+"-backend.log");
const LOCK_PATH=path.join(INSTANCE_ROOT,INSTANCE_NAME+"-backend.lock.json");
const PARENT_PID=Number(argument("--parent-pid",0))||0;
const state={startedAt:Date.now(),appState:"starting",appReady:false,lastError:null,lastAction:null,displayRunning:false,controlRunning:false,tunnelRunning:false,tunnelPid:null};
let webConfig=null;
let backendConfig=null;
let display=null;
let control=null;
let tunnel=null;
let shuttingDown=false;
let actionChain=Promise.resolve();
let registeredCache={value:null,at:0};

function log(message){
 const line="["+new Date().toISOString()+"] "+message+"\n";
 try{
  if(fs.existsSync(LOG_FILE)&&fs.statSync(LOG_FILE).size>5*1024*1024){try{fs.renameSync(LOG_FILE,LOG_FILE+".1")}catch{}}
  fs.appendFileSync(LOG_FILE,line);
 }catch{}
 process.stdout.write(line);
}
function readJson(file,fallback=null){
 try{return JSON.parse(fs.readFileSync(file,"utf8").replace(/^\uFEFF/,""));}catch{return fallback;}
}
function writeJson(file,value){
 const temporary=file+".new";
 fs.mkdirSync(path.dirname(file),{recursive:true});
 fs.writeFileSync(temporary,JSON.stringify(value,null,2),{mode:0o600});
 fs.renameSync(temporary,file);
}
function randomHex(bytes=32){return crypto.randomBytes(bytes).toString("hex");}
function tail(value,limit=600){const text=String(value||"").trim();return text.length>limit?text.slice(-limit):text;}
function isLoopbackOrigin(value){
 try{const url=new URL(String(value));return ["127.0.0.1","localhost","::1"].includes(url.hostname);}catch{return false;}
}
function lanAddress(){
 const candidates=[];
 for(const list of Object.values(os.networkInterfaces()))for(const item of list||[]){
  if(item&&item.family==="IPv4"&&!item.internal&&item.address)candidates.push(item.address);
 }
 return candidates.find(value=>/^192\.168\.|^10\.|^172\.(1[6-9]|2\d|3[01])\./.test(value))||candidates[0]||"127.0.0.1";
}
function pidAlive(pid){
 try{process.kill(Number(pid),0);return true;}catch(error){return error&&error.code==="EPERM";}
}
function parseLastJson(text){
 for(const line of String(text||"").split(/\r?\n/).reverse()){
  const trimmed=line.trim();
  if(trimmed.startsWith("{")){try{return JSON.parse(trimmed);}catch{}}
 }
 return null;
}
function ensureWebConfig(){
 let value=readJson(WEB_CONFIG_PATH);
 if(!value||value.schema!==1)value={schema:1,name:INSTANCE_NAME};
 let changed=false;
 if(!value.bindHost){value.bindHost="127.0.0.1";changed=true;}
 if(!value.accessToken||String(value.accessToken).length<6){value.accessToken=randomHex();changed=true;}
 if(!value.localBootstrap||String(value.localBootstrap).length<16){value.localBootstrap=randomHex();changed=true;}
 if(!value.publicOrigin){value.publicOrigin="http://127.0.0.1:"+DISPLAY_PORT;changed=true;}
 if(!value.mode){value.mode=isLoopbackOrigin(value.publicOrigin)?"local":"remote";changed=true;}
 if(!value.accessToken||String(value.accessToken).length<6){value.accessToken=randomHex(12);changed=true;}
 if(!value.sessionKey||!/^[a-fA-F0-9]{64}$/.test(String(value.sessionKey))){value.sessionKey=randomHex();changed=true;}
 if(value.trustProxy!==true){value.trustProxy=true;changed=true;}
 if(value.name!==INSTANCE_NAME||value.schema!==1){value.name=INSTANCE_NAME;value.schema=1;changed=true;}
 if(changed)writeJson(WEB_CONFIG_PATH,value);
 return value;
}
function portFree(port){
 return new Promise(resolve=>{
  const server=net.createServer();
  server.once("error",()=>resolve(false));
  server.once("listening",()=>server.close(()=>resolve(true)));
  server.listen(port,"127.0.0.1");
 });
}
async function allocateControlPort(){
 const used=new Set([Number(DISPLAY_PORT)]);
 for(const entry of fs.readdirSync(INSTANCE_ROOT,{withFileTypes:true})){
  if(!entry.isFile()||!entry.name.endsWith(".json"))continue;
  const value=readJson(path.join(INSTANCE_ROOT,entry.name));
  if(!value)continue;
  if(Number.isInteger(value.port))used.add(value.port);
  if(Number.isInteger(value.controlPort))used.add(value.controlPort);
 }
 for(let port=19776;port<=20775;port++){
  if(used.has(port))continue;
  if(await portFree(port))return port;
 }
 throw new Error("No free control port in 19776..20775");
}
async function ensureBackendConfig(){
 let value=readJson(BACKEND_CONFIG_PATH);
 if(!value||value.schema!==1)value={schema:1,name:INSTANCE_NAME};
 if(!Number.isInteger(value.controlPort)||value.controlPort<19776||value.controlPort>20775||!(await portFree(value.controlPort))){
  value.controlPort=await allocateControlPort();
 }
 if(typeof value.autoStartApp!=="boolean")value.autoStartApp=true;
 if(!value.tunnel||typeof value.tunnel!=="object")value.tunnel={enabled:false,command:"",args:[],cwd:""};
 value.schema=1;value.name=INSTANCE_NAME;value.updatedAt=new Date().toISOString();
 writeJson(BACKEND_CONFIG_PATH,value);
 return value;
}
function acquireLock(){
 if(fs.existsSync(LOCK_PATH)){
  const old=readJson(LOCK_PATH,{});
  if(old.pid&&pidAlive(old.pid)){
   log("Another backend instance is already running (pid "+old.pid+"); exiting.");
   process.exit(0);
  }
  try{fs.unlinkSync(LOCK_PATH);}catch{}
 }
 writeJson(LOCK_PATH,{pid:process.pid,startedAt:new Date().toISOString(),name:INSTANCE_NAME});
}
function releaseLock(){
 try{
  const value=readJson(LOCK_PATH,{});
  if(value&&value.pid===process.pid)fs.unlinkSync(LOCK_PATH);
 }catch{}
}
function runRunner(args,timeoutMs){
 return new Promise(resolve=>{
  const powershell=path.join(process.env.SystemRoot||"C:\\Windows","System32","WindowsPowerShell","v1.0","powershell.exe");
  const child=spawn(powershell,["-NoProfile","-ExecutionPolicy","Bypass","-File",RUNNER_PATH,...args],{windowsHide:true,stdio:["ignore","pipe","pipe"]});
  let out="",err="",finished=false;
  const finish=code=>{
   if(finished)return;
   finished=true;clearTimeout(timer);
   resolve({code,out,err});
  };
  const timer=setTimeout(()=>{try{child.kill();}catch{}finish(-1);},timeoutMs);
  child.stdout.on("data",chunk=>{out+=chunk;if(out.length>200000)out=out.slice(-200000);});
  child.stderr.on("data",chunk=>{err+=chunk;if(err.length>100000)err=err.slice(-100000);});
  child.on("error",error=>{err+=String(error&&error.message||error);finish(-1);});
  child.on("exit",code=>finish(code));
 });
}
function runWsl(args,timeoutMs){
 return new Promise(resolve=>{
  const wsl=path.join(process.env.SystemRoot||"C:\\Windows","System32","wsl.exe");
  const child=spawn(wsl,args,{windowsHide:true,stdio:["ignore","pipe","pipe"]});
  let out="",err="",finished=false;
  const finish=code=>{
   if(finished)return;
   finished=true;clearTimeout(timer);
   resolve({code,out,err});
  };
  const timer=setTimeout(()=>{try{child.kill();}catch{}finish(-1);},timeoutMs);
  child.stdout.on("data",chunk=>{out+=chunk;if(out.length>200000)out=out.slice(-200000);});
  child.stderr.on("data",chunk=>{err+=chunk;if(err.length>100000)err=err.slice(-100000);});
  child.on("error",error=>{err+=String(error&&error.message||error);finish(-1);});
  child.on("exit",code=>finish(code));
 });
}
function runWslInput(args,input,timeoutMs){
 return new Promise(resolve=>{
  const wsl=path.join(process.env.SystemRoot||"C:\\Windows","System32","wsl.exe");
  const child=spawn(wsl,args,{windowsHide:true,stdio:["pipe","pipe","pipe"]});
  let out="",err="",finished=false;
  const finish=code=>{
   if(finished)return;
   finished=true;clearTimeout(timer);
   resolve({code,out,err});
  };
  const timer=setTimeout(()=>{try{child.kill();}catch{}finish(-1);},timeoutMs);
  child.stdout.on("data",chunk=>{out+=chunk;if(out.length>200000)out=out.slice(-200000);});
  child.stderr.on("data",chunk=>{err+=chunk;if(err.length>100000)err=err.slice(-100000);});
  child.stdin.on("error",()=>{});
  child.on("error",error=>{err+=String(error&&error.message||error);finish(-1);});
  child.on("exit",code=>finish(code));
  try{child.stdin.end(String(input||""));}catch{finish(-1);}
 });
}
let runtimeCache={at:0,value:null};
async function getRuntimeStatus(force=false){
 const now=Date.now();
 if(!force&&runtimeCache.value&&now-runtimeCache.at<10000)return runtimeCache.value;
 const result=await runWsl(["-d",WSL_DISTRO,"-u","root","--exec","python3","-I","/opt/claude-portable/entry.py","status"],8000);
 const value=result.code===0?parseLastJson(result.out):null;
 runtimeCache={at:now,value};
 return value;
}
function runtimeApplicationRunning(value){
 return !!(value&&value.session&&value.session.application_running);
}
function runtimeApplicationReady(value){
 return !!(value&&value.session&&value.session.application_ready);
}
function claudeRunningError(){
 return new Error("请先在 Claude 中保存并正常退出，再更新 Claude。");
}
function withAction(kind,fn){
 const run=actionChain.then(async()=>{
  state.lastAction=kind;
  try{return await fn();}
  finally{state.lastAction=null;}
 });
 actionChain=run.catch(()=>{});
 return run;
}
async function isRegistered(){
 const now=Date.now();
 if(registeredCache.value!==null&&now-registeredCache.at<10000)return registeredCache.value;
 registeredCache={value:await new Promise(resolve=>{
  execFile(path.join(process.env.SystemRoot||"C:\\Windows","System32","reg.exe"),["query","HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Lxss","/s","/v","DistributionName"],{windowsHide:true,timeout:5000},(error,stdout)=>{
   if(error)return resolve(null);
   resolve(String(stdout).toLowerCase().includes(WSL_DISTRO.toLowerCase()));
  });
 }),at:now};
 return registeredCache.value;
}
function anchorStatus(){
 const record=readJson(path.join(INSTANCE_ROOT,INSTANCE_NAME+"-anchor.json"),null);
 return {pid:record&&record.pid||null,alive:!!(record&&record.pid&&pidAlive(record.pid))};
}
async function getStatus(){
 const anchor=anchorStatus();
 const runtime=MANIFEST.configured&&!state.lastAction&&(anchor.alive||state.appState==="ready")?await getRuntimeStatus():null;
 if(runtime&&runtime.session){
  if(runtimeApplicationRunning(runtime)){
   state.appReady=runtimeApplicationReady(runtime);
   state.appState=state.appReady?"ready":"starting";
  }else if(state.appState==="ready"||state.appState==="failed"||state.appState==="stopped"){
   state.appReady=false;
   if(state.appState==="ready")state.appState="stopped";
  }
 }
 return {
  name:INSTANCE_NAME,
  pid:process.pid,
  uptimeSeconds:Math.round((Date.now()-state.startedAt)/1000),
  displayPort:DISPLAY_PORT,
  controlPort:backendConfig.controlPort,
  displayRunning:!!display&&state.displayRunning,
  controlRunning:!!control&&state.controlRunning,
  appReady:!!state.appReady,
  appState:state.appState,
  lastError:state.lastError,
  lastAction:state.lastAction,
  configured:!!MANIFEST.configured,
  edition:"friend",
  expectedExit:MANIFEST.expectedExit||null,
  timezone:MANIFEST.timezone||null,
  workspace:MANIFEST.workspacePath||null,
  webOrigin:webConfig?webConfig.publicOrigin:null,
  remoteUrl:webConfig&&!isLoopbackOrigin(webConfig.publicOrigin)?webConfig.publicOrigin:null,
  registered:await isRegistered(),
  anchor:anchor,
  tunnel:{enabled:!!(backendConfig.tunnel&&backendConfig.tunnel.enabled),running:!!state.tunnelRunning,pid:state.tunnelPid}
 };
}
async function startApp(){
 return withAction("start",async()=>{
  if(!MANIFEST.configured)throw new Error("请先完成代理与地区配置。");
  state.appState="starting";state.lastError=null;
  log("Starting Claude runtime...");
  let result=await runRunner(["-Command","start","-Name",INSTANCE_NAME,"-BackendMode"],180000);
  let failureText=tail(result.err||result.out,800);
  if(result.code!==0&&(result.code===-1||/Linux operation failed \(-1\)|WSL_E_UNEXPECTED/.test(failureText))){
   log("Transient WSL failure; retrying startup once...");
   await new Promise(resolve=>setTimeout(resolve,2000));
   result=await runRunner(["-Command","start","-Name",INSTANCE_NAME,"-BackendMode"],180000);
   failureText=tail(result.err||result.out,800);
  }
  if(result.code!==0){
   state.appState="failed";state.appReady=false;
   state.lastError=failureText;
   log("Claude runtime failed: "+state.lastError);
   throw new Error(state.lastError||"Claude 运行环境启动失败。");
  }
  state.appState="ready";state.appReady=true;state.lastError=null;
  runtimeCache={at:0,value:null};
  log("Claude runtime ready.");
  return getStatus();
 });
}
async function stopApp(){
 return withAction("stop",async()=>{
  state.appState="stopping";state.lastError=null;
  log("Stopping Claude runtime...");
  const result=await runRunner(["-Command","stop","-Name",INSTANCE_NAME],90000);
  const runtime=await getRuntimeStatus(true);
  if(runtimeApplicationRunning(runtime)){
   state.appReady=true;state.appState="failed";
   state.lastError="请先在 Claude 中保存并正常退出，再停止后台。系统不会强制结束 Claude 以免丢失内容。";
   log("Claude runtime is still running after stop (exit "+result.code+").");
   throw new Error(state.lastError);
  }
  state.appReady=false;state.appState=result.code===0?"stopped":"failed";
  if(result.code!==0)state.lastError=tail(result.err||result.out,800);
  log("Claude runtime stopped (exit "+result.code+").");
  return getStatus();
 });
}
async function restartApp(){
 await stopApp();
 return startApp();
}
async function getClaudeVersion(){
 if(!MANIFEST.configured)return {supported:true,installed:null,candidate:null};
 const installedResult=await runWsl(["-d",WSL_DISTRO,"-u","root","--exec","dpkg-query","-W","-f=${Version}","claude-desktop"],10000);
 const targetResult=await runWsl(["-d",WSL_DISTRO,"-u","root","--exec","cat","/var/lib/claude-portable/claude-version-target.txt"],10000);
 const installed=installedResult.code===0?installedResult.out.trim():"";
 const candidate=targetResult.code===0?targetResult.out.trim():"";
 return {supported:true,installed:installed||null,candidate:candidate||null};
}
async function updateClaude(){
 return withAction("claude-update",async()=>{
  const runtime=await getRuntimeStatus(true);
  const running=runtimeApplicationRunning(runtime);
  if(running||(runtime===null&&state.appReady)){
   state.appReady=running&&runtimeApplicationReady(runtime);
   throw claudeRunningError();
  }
  log("Installing bundled Claude Desktop package...");
  const result=await runWsl(["-d",WSL_DISTRO,"-u","root","--exec","python3","-I","/opt/claude-portable/update_app.py"],180000);
  if(result.code===-1)throw new Error("更新超时：系统运行环境无响应。请关闭其他 WSL 管理工具后重试，必要时重启电脑。");
  if(result.code!==0){
   const parsed=parseLastJson(result.out);
   if(parsed&&parsed.error==="claude_running")throw claudeRunningError();
   const updateMessages={bundled_package_missing:"安装包缺少内置 Claude 组件，请重新安装。",version_mismatch:"Claude 版本校验失败，请重试或重新安装。",package_install_failed:"Claude 组件安装失败，请检查磁盘空间与系统状态后重试。"};
   if(parsed&&parsed.error&&updateMessages[parsed.error])throw new Error(updateMessages[parsed.error]);
   throw new Error("安装 Claude 失败："+tail(result.err||result.out,1600));
  }
  const version=await getClaudeVersion();
  log("Claude Desktop updated: "+(version.installed||"unknown")+".");
  return {ok:true,version,output:tail(result.out,1600)};
 });
}
async function updateProxy(content){
 return withAction("proxy",async()=>{
  if(typeof content!=="string"||!content.trim())throw new Error("代理内容为空。");
  if(content.length>2*1024*1024)throw new Error("代理内容过大。");
  const yaml=/^\s*(proxies|proxy-groups|mixed-port|rules|dns|profile)\s*:/m.test(content)||/proxies\s*:/.test(content);
  const temporary=path.join(os.tmpdir(),"cp-proxy-"+process.pid+"-"+Date.now()+(yaml?".yaml":".txt"));
  try{
   fs.writeFileSync(temporary,content,{mode:0o600});
   log("Updating proxy configuration...");
   const result=await runRunner(["-Command","update-proxy","-Name",INSTANCE_NAME,"-ProxyFile",temporary,"-BackendMode"],300000);
   if(result.code!==0){
    state.lastError=tail(result.err||result.out,800);
    throw new Error(state.lastError||"代理更新失败。");
   }
   state.lastError=null;state.appState="ready";state.appReady=true;
   log("Proxy configuration updated.");
   return {ok:true,output:tail(result.out,1200),status:await getStatus()};
  }finally{
   try{fs.unlinkSync(temporary);}catch{}
  }
 });
}
async function runDoctor(){
 return withAction("doctor",async()=>{
  log("Running self-check...");
  const result=await runRunner(["-Command","doctor","-Name",INSTANCE_NAME],180000);
  const output=tail((result.out||"")+"\n"+(result.err||""),4000);
  if(result.code!==0)state.lastError=tail(result.err||result.out,800);
  log("Self-check finished (exit "+result.code+").");
  return {ok:result.code===0,output,status:await getStatus()};
 });
}
async function restartDisplay(){
 if(display){try{await display.close();}catch{}display=null;state.displayRunning=false;}
 webConfig=ensureWebConfig();
 display=createDisplayServer({manifest:MANIFEST,config:webConfig,rootDir:__dirname});
 await display.listen();
 state.displayRunning=true;
 log("Display bridge listening on "+(webConfig.bindHost||"127.0.0.1")+":"+DISPLAY_PORT+".");
}
async function rotateDisplayToken(){
 return withAction("rotate",async()=>{
  webConfig=ensureWebConfig();
  webConfig.accessToken=randomHex();
  webConfig.passwordFormat="key";
  webConfig.sessionKey=randomHex();
  writeJson(WEB_CONFIG_PATH,webConfig);
  await restartDisplay();
  log("Display access token rotated.");
  return {token:webConfig.accessToken};
 });
}
async function setDisplayPassword(password){
 return withAction("password",async()=>{
  if(typeof password!=="string"||!/^[^\s]{6,64}$/.test(password))throw new Error("访问密码需要 6 到 64 个非空白字符。");
  webConfig=ensureWebConfig();
  webConfig.accessToken=password;
  webConfig.passwordFormat="plain";
  webConfig.sessionKey=randomHex();
  writeJson(WEB_CONFIG_PATH,webConfig);
  await restartDisplay();
  log("Display password updated.");
  return {token:webConfig.accessToken,status:await getStatus()};
 });
}
async function setPublicOrigin(origin){
 return withAction("origin",async()=>{
  if(typeof origin!=="string"||!origin.trim())throw new Error("访问地址为空。");
  const value=new URL(origin.trim());
  if(!["http:","https:"].includes(value.protocol)||value.username||value.password||value.search||value.hash||value.pathname!=="/")throw new Error("访问地址必须是无路径的 http(s) 地址。");
  webConfig=ensureWebConfig();
  if(value.protocol!=="https:"&&!isLoopbackOrigin(value.href)&&webConfig.allowInsecureHttp!==true)throw new Error("远程访问地址必须使用 HTTPS。");
  webConfig.publicOrigin=value.origin;
  webConfig.mode=isLoopbackOrigin(value.href)?"local":"remote";
  writeJson(WEB_CONFIG_PATH,webConfig);
  await restartDisplay();
  log("Public origin updated: "+value.origin);
  return {publicOrigin:webConfig.publicOrigin,status:await getStatus()};
 });
}
function edgePath(){
 const candidates=[path.join(process.env["ProgramFiles(x86)"]||"","Microsoft","Edge","Application","msedge.exe"),path.join(process.env.ProgramFiles||"","Microsoft","Edge","Application","msedge.exe")];
 return candidates.find(candidate=>candidate&&fs.existsSync(candidate))||null;
}
function sleepSync(ms){try{Atomics.wait(new Int32Array(new SharedArrayBuffer(4)),0,0,Math.max(0,Number(ms)||0));}catch{}}
function closeDisplayWindows(profile){
 if(!profile)return;
 const escaped=String(profile).replace(/'/g,"''");
 const script="Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | Where-Object { $_.CommandLine -like '*"+escaped+"*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }";
 try{spawnSync("powershell.exe",["-NoProfile","-NonInteractive","-Command",script],{windowsHide:true,timeout:5000});}catch{}
 sleepSync(900);
}
function openEdgeApp(url,profileSuffix){
 const edge=edgePath();
 if(!edge){
  spawn("cmd.exe",["/c","start","",url],{windowsHide:true,detached:true,stdio:"ignore"}).unref();
  return {opened:true,edge:false};
 }
 const profile=path.join(process.env.LOCALAPPDATA||os.homedir(),"ClaudePortable","profiles",INSTANCE_NAME+"-"+profileSuffix);
 fs.mkdirSync(profile,{recursive:true});
 closeDisplayWindows(profile);
 const args=[
  "--app="+url,
  "--window-size=1280,720","--window-position=80,40",
  "--user-data-dir="+profile,
  "--no-first-run","--no-default-browser-check","--disable-extensions","--disable-translate",
  "--disable-component-update","--no-restore-last-session","--disable-session-crashed-bubble",
  "--disable-backgrounding-occluded-windows","--disable-renderer-backgrounding","--disable-background-timer-throttling",
  "--disable-features=CalculateNativeWinOcclusion,Translate,msEdgeComposeInlineStartWriting,msEdgeComposeInlineMiniMenu,msEdgeComposeInlineNewUX,msEdgeComposeInlineMonotoneWithTooltip,msEdgeComposeInlineRewriteKeyboardSelectionEntry,msEdgeComposeInlineRewriteMouseSelectionEntry,msEdgeWritingAssist,msEdgeInlineWritingAssistant,msEdgeInlineCompose,msEdgeHub,msEdgeSidebarV2,msEdgeFre,ComposeCopilot,msCompose,msEditor",
  "--proxy-server=http://127.0.0.1:9","--proxy-bypass-list=127.0.0.1"
 ];
 const child=spawn(edge,args,{windowsHide:false,detached:true,stdio:"ignore"});
 child.unref();
 fitEdgeWindow(child.pid);
 return {opened:true,edge:true};
}
function fitEdgeWindow(pid){
 if(!Number.isInteger(pid)||pid<=0)return;
 const script="$ErrorActionPreference='SilentlyContinue'; Add-Type @'\n"+
  "using System; using System.Runtime.InteropServices;\n"+
  "public class CPFit { [DllImport(\"user32.dll\")] public static extern bool ShowWindow(IntPtr h,int n); [DllImport(\"user32.dll\")] public static extern bool SetWindowPos(IntPtr h,IntPtr a,int x,int y,int cx,int cy,uint f); }\n"+
  "'@; for($i=0;$i -lt 20;$i++){ $p=Get-Process -Id "+String(pid)+" -ErrorAction SilentlyContinue; if($p){$p.Refresh(); $h=$p.MainWindowHandle; if($h -ne 0){[CPFit]::ShowWindow($h,9)|Out-Null; [CPFit]::SetWindowPos($h,[IntPtr]::Zero,80,40,1280,720,0x0040)|Out-Null; break}} Start-Sleep -Milliseconds 200 }";
 try{spawn("powershell.exe",["-NoProfile","-NonInteractive","-Command",script],{windowsHide:true,stdio:"ignore"}).unref();}catch{}
}
function openDisplay(){
 if(!state.appReady)throw new Error("请先启动 Claude 后台。");
 webConfig=ensureWebConfig();
 const url="http://127.0.0.1:"+DISPLAY_PORT+"/index.html?path=/xpra&clipboard=false&sharing=true&steal=true&sound=false&printing=false&file_transfer=false&keyboard=false&encoding=rgb24&remote_logging=false&reconnect=false&mode=claude&local="+encodeURIComponent(webConfig.localBootstrap);
 return openEdgeApp(url,"edge");
}
async function launchApp(){
 const current=await getStatus();
 if(!current.appReady)await startApp();
 return openDisplay();
}
async function launchBrowser(){
 const result=await runWsl(["-d",WSL_DISTRO,"-u","root","--exec","python3","-I","/opt/claude-portable/browser_launch.py"],45000);
 if(result.code!==0){
  log("Dedicated browser launch failed: "+tail(result.err||result.out,800));
  const parsed=parseLastJson(result.out);
  const code=parsed&&parsed.error?String(parsed.error):"";
  if(code==="network_channel_not_ready")throw new Error("专用网络通道尚未就绪，请先启动后台并稍候重试。");
  if(code==="windows_display_not_ready")throw new Error("系统显示环境未就绪，请先启动后台或重启电脑后重试。");
  if(code==="browser_not_installed")throw new Error("专用浏览器组件缺失，请重新安装。");
  throw new Error("专用浏览器启动失败，请稍后重试。");
 }
 log("Dedicated browser window requested.");
 return {ok:true};
}
async function setBrowserClipboard(text,quiet=false){
 if(typeof text!=="string"||!text)throw new Error("剪贴板内容为空。");
 if(Buffer.byteLength(text,"utf8")>1024*1024)throw new Error("剪贴板内容超过 1 MB。");
 const result=await runWslInput(["-d",WSL_DISTRO,"-u","root","--exec","python3","-I","/opt/claude-portable/browser_clipboard.py"],text,20000);
 if(result.code!==0){
  log("Browser clipboard sync failed: "+tail(result.err||result.out,600));
  if(/clipboard_unavailable/.test(String(result.out)+String(result.err)))throw new Error("专用浏览器剪贴板组件未安装，请更新或重新安装后重试。");
  throw new Error("同步到专用浏览器失败，请重试。");
 }
 if(!quiet)log("Browser clipboard synced.");
 return {ok:true,bytes:Buffer.byteLength(text,"utf8")};
}
function openWorkspace(){
 const workspace=MANIFEST.workspacePath||path.join(path.dirname(MANIFEST.directory||APP_ROOT),"workspace");
 if(!fs.existsSync(workspace))fs.mkdirSync(workspace,{recursive:true});
 spawn("explorer.exe",[workspace],{windowsHide:false,detached:true,stdio:"ignore"}).unref();
 return {opened:true,workspace};
}
function startTunnel(){
 const config=backendConfig.tunnel||{};
 if(!config.enabled||!config.command||tunnel)return;
 try{
  const child=spawn(config.command,Array.isArray(config.args)?config.args:[],{cwd:config.cwd||APP_ROOT,windowsHide:true,stdio:"ignore"});
  tunnel=child;state.tunnelRunning=true;state.tunnelPid=child.pid||null;
  log("Tunnel started (pid "+child.pid+").");
  child.on("exit",code=>{
   tunnel=null;state.tunnelRunning=false;state.tunnelPid=null;
   log("Tunnel exited (code "+code+").");
   if(!shuttingDown&&backendConfig.tunnel&&backendConfig.tunnel.enabled)setTimeout(startTunnel,5000).unref();
  });
 }catch(error){log("Tunnel start failed: "+(error.message||error));}
}
function stopTunnel(){
 if(tunnel){try{tunnel.kill();}catch{}tunnel=null;}
 state.tunnelRunning=false;state.tunnelPid=null;
}
function getDisplayToken(){
 webConfig=ensureWebConfig();
 return {token:webConfig.accessToken,localBootstrap:webConfig.localBootstrap,publicOrigin:webConfig.publicOrigin};
}
function getConfig(){
 return {displayPort:DISPLAY_PORT,controlPort:backendConfig.controlPort,bindHost:webConfig.bindHost||"127.0.0.1",lanAddress:lanAddress(),publicOrigin:webConfig.publicOrigin,autoStartApp:backendConfig.autoStartApp,tunnel:!!(backendConfig.tunnel&&backendConfig.tunnel.enabled),workspace:MANIFEST.workspacePath||null,edition:"friend",supportsProxy:true,supportsBrowser:true,supportsAccessInfo:false};
}
async function setConfig(body){
 if(!body||typeof body!=="object")throw new Error("配置无效。");
 let restart=false;
 if(typeof body.publicOrigin==="string"&&body.publicOrigin.trim()&&body.publicOrigin.trim()!==webConfig.publicOrigin){
  await setPublicOrigin(body.publicOrigin);restart=true;
 }
 if(typeof body.autoStartApp==="boolean"&&body.autoStartApp!==backendConfig.autoStartApp){
  backendConfig.autoStartApp=body.autoStartApp;writeJson(BACKEND_CONFIG_PATH,backendConfig);
 }
 return {restart,config:getConfig()};
}
function getLogs(tailLines=200){
 const count=Math.max(1,Math.min(2000,Number(tailLines)||200));
 try{
  const lines=fs.readFileSync(LOG_FILE,"utf8").split(/\r?\n/);
  return {text:lines.slice(-count).join("\n"),file:LOG_FILE};
 }catch{return {text:"",file:LOG_FILE};}
}
async function shutdown(exitCode=0){
 if(shuttingDown)return;
 shuttingDown=true;
 log("Backend shutdown requested.");
 stopTunnel();
 try{if(control)await control.close();}catch{}
 try{if(display)await display.close();}catch{}
 try{await runRunner(["-Command","stop","-Name",INSTANCE_NAME],60000);}catch{}
 releaseLock();
 process.exit(exitCode);
}
async function main(){
 acquireLock();
 backendConfig=await ensureBackendConfig();
 webConfig=ensureWebConfig();
 if(!MANIFEST.configured||!backendConfig.autoStartApp)state.appState="stopped";
 log("Backend starting for "+INSTANCE_NAME+" (display "+DISPLAY_PORT+", control "+backendConfig.controlPort+").");
 control=createControlServer({manifest:MANIFEST,backend:api,controlPort:backendConfig.controlPort,rootDir:__dirname,log});
 await control.listen();
 state.controlRunning=true;
 await restartDisplay();
 if(backendConfig.autoStartApp&&MANIFEST.configured){
  setTimeout(()=>{startApp().catch(error=>log("Startup Claude failure: "+(error.message||error)));},100);
 }
 startTunnel();
 if(PARENT_PID){
  setInterval(()=>{if(!pidAlive(PARENT_PID)){log("Parent host exited; stopping backend.");shutdown(0);}},5000).unref();
 }
 log("Backend ready.");
}
const api={
 getStatus,startApp,stopApp,restartApp,launchApp,launchBrowser,setBrowserClipboard,updateProxy,runDoctor,rotateDisplayToken,setDisplayPassword,setPublicOrigin,
 getClaudeVersion,updateClaude,
 getDisplayToken,getConfig,setConfig,getLogs,openDisplay,openWorkspace,startTunnel,stopTunnel,shutdown,restartDisplay
};
process.on("SIGINT",()=>shutdown(0));
process.on("SIGTERM",()=>shutdown(0));
process.on("SIGBREAK",()=>shutdown(0));
process.on("exit",releaseLock);
main().catch(error=>{log("Backend fatal: "+(error.stack||error.message||error));releaseLock();process.exit(1);});
