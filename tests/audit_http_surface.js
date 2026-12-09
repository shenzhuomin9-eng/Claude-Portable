"use strict";
const http=require("http");
function request(path,extra={},method="GET") {
 return new Promise((resolve,reject)=>{
  const r=http.request({host:"127.0.0.1",port:18775,path,method,headers:{Host:"127.0.0.1:18775",...extra},timeout:3000},res=>{
   const result={status:res.statusCode,csp:res.headers["content-security-policy"]||null};
   res.resume();res.on("end",()=>resolve(result));
  });
  r.on("timeout",()=>r.destroy(new Error("timeout")));r.on("error",reject);r.end();
 });
}
(async()=>{
 const cases=[
  ["index","/index.html",{},"GET",200],
  ["bad_host","/index.html",{Host:"example.invalid"},"GET",403],
  ["cross_site","/index.html",{"Sec-Fetch-Site":"cross-site"},"GET",403],
  ["post","/upload",{},"POST",405],
  ["execute_endpoint","/exec",{},"GET",404],
  ["read_endpoint","/read_file",{},"GET",404],
  ["upload_endpoint","/upload",{},"GET",404],
  ["outside_assets","/..%5clocal_server.js",{},"GET",403],
  ["unauthenticated_upgrade","/xpra",{Connection:"Upgrade",Upgrade:"websocket",Origin:"http://127.0.0.1:18775","Sec-WebSocket-Version":"13","Sec-WebSocket-Key":"YXVkaXQtc3ludGhldGljIQ=="},"GET",403],
  ["foreign_origin_upgrade","/control",{Connection:"Upgrade",Upgrade:"websocket",Origin:"https://example.invalid","Sec-WebSocket-Version":"13","Sec-WebSocket-Key":"YXVkaXQtc3ludGhldGljIQ=="},"GET",403]
 ];
 const results=[];
 for(const [name,path,headers,method,expected] of cases){const r=await request(path,headers,method);results.push({name,status:r.status,expected,passed:r.status===expected,...(name==="index"?{csp:r.csp}:{})});}
 console.log(JSON.stringify({passed:results.every(r=>r.passed),results,user_content_read:false,valid_display_session_opened:false}));
})().catch(e=>{console.error(e.message);process.exitCode=1;});
