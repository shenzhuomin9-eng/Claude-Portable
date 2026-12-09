// Local control console for the Claude Portable backend.
// Binds loopback only; fixed APIs, no arbitrary command execution.
"use strict";
const http=require("http");
const fs=require("fs");
const path=require("path");

function createControlServer(options){
 const manifest=options.manifest;
 const backend=options.backend;
 const rootDir=options.rootDir||__dirname;
 const log=options.log||(()=>{});
 const ROOT=path.join(rootDir,"www-control");
 const HOST="127.0.0.1";
 const PORT=Number(options.controlPort);
 if(!Number.isInteger(PORT)||PORT<19776||PORT>20775)throw new Error("Invalid control port");
 const ORIGIN="http://"+HOST+":"+PORT;
 const ALLOWED_HOSTS=new Set([HOST+":"+PORT,"localhost:"+PORT]);
 function allowedHost(value){return typeof value==="string"&&ALLOWED_HOSTS.has(value.toLowerCase());}
 function allowedOrigin(value){return value===ORIGIN||value==="http://localhost:"+PORT;}
 function headers(type){
  return {
   "Content-Type":type,
   "Cache-Control":"no-store",
   "X-Content-Type-Options":"nosniff",
   "Referrer-Policy":"no-referrer",
   "X-Frame-Options":"DENY",
   "Content-Security-Policy":"default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; form-action 'self'; base-uri 'none'"
  };
 }
 function sendJson(res,status,value){
  const body=JSON.stringify(value);
  const h=headers("application/json");
  h["Content-Length"]=Buffer.byteLength(body);
  res.writeHead(status,h);res.end(body);
 }
 function sendText(res,status,value){
  const body=String(value);
  const h=headers("text/plain; charset=utf-8");
  h["Content-Length"]=Buffer.byteLength(body);
  res.writeHead(status,h);res.end(body);
 }
 async function readJson(req,limit=2*1024*1024){
  let size=0,chunks=[];
  for await(const chunk of req){
   size+=chunk.length;
   if(size>limit)throw new Error("请求内容过大。");
   chunks.push(chunk);
  }
  if(!chunks.length)return {};
  return JSON.parse(Buffer.concat(chunks).toString("utf8"));
 }
 async function apiRoute(req,res,pathname,url){
  if(pathname==="/healthz")return sendJson(res,200,{ok:true,name:manifest.name});
  if(pathname==="/api/status")return sendJson(res,200,await backend.getStatus());
  if(pathname==="/api/claude/version")return sendJson(res,200,await backend.getClaudeVersion());
  if(pathname==="/api/display-token")return sendJson(res,200,backend.getDisplayToken());
  if(pathname==="/api/config"){
   if(req.method==="GET")return sendJson(res,200,backend.getConfig());
   if(req.method==="POST"){const body=await readJson(req);return sendJson(res,200,await backend.setConfig(body));}
   return sendText(res,405,"Method Not Allowed");
  }
  if(pathname==="/api/logs"){
   if(req.method!=="GET")return sendText(res,405,"Method Not Allowed");
   return sendJson(res,200,backend.getLogs(url.searchParams.get("tail")||200));
  }
  if(req.method!=="POST")return sendText(res,405,"Method Not Allowed");
  if(pathname==="/api/app/start")return sendJson(res,200,await backend.startApp());
  if(pathname==="/api/app/stop")return sendJson(res,200,await backend.stopApp());
  if(pathname==="/api/app/restart")return sendJson(res,200,await backend.restartApp());
  if(pathname==="/api/app/launch")return sendJson(res,200,await backend.launchApp());
  if(pathname==="/api/browser/launch")return sendJson(res,200,await backend.launchBrowser());
  if(pathname==="/api/browser/clipboard"){
   const body=await readJson(req);
   return sendJson(res,200,await backend.setBrowserClipboard(body.text));
  }
  if(pathname==="/api/claude/update")return sendJson(res,200,await backend.updateClaude());
  if(pathname==="/api/proxy"){
   const body=await readJson(req);
   return sendJson(res,200,await backend.updateProxy(body.content));
  }
  if(pathname==="/api/doctor")return sendJson(res,200,await backend.runDoctor());
  if(pathname==="/api/token/rotate")return sendJson(res,200,await backend.rotateDisplayToken());
  if(pathname==="/api/password"){
   const body=await readJson(req);
   return sendJson(res,200,await backend.setDisplayPassword(body.password));
  }
  if(pathname==="/api/display/restart"){await backend.restartDisplay();return sendJson(res,200,await backend.getStatus());}
  if(pathname==="/api/display/open")return sendJson(res,200,backend.openDisplay());
  if(pathname==="/api/workspace/open")return sendJson(res,200,backend.openWorkspace());
  if(pathname==="/api/tunnel/start"){backend.startTunnel();return sendJson(res,200,await backend.getStatus());}
  if(pathname==="/api/tunnel/stop"){backend.stopTunnel();return sendJson(res,200,await backend.getStatus());}
  if(pathname==="/api/backend/shutdown"){
   sendJson(res,200,{ok:true,stopping:true});
   setTimeout(()=>backend.shutdown(0),150);
   return;
  }
  return sendText(res,404,"Not Found");
 }
 function serveStatic(req,res,pathname){
  const relative=pathname==="/"?"index.html":pathname.replace(/^\/+/,"");
  const candidate=path.resolve(ROOT,"."+path.sep+relative);
  if(!candidate.startsWith(ROOT+path.sep))return sendText(res,403,"Forbidden");
  if(!fs.existsSync(candidate)||!fs.statSync(candidate).isFile())return sendText(res,404,"Not Found");
  const extension=path.extname(candidate).toLowerCase();
  const type=({".html":"text/html; charset=utf-8",".js":"application/javascript; charset=utf-8",".css":"text/css; charset=utf-8",".png":"image/png",".svg":"image/svg+xml",".ico":"image/x-icon"})[extension]||"application/octet-stream";
  const h=headers(type);
  res.writeHead(200,h);fs.createReadStream(candidate).pipe(res);
 }
 const server=http.createServer((req,res)=>{
  if(!allowedHost(req.headers.host)){return sendText(res,403,"Forbidden");}
  const site=req.headers["sec-fetch-site"];
  if(site&& !["same-origin","none"].includes(site))return sendText(res,403,"Forbidden");
  if(req.method==="POST"){
   if(req.headers.origin&&!allowedOrigin(req.headers.origin))return sendText(res,403,"Forbidden");
   if(req.headers["x-cp-control"]!=="1")return sendText(res,403,"Forbidden");
  }
  let url;
  try{url=new URL(req.url,ORIGIN);}catch{return sendText(res,400,"Bad Request");}
  let pathname;
  try{pathname=decodeURIComponent(url.pathname);}catch{return sendText(res,400,"Bad Request");}
  if(pathname.startsWith("/api/")||pathname==="/healthz"){
   apiRoute(req,res,pathname,url).catch(error=>{
    if(!res.headersSent)sendText(res,400,error&&error.message||"请求失败");
    else try{res.end();}catch{}
   });
   return;
  }
  if(req.method!=="GET")return sendText(res,405,"Method Not Allowed");
  serveStatic(req,res,pathname);
 });
 function listen(port=PORT,host=HOST){
  return new Promise((resolve,reject)=>{
   const onError=error=>{server.removeListener("listening",onListening);reject(error);};
   const onListening=()=>{server.removeListener("error",onError);log("Control console listening on 127.0.0.1:"+port+".");resolve({port,host});};
   server.once("error",onError);server.once("listening",onListening);server.listen(port,host);
  });
 }
 function close(){
  return new Promise(resolve=>{
   if(!server.listening){resolve();return;}
   server.close(()=>resolve());
  });
 }
 return {server,listen,close,PORT};
}
module.exports={createControlServer};
