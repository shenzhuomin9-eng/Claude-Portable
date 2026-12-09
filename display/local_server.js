// Claude display bridge. Loopback listener; optional authenticated remote profile.
// Exported as a factory so backend.js can host it inside one supervisor process.
"use strict";
const http=require("http"),fs=require("fs"),path=require("path"),crypto=require("crypto"),{spawn}=require("child_process");

function createDisplayServer(options){
 const manifest=options.manifest;
 const config=options.config||{};
 const ROOT=options.rootDir||__dirname;
 if(!manifest||manifest.schema!==1||!/^Claude-Portable(-[A-Za-z0-9-]+)?$/.test(manifest.name)||!Number.isInteger(manifest.port)||manifest.port<18775||manifest.port>19775)throw new Error("Invalid instance manifest");
 const FILES_SUPPORTED=true;
 const WWW=path.join(ROOT,"www"),HOST="127.0.0.1",PORT=manifest.port,ORIGIN="http://"+HOST+":"+PORT;
 const BIND=String(config.bindHost||HOST);
 if(!["127.0.0.1","::1","0.0.0.0"].includes(BIND))throw new Error("Invalid web bind host");
 const ALLOW_ANY_HOST=config.allowAnyHost===true;
 const ALLOW_INSECURE_HTTP=config.allowInsecureHttp===true;
 let PUBLIC_ORIGIN=null;
 if(config.publicOrigin){
  let parsed;try{parsed=new URL(String(config.publicOrigin));}catch{throw new Error("Invalid public origin");}
  if(!["http:","https:"].includes(parsed.protocol)||parsed.username||parsed.password||parsed.search||parsed.hash||parsed.pathname!=="/")throw new Error("Invalid public origin");
  if(parsed.protocol!=="https:"&&!["127.0.0.1","localhost","::1"].includes(parsed.hostname)&&!ALLOW_INSECURE_HTTP)throw new Error("Remote origin must use HTTPS");
  PUBLIC_ORIGIN=parsed;
 }
 const REMOTE_MODE=config.mode==="remote"||!!(PUBLIC_ORIGIN&&!["127.0.0.1","localhost","::1"].includes(PUBLIC_ORIGIN.hostname));
 const ACCESS_TOKEN=typeof config.accessToken==="string"?config.accessToken.trim():"";
 const LOCAL_BOOTSTRAP=typeof config.localBootstrap==="string"&&config.localBootstrap.trim().length>=16?config.localBootstrap.trim():"";
 // A normal password is allowed; it does not have to be a 64-character key.
 const AUTH_REQUIRED=ACCESS_TOKEN.length>=6;
 if(REMOTE_MODE&&!AUTH_REQUIRED&&config.allowNoAuth!==true)throw new Error("Remote access requires an access token");
 const ALLOWED_HOSTS=new Set([HOST+":"+PORT,"localhost:"+PORT]);
 const ALLOWED_ORIGINS=new Set([ORIGIN,"http://localhost:"+PORT]);
 if(PUBLIC_ORIGIN){
  ALLOWED_HOSTS.add(PUBLIC_ORIGIN.host.toLowerCase());
  ALLOWED_HOSTS.add(PUBLIC_ORIGIN.hostname.toLowerCase());
  ALLOWED_HOSTS.add((PUBLIC_ORIGIN.hostname+":"+(PUBLIC_ORIGIN.port||(PUBLIC_ORIGIN.protocol==="https:"?"443":"80"))).toLowerCase());
  ALLOWED_ORIGINS.add(PUBLIC_ORIGIN.origin);
 }
 const sessionKey=typeof config.sessionKey==="string"&&/^[a-fA-F0-9]{64}$/.test(config.sessionKey)?Buffer.from(config.sessionKey,"hex"):crypto.randomBytes(32);
 const cookie=crypto.createHmac("sha256",sessionKey).update("pilot-session").digest("hex").slice(0,48);
 const webSessionValue=crypto.createHmac("sha256",sessionKey).update("web-session").digest("base64url");
 const secureCookies=!!(PUBLIC_ORIGIN&&PUBLIC_ORIGIN.protocol==="https:");
 const WEB_COOKIE_MAX_AGE=30*24*60*60;
 const linux="/opt/claude-portable/stream.py";
 const processes=new Set(),sockets=new Set();
 const tokenKey=crypto.randomBytes(32);
 function safeEqual(left,right){
  if(typeof left!=="string"||typeof right!=="string")return false;
  const a=Buffer.from(left),b=Buffer.from(right);
  return a.length===b.length&&crypto.timingSafeEqual(a,b);
 }
 function cookieMap(req){
  const result={};
  for(const part of String(req.headers.cookie||"").split(";")){
   const index=part.indexOf("=");
   if(index<0)continue;
   const name=part.slice(0,index).trim();
   if(name)result[name]=part.slice(index+1).trim();
  }
  return result;
 }
 function hasCookie(req,name,value){
  const cookies=cookieMap(req);
  return safeEqual(cookies[name],value);
 }
 function authenticated(req){
  // cp_web is the 30-day login credential. pilot_session is only a page
  // session cookie and is intentionally not required, otherwise a browser
  // that kept cp_web but dropped the session cookie would load the page and
  // then fail the WebSocket upgrade with 403.
  return !AUTH_REQUIRED||hasCookie(req,"cp_web",webSessionValue);
 }
 function webAuthenticated(req){
  return !AUTH_REQUIRED||hasCookie(req,"cp_web",webSessionValue);
 }
 function secureFor(req){
  if(req.socket.encrypted)return true;
  const forwarded=String(req.headers["x-forwarded-proto"]||"").split(",")[0].trim().toLowerCase();
  if(forwarded)return forwarded==="https";
  if(PUBLIC_ORIGIN&&PUBLIC_ORIGIN.protocol==="https:"){
   const host=String(req.headers.host||"").toLowerCase();
   if(host===HOST+":"+PORT||host==="localhost:"+PORT)return false;
   return true;
  }
  return false;
 }
 function cookieHeader(name,value,extra="",secure=secureCookies){
  return name+"="+value+"; HttpOnly; SameSite=Strict; Path=/"+(secure?"; Secure":"")+extra;
 }
 function allowedHost(value){
  if(typeof value!=="string"||!value)return false;
  if(ALLOWED_HOSTS.has(value.toLowerCase()))return true;
  if(!ALLOW_ANY_HOST)return false;
  try{
   const parsed=new URL("http://"+value);
   return !!parsed.hostname&&!parsed.username&&!parsed.password&&parsed.pathname==="/";
  }catch{return false;}
 }
 function allowedOrigin(value,req){
  if(typeof value!=="string"||!value)return false;
  if(ALLOWED_ORIGINS.has(value))return true;
  if(!ALLOW_ANY_HOST)return false;
  try{
   const parsed=new URL(value);
   if(!["http:","https:"].includes(parsed.protocol))return false;
   return parsed.host.toLowerCase()===String(req.headers.host||"").toLowerCase();
  }catch{return false;}
 }
 function isLoopback(req){
  const address=req.socket.remoteAddress||"";
  return address==="127.0.0.1"||address==="::1"||address==="::ffff:127.0.0.1";
 }
 const attempts=new Map();
 function clientKey(req){
  if(config.trustProxy===true&&req.headers["x-forwarded-for"])return String(req.headers["x-forwarded-for"]).split(",")[0].trim();
  return req.socket.remoteAddress||"unknown";
 }
 function allowAttempt(key){
  const now=Date.now();
  const item=attempts.get(key)||{count:0,reset:now+10*60*1000};
  if(now>item.reset){item.count=0;item.reset=now+10*60*1000;}
  item.count++;
  attempts.set(key,item);
  if(attempts.size>2048){
   for(const [name,value] of attempts)if(value.reset<now)attempts.delete(name);
  }
  return item.count<=10;
 }
 function clearAttempts(key){attempts.delete(key);}
 function loginPage(message){
  const error=message?'<p class="error">'+message.replace(/[&<>"']/g,ch=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[ch]))+"</p>":"";
  return '<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
   +'<meta name="robots" content="noindex"><title>Claude 远程访问</title>'
   +'<style>body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;background:#f6f8f6;font:16px system-ui,"Microsoft YaHei UI",sans-serif;color:#192522}'
   +'form{width:min(360px,calc(100vw - 48px));background:#fff;border:1px solid #dce5e0;border-radius:14px;padding:28px;box-shadow:0 12px 32px rgba(25,37,34,.08)}'
   +'h1{margin:0 0 8px;font-size:22px}p{margin:0 0 18px;color:#596862;font-size:13px;line-height:1.6}'
   +'label{display:block;font-weight:600;font-size:13px;margin-bottom:6px}'
   +'input{width:100%;box-sizing:border-box;height:40px;border:1px solid #cbd5cf;border-radius:9px;padding:0 10px;font-size:15px;background:#fafcfa}'
   +'button{width:100%;height:42px;margin-top:16px;border:0;border-radius:9px;background:#176b57;color:#fff;font-size:15px;font-weight:700;cursor:pointer}'
   +'.error{color:#b42318;background:#fef3f2;border:1px solid #fecdca;border-radius:8px;padding:9px 10px;font-size:13px}</style></head>'
   +'<body><form method="post" action="/login"><h1>Claude 远程访问</h1>'
   +'<p>请输入此设备的访问密码。密码只用于本机验证，不会发送给 Claude 服务。</p>'+error
   +'<label for="token">访问密码</label><input id="token" name="token" type="password" autocomplete="current-password" autofocus required>'
   +'<button type="submit">进入</button></form></body></html>';
 }
 function exportToken(item,expires){
  const payload=Buffer.from(JSON.stringify({name:item.name,identity:item.identity,expires})).toString("base64url");
  const signature=crypto.createHmac("sha256",tokenKey).update(payload).digest("base64url");
  return payload+"."+signature;
 }
 function parseExportToken(token){
  if(typeof token!=="string"||token.length>2048)return null;
  const parts=token.split(".");if(parts.length!==2||!parts.every(x=>/^[A-Za-z0-9_-]+$/.test(x)))return null;
  const expected=crypto.createHmac("sha256",tokenKey).update(parts[0]).digest();
  let received;try{received=Buffer.from(parts[1],"base64url");}catch{return null;}
  if(received.length!==expected.length||!crypto.timingSafeEqual(received,expected))return null;
  let value;try{value=JSON.parse(Buffer.from(parts[0],"base64url").toString("utf8"));}catch{return null;}
  if(!value||typeof value.name!=="string"||!value.name||value.name==="."||value.name===".."||/[\\/\0]/.test(value.name)||
     !Array.isArray(value.identity)||value.identity.length!==4||!value.identity.every(x=>typeof x==="string"&&/^\d+$/.test(x))||
     !Number.isSafeInteger(value.expires)||Date.now()>value.expires)return null;
  return {name:value.name,identity:value.identity};
 }
 function outbox(action,request){
  const child=spawn(path.join(process.env.SystemRoot,"System32","wsl.exe"),["-d",manifest.name,"-u","runner","--exec","python3","-I","/opt/claude-portable/outbox.py",action],{stdio:["pipe","pipe","pipe"],windowsHide:true});
  child.stdin.end(JSON.stringify(request)+"\n");child.stderr.resume();return child;
 }
 async function fileRequest(req,res,pathname){
  if(req.method!=="POST"||!allowedOrigin(req.headers.origin,req)||!authenticated(req)||req.headers["x-cp-files"]!=="1"){res.writeHead(403);return res.end();}
  let chunks=[],size=0;
  for await(const chunk of req){size+=chunk.length;if(size>4096){res.writeHead(413);res.end();req.destroy();return;}chunks.push(chunk);}
  let body;try{body=JSON.parse(Buffer.concat(chunks).toString("utf8"));}catch{res.writeHead(400);return res.end();}
  if(pathname==="/files/list"){
   if(typeof body.after!=="string"||body.after.length>255){res.writeHead(400);return res.end();}
   const child=outbox("list",{after:body.after});let data=[],bytes=0;
   child.stdout.on("data",chunk=>{bytes+=chunk.length;if(bytes>256*1024){child.kill();return;}data.push(chunk);});
   child.on("error",()=>{if(!res.headersSent){res.writeHead(502);res.end();}});
   child.on("close",code=>{
    if(res.writableEnded)return;
    if(code!==0){res.writeHead(502);return res.end();}
    try{
     const parsed=JSON.parse(Buffer.concat(data).toString("utf8"));
     const expires=Date.now()+15*60*1000;
     const files=parsed.files.map(item=>({name:item.name,size:item.identity[2],token:exportToken(item,expires)}));
     res.writeHead(200,headers("application/json"));res.end(JSON.stringify({files,next:parsed.next}));
    }catch{res.writeHead(502);res.end();}
   });return;
  }
  if(pathname!=="/files/receive"||typeof body.token!=="string"){res.writeHead(400);return res.end();}
  const item=parseExportToken(body.token);
  if(!item){res.writeHead(403);return res.end();}
  const child=outbox("receive",{name:item.name,identity:item.identity});
  let headerSent=false;
  child.stdout.on("data",chunk=>{
   if(!headerSent){headerSent=true;res.writeHead(200,{...headers("application/octet-stream"),"Content-Length":item.identity[2]});}
   if(!res.write(chunk))child.stdout.pause();
  });
  res.on("drain",()=>child.stdout.resume());
  child.on("error",()=>{if(!headerSent){res.writeHead(502);res.end();}else res.destroy();});
  child.on("close",code=>{
   if(code!==0){if(!headerSent){res.writeHead(502);res.end();}else res.destroy();return;}
   if(!headerSent)res.writeHead(200,{...headers("application/octet-stream"),"Content-Length":"0"});
   res.end();
  });
  res.on("close",()=>{if(!child.killed)child.kill();});
 }
 function headers(type){
  const connect=["'self'","ws://127.0.0.1:"+PORT];
  if(ALLOW_ANY_HOST)connect.push("ws:","wss:");
  if(PUBLIC_ORIGIN)connect.push((PUBLIC_ORIGIN.protocol==="https:"?"wss://":"ws://")+PUBLIC_ORIGIN.host);
  return {"Content-Type":type,"Cache-Control":"no-store","X-Content-Type-Options":"nosniff","Referrer-Policy":"no-referrer","X-Frame-Options":"DENY","Content-Security-Policy":"default-src 'self' data: blob:; script-src 'self' 'unsafe-inline' 'unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data: blob:; connect-src "+connect.join(" ")+"; worker-src 'self' blob:; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"};
 }
 function handleLogin(req,res){
  if(req.method==="GET"){
   if(!AUTH_REQUIRED){res.writeHead(302,{Location:"/"});return res.end();}
   const h=headers("text/html; charset=utf-8");
   h["Content-Security-Policy"]="default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'";
   h["Set-Cookie"]=[cookieHeader("pilot_session",cookie,"",secureFor(req))];
   res.writeHead(200,h);res.end(loginPage(""));return;
  }
  if(req.method!=="POST"){res.writeHead(405);return res.end();}
  // Some Chromium builds send "Origin: null" for a same-site HTTP form POST
  // (especially to a private/LAN address). The password and rate limit remain
  // the authentication gate; a null origin must not turn a valid login into 403.
  if(req.headers.origin&&req.headers.origin!=="null"&&!allowedOrigin(req.headers.origin,req)){res.writeHead(403);return res.end();}
  const contentType=String(req.headers["content-type"]||"").split(";")[0].trim().toLowerCase();
  if(contentType!=="application/x-www-form-urlencoded"){res.writeHead(415);return res.end();}
  const key=clientKey(req);
  if(!allowAttempt(key)){res.writeHead(429,{"Retry-After":"600","Content-Type":"text/html; charset=utf-8","Cache-Control":"no-store"});return res.end(loginPage("尝试次数过多，请十分钟后再试。"));}
  let body="",size=0,tooLarge=false;
  req.on("data",chunk=>{
   if(tooLarge)return;
   size+=chunk.length;
   if(size>4096){tooLarge=true;res.writeHead(413,{"Connection":"close"});res.end();req.destroy();return;}
   body+=chunk;
  });
  req.on("end",()=>{
   if(tooLarge)return;
   const token=new URLSearchParams(body).get("token")||"";
   if(!AUTH_REQUIRED||safeEqual(token,ACCESS_TOKEN)){
    clearAttempts(key);
    const h=headers("text/html; charset=utf-8");
    h["Set-Cookie"]=[cookieHeader("pilot_session",cookie,"",secureFor(req)),cookieHeader("cp_web",webSessionValue,"; Max-Age="+WEB_COOKIE_MAX_AGE,secureFor(req))];
    res.writeHead(302,{Location:"/",...h});return res.end();
   }
   res.writeHead(401,{"Content-Type":"text/html; charset=utf-8","Cache-Control":"no-store"});
   res.end(loginPage("访问密码不正确，请重试。"));
  });
  req.on("error",()=>{if(!res.headersSent){res.writeHead(400);res.end();}});
 }
 const server=http.createServer((req,res)=>{
  if(!allowedHost(req.headers.host)){res.writeHead(403);return res.end();}
  const site=req.headers["sec-fetch-site"];
  let u;try{u=new URL(req.url,ORIGIN);}catch(e){res.writeHead(400);return res.end();}
  let pathname;
  try{pathname=decodeURIComponent(u.pathname);}catch(e){res.writeHead(400);return res.end();}
  // A normal top-level navigation from another site is cross-site. Allow the
  // three entry documents so opening the LAN/public URL from a link works in a
  // normal browser; state-changing requests and other paths stay protected by
  // Host/Origin and the cross-site check below.
  const crossSiteEntry=req.method==="GET"&&["/","/login","/index.html"].includes(pathname);
  if(site&&!["same-origin","none"].includes(site)&&!crossSiteEntry){res.writeHead(403);return res.end();}
  if(pathname==="/healthz"){res.writeHead(200,{"Content-Type":"application/json","Cache-Control":"no-store","X-Content-Type-Options":"nosniff"});return res.end(JSON.stringify({ok:true,name:manifest.name,authRequired:AUTH_REQUIRED,remoteMode:REMOTE_MODE,files:FILES_SUPPORTED}));}
  if(pathname==="/login"){handleLogin(req,res);return;}
  const localBootstrap=!!(LOCAL_BOOTSTRAP&&isLoopback(req)&&safeEqual(u.searchParams.get("local")||"",LOCAL_BOOTSTRAP));
  const publicAsset=["/manifest.json","/favicon.png","/claude-192.png","/claude-512.png"].includes(pathname);
  if(AUTH_REQUIRED&&!webAuthenticated(req)&&!localBootstrap&&!publicAsset){
   if(req.method==="GET"&&(pathname==="/"||pathname==="/index.html")){res.writeHead(302,{Location:"/login"});return res.end();}
   res.writeHead(401,{"Content-Type":"text/plain; charset=utf-8","Cache-Control":"no-store"});return res.end("Authentication required");
  }
  if(pathname.startsWith("/files/")){fileRequest(req,res,pathname).catch(()=>{if(!res.headersSent)res.writeHead(500);res.end();});return;}
  if(req.method!=="GET"){res.writeHead(405);return res.end();}
  if(pathname==="/"){
   const localQuery="/index.html?path=/xpra&clipboard=false&sharing=true&steal=true&sound=false&printing=false&file_transfer=false&keyboard=false&encoding=rgb24&remote_logging=false&reconnect=false&mode=claude";
   const remoteQuery="/index.html?path=/xpra&clipboard=false&sharing=true&steal=true&sound=false&printing=false&file_transfer=false&keyboard=false&encoding=jpeg&remote_logging=false&reconnect=true&mode=remote";
   const query=localBootstrap?localQuery:(REMOTE_MODE?remoteQuery:localQuery);
   const h={Location:query};
   if(localBootstrap)h["Set-Cookie"]=[cookieHeader("pilot_session",cookie,"",secureFor(req)),cookieHeader("cp_web",webSessionValue,"; Max-Age="+WEB_COOKIE_MAX_AGE,secureFor(req))];
   res.writeHead(302,h);return res.end();
  }
  if(localBootstrap&&pathname==="/index.html"){
   const clean=new URL(u);clean.searchParams.delete("local");
   const h=headers("text/html; charset=utf-8");
   h["Set-Cookie"]=[cookieHeader("pilot_session",cookie,"",secureFor(req)),cookieHeader("cp_web",webSessionValue,"; Max-Age="+WEB_COOKIE_MAX_AGE,secureFor(req))];
   res.writeHead(302,{Location:clean.pathname+(clean.search||""),...h});return res.end();
  }
  const candidate=pathname==="/pilot-input.js"?path.join(ROOT,"pilot-input.js"):path.resolve(WWW,"."+pathname);
  if(candidate!==path.join(ROOT,"pilot-input.js")&&!candidate.startsWith(WWW+path.sep)){res.writeHead(403);return res.end();}
  if(!fs.existsSync(candidate)||!fs.statSync(candidate).isFile()){res.writeHead(404);return res.end();}
  const ex=path.extname(candidate).toLowerCase();
  const type=({".html":"text/html; charset=utf-8",".js":"application/javascript; charset=utf-8",".css":"text/css; charset=utf-8",".json":"application/manifest+json; charset=utf-8",".png":"image/png",".svg":"image/svg+xml",".ico":"image/x-icon",".woff":"font/woff",".woff2":"font/woff2"})[ex]||"application/octet-stream";
  const h=headers(type);h["Set-Cookie"]=localBootstrap?[cookieHeader("pilot_session",cookie,"",secureFor(req)),cookieHeader("cp_web",webSessionValue,"; Max-Age="+WEB_COOKIE_MAX_AGE,secureFor(req))]:[cookieHeader("pilot_session",cookie,"",secureFor(req))];
  res.writeHead(200,h);fs.createReadStream(candidate).pipe(res);
 });
 function frame(op,data){
  data=Buffer.isBuffer(data)?data:Buffer.from(data);let h;
  if(data.length<126){h=Buffer.alloc(2);h[1]=data.length;}
  else if(data.length<=65535){h=Buffer.alloc(4);h[1]=126;h.writeUInt16BE(data.length,2);}
  else{h=Buffer.alloc(10);h[1]=127;h.writeBigUInt64BE(BigInt(data.length),2);}
  h[0]=0x80|op;return Buffer.concat([h,data]);
 }
 server.on("upgrade",(req,socket,head)=>{
  if(!allowedHost(req.headers.host)||!allowedOrigin(req.headers.origin,req)||!authenticated(req)||!["/xpra","/control"].includes(req.url)){socket.end("HTTP/1.1 403 Forbidden\r\n\r\n");return;}
  const key=req.headers["sec-websocket-key"];
  if(!key||req.headers["sec-websocket-version"]!=="13"){socket.destroy();return;}
  const accept=crypto.createHash("sha1").update(key+"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest("base64");
  const wantsBinary=(req.headers["sec-websocket-protocol"]||"").split(",").some(s=>s.trim()==="binary");
  socket.write("HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: "+accept+"\r\n"+(wantsBinary?"Sec-WebSocket-Protocol: binary\r\n":"")+"\r\n");
  const kind=req.url==="/xpra"?"display":"control";
  const wsl=path.join(process.env.SystemRoot,"System32","wsl.exe");
  const child=spawn(wsl,["-d",manifest.name,"-u","runner","--exec","python3","-I",linux,kind],{stdio:["pipe","pipe","pipe"],windowsHide:true});
  processes.add(child);sockets.add(socket);
  let buffer=Buffer.alloc(0),controlLines=Buffer.alloc(0),fragments=[],fragmentOp=0,fragmentBytes=0,closed=false;
  function close(){if(closed)return;closed=true;child.stdin.end();sockets.delete(socket);socket.destroy();}
  child.stderr.on("data",()=>{}); // Never relay Linux stderr or content to the browser.
  child.stdout.on("data",data=>{
   if(kind==="display"){if(!socket.destroyed&&!socket.write(frame(2,data)))child.stdout.pause();}
   else{
    controlLines=Buffer.concat([controlLines,data]);if(controlLines.length>24*1024*1024)return close();
    let n;while((n=controlLines.indexOf(10))>=0){const line=controlLines.subarray(0,n);controlLines=controlLines.subarray(n+1);if(line.length&&!socket.destroyed&&!socket.write(frame(1,line)))child.stdout.pause();}
   }
  });
  socket.on("drain",()=>child.stdout.resume());
  child.on("error",close);child.on("exit",()=>{processes.delete(child);close();});socket.on("close",close);socket.on("error",close);
  function deliver(op,data){
   if(kind==="control"){
    if(op!==1||data.length>24*1024*1024)return close();
    // Only schema-bound commands are passed as JSON over stdin, never to a shell.
    let msg;try{msg=JSON.parse(data.toString("utf8"));}catch(e){return close();}
    if(!["hello","status","copy_out","commit_text","paste_png","key","file_begin","file_chunk","file_end","file_cancel","paste_file"].includes(msg.action))return close();
    if(!child.stdin.write(Buffer.concat([data,Buffer.from("\n")]))){socket.pause();child.stdin.once("drain",()=>socket.resume());}
   }else{
    if(op!==2)return close();child.stdin.write(data);
   }
  }
  function parse(data){
   buffer=Buffer.concat([buffer,data]);
   while(buffer.length>=2){
    let p=2,len=buffer[1]&127;const op=buffer[0]&15,fin=!!(buffer[0]&128),mask=!!(buffer[1]&128);
    if(!mask||(buffer[0]&0x70))return close();
    if(len===126){if(buffer.length<4)return;len=buffer.readUInt16BE(2);p=4;}
    else if(len===127){if(buffer.length<10)return;const big=buffer.readBigUInt64BE(2);if(big>BigInt(24*1024*1024))return close();len=Number(big);p=10;}
    if(len>24*1024*1024)return close();if(buffer.length<p+4+len)return;
    const maskBytes=buffer.subarray(p,p+4);p+=4;const payload=Buffer.from(buffer.subarray(p,p+len));buffer=buffer.subarray(p+len);
    for(let i=0;i<payload.length;i++)payload[i]^=maskBytes[i&3];
    if(op===8)return close();if(op===9){socket.write(frame(10,payload));continue;}if(op===10)continue;
    if(op===0){if(!fragmentOp)return close();fragmentBytes+=payload.length;if(fragmentBytes>24*1024*1024)return close();fragments.push(payload);if(fin){const all=Buffer.concat(fragments,fragmentBytes);deliver(fragmentOp,all);fragmentOp=0;fragmentBytes=0;fragments=[];}continue;}
    if(![1,2].includes(op)||fragmentOp)return close();
    if(fin)deliver(op,payload);else{fragmentOp=op;fragments=[payload];fragmentBytes=payload.length;}
   }
  }
  socket.on("data",parse);if(head.length)parse(head);
 });
 function listen(port=PORT,host=BIND){
  return new Promise((resolve,reject)=>{
   const onError=error=>{server.removeListener("listening",onListening);reject(error);};
   const onListening=()=>{server.removeListener("error",onError);resolve({port,host});};
   server.once("error",onError);server.once("listening",onListening);server.listen(port,host);
  });
 }
 function close(){
  for(const s of sockets)s.destroy();
  for(const p of processes)p.stdin.end();
  return new Promise(resolve=>{
   if(!server.listening){resolve();return;}
   server.close(()=>resolve());
  });
 }
 return {server,listen,close,PORT,BIND,publicOrigin:PUBLIC_ORIGIN?PUBLIC_ORIGIN.origin:null,authRequired:AUTH_REQUIRED,remoteMode:REMOTE_MODE};
}

module.exports={createDisplayServer};

if(require.main===module){
 const manifest=JSON.parse(fs.readFileSync(process.argv[2],"utf8").replace(/^\uFEFF/,""));
 const configPath=process.argv[3]||"";
 let config={};
 if(configPath)config=JSON.parse(fs.readFileSync(configPath,"utf8").replace(/^\uFEFF/,""));
 const display=createDisplayServer({manifest,config,rootDir:__dirname});
 display.listen().then(()=>{
  process.stdout.write(JSON.stringify({ready:true,pid:process.pid,port:display.PORT,host:display.BIND,publicOrigin:display.publicOrigin,authRequired:display.authRequired,remoteMode:display.remoteMode})+"\n");
 }).catch(error=>{console.error(error.message||String(error));process.exit(1);});
 const shutdown=()=>{display.close().then(()=>process.exit(0));setTimeout(()=>process.exit(0),1000).unref();};
 process.on("SIGINT",shutdown);process.on("SIGTERM",shutdown);
}
