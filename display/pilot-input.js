/* Local display input bridge: native IME -> private Linux selection.
   No global key hook, clipboard polling, or content logging. */
(() => {
"use strict";
const pageParams=new URLSearchParams(window.location.search);
const claudeMode=pageParams.get("mode")!=="test";
const remoteMode=pageParams.get("mode")==="remote";
const nativeInput=pageParams.get("native_input")==="1";
const MOBILE=/iPhone|iPad|iPod|Android/i.test(navigator.userAgent);
function modeText(testText,claudeText){return claudeMode?claudeText:testText;}
const badge=document.createElement("div");
badge.id="pilot-state";
badge.style.cssText="display:none;position:fixed;right:12px;top:10px;z-index:99999;background:#18232d;color:white;font:13px sans-serif;padding:8px 12px;border-radius:8px;pointer-events:none";
badge.textContent=modeText("本机独立测试：输入连接中","Claude 输入桥：连接中");
document.body.appendChild(badge);
const transfers=document.createElement("div");
transfers.style.cssText="display:"+(remoteMode?"flex":"none")+";position:fixed;right:10px;top:8px;z-index:9999;gap:6px;font:12px sans-serif";
const sendButton=document.createElement("button"),receiveButton=document.createElement("button"),pasteButton=document.createElement("button"),copyButton=document.createElement("button");
sendButton.textContent="发送文件";receiveButton.textContent="接收文件";pasteButton.textContent="粘贴文字";copyButton.textContent="复制选中";
transfers.append(sendButton,pasteButton,copyButton,receiveButton);document.body.appendChild(transfers);
if(nativeInput){sendButton.style.display="none";pasteButton.style.display="none";copyButton.style.display="none";}
fetch("/healthz").then(r=>r.json()).then(h=>{if(h&&h.files===false)receiveButton.style.display="none";}).catch(()=>{});
sendButton.onclick=()=>{
 const input=document.createElement("input");input.type="file";input.multiple=true;
 input.onchange=()=>{if(input.files?.length)enqueue({files:Array.from(input.files)});};input.click();
};
pasteButton.onclick=()=>{
 const panel=document.createElement("dialog");panel.style.cssText="max-width:560px;font:14px sans-serif";
 const heading=document.createElement("p");heading.textContent="先点 Claude 输入框，再在这里粘贴文字并发送";const area=document.createElement("textarea");area.rows=6;area.style.cssText="width:100%;box-sizing:border-box;font:14px sans-serif";
 const send=document.createElement("button");send.textContent="发送";const close=document.createElement("button");close.textContent="关闭";
 const row=document.createElement("div");row.style.cssText="display:flex;gap:8px;justify-content:flex-end;margin-top:8px";row.append(close,send);
 panel.append(heading,area,row);document.body.appendChild(panel);panel.addEventListener("close",()=>panel.remove());panel.showModal();
 close.onclick=()=>panel.close();
 send.onclick=()=>{const text=area.value;if(!text)return;commit(text);panel.close();};
};
copyButton.onclick=()=>enqueue({copyToWindows:true,shortcut:true});
receiveButton.onclick=async()=>{
 const panel=document.createElement("dialog");panel.style.cssText="max-width:650px;max-height:70vh;overflow:auto;font:14px sans-serif";
 const heading=document.createElement("p");heading.textContent="共享发件箱：Transfers/outbox。只会传输你在这里选择的文件。";
 const close=document.createElement("button");close.textContent="关闭";close.onclick=()=>panel.close();
 const list=document.createElement("div"),more=document.createElement("button");more.textContent="下一页";
 panel.append(heading,list,more,close);document.body.appendChild(panel);panel.addEventListener("close",()=>panel.remove());panel.showModal();
 let after="";
 async function request(endpoint,body,signal){const r=await fetch(endpoint,{method:"POST",headers:{"Content-Type":"application/json","X-CP-Files":"1"},body:JSON.stringify(body),signal});if(!r.ok)throw Error("文件传输失败，请重新选择");return r;}
 async function load(){
  more.disabled=true;
  try{
   const data=await (await request("/files/list",{after})).json();list.replaceChildren();
   for(const file of data.files){
    const row=document.createElement("div"),button=document.createElement("button");button.textContent="保存到本设备";
    const label=document.createElement("span");label.textContent=file.name+"（"+file.size+" 字节） ";row.append(label,button);list.appendChild(row);
    button.onclick=async()=>{
     let href=null;
     try{
      let safeName=file.name.replace(/[<>:"/\\|?*\u0000-\u001F]/g,"_").replace(/[. ]+$/g,"")||"download";
      if(/^(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\.|$)/i.test(safeName))safeName="_"+safeName;
      if(safeName.length>180)safeName=safeName.slice(0,180);
      const response=await request("/files/receive",{token:file.token});
      const blob=await response.blob();
      href=URL.createObjectURL(blob);
      const link=document.createElement("a");link.href=href;link.download=safeName;link.click();
      setTimeout(()=>URL.revokeObjectURL(href),60000);button.textContent="已保存";button.disabled=true;
     }catch(error){if(href)URL.revokeObjectURL(href);button.textContent="失败，请刷新列表重选";button.disabled=true;}
    };
   }
   after=data.next;more.hidden=!after;more.disabled=false;
   if(!data.files.length){const empty=document.createElement("p");empty.textContent="发件箱为空";list.appendChild(empty);}
  }catch{heading.textContent="无法读取发件箱，请检查新环境是否已启动。";}
 }
 more.onclick=load;await load();
};
let ws=null,session=null,seq=Math.floor(Date.now()*1000+Math.random()*100),composing=false,lastCommit=null,busy=false,queue=[],pending=null,pasteboard=null,hadConnection=false;
let badgeTimer=null,queueEpoch=0;
function state(text,bad=false){
 clearTimeout(badgeTimer);badge.textContent=text;badge.style.background=bad?"#91382f":"#18232d";
 badge.style.display=bad?"block":"none";
 if(bad)badgeTimer=setTimeout(()=>{badge.style.display="none";},5000);
}
function fail(text){
 queueEpoch++;queue=[];
 if(pending){clearTimeout(pending.timer);const reject=pending.reject;pending=null;reject(new Error(text));}
 state(text,true);
}
function connect(){
 if(ws&&(ws.readyState===0||ws.readyState===1))return;
 ws=new WebSocket((location.protocol==="https:"?"wss://":"ws://")+location.host+"/control");
 ws.onopen=()=>ws.send(JSON.stringify({action:"hello"}));
 ws.onmessage=e=>{
  let r;try{r=JSON.parse(e.data);}catch(_){return fail("输入协议错误；已停止");}
  if(r.session&&!session){
   session=r.session;hadConnection=true;state(modeText("本机独立测试：请点 Linux 输入框，直接输入或粘贴","Claude 输入桥：请点 Claude 输入框，直接输入或粘贴"));
   return;
  }
  if(pending&&r.seq===pending.seq){
   clearTimeout(pending.timer);const request=pending;pending=null;
   if(r.ok===false||r.success===false||r.status==="error"||r.error){request.reject(new Error("本次输入桥操作未完成："+(r.error||r.status||"请重新点击输入框")));return;}
   if(!claudeMode)state("本机独立测试：已接收；不会发送聊天");
   else if(r.payload_served===true)state("Claude 输入桥：已交给 Linux 剪贴板；Claude 是否消费未确认");
   else if(r.action==="key"&&r.delivered===true)state("Claude 输入桥：按键已交给 Linux；Claude 处理结果未确认");
   else state("Claude 输入桥：操作已返回；Claude 处理结果未确认");
   request.resolve(r);
  }
 };
 ws.onclose=()=>{session=null;fail("输入连接已断开；不会重放文字");};
 ws.onerror=()=>fail(modeText("输入连接失败；原 Claude 不受影响","Claude 输入桥连接失败；已停止"));
}
function enqueue(msg){
 if(!session||!ws||ws.readyState!==1)return state("输入未连接；没有缓存内容",true);
 queue.push(msg);pump();
}
function rpc(msg){
 return new Promise((resolve,reject)=>{
  if(!session||!ws||ws.readyState!==1)return reject(new Error("输入连接已断开；未重放内容"));
  if(pending)return reject(new Error("输入通道忙；未重放内容"));
  msg={...msg,seq:++seq};if(!["hello","status"].includes(msg.action))msg.session=session;
  pending={seq:msg.seq,resolve,reject,timer:setTimeout(()=>fail("输入超时；已停止且不重放"),15000)};
  ws.send(JSON.stringify(msg));
 });
}
async function pump(){
 if(busy||!queue.length)return;
 busy=true;const epoch=queueEpoch;
 try{
  while(queue.length&&epoch===queueEpoch){
   const msg=queue.shift();
   if(msg.copyToWindows)await copyToWindows(msg.shortcut);
   else if(msg.files)await transmitFiles(msg.files,epoch);
   else if(msg.texts){
    for(let offset=0;offset<msg.texts.length;){
     if(epoch!==queueEpoch)throw new Error("连接已变更；剩余文字未传入");
     let end=Math.min(offset+262144,msg.texts.length);
     if(end<msg.texts.length&&/[\uD800-\uDBFF]/.test(msg.texts[end-1]))end--;
     await rpc({action:"commit_text",text:msg.texts.slice(offset,end)});offset=end;
    }
   }
   else await rpc(msg);
  }
 }catch(error){queue=[];state(error.message||"传入失败；不会自动重试",true);}
 finally{busy=false;if(queue.length)pump();}
}
function base64(bytes){let binary="";for(let n=0;n<bytes.length;n+=8192)binary+=String.fromCharCode(...bytes.subarray(n,n+8192));return btoa(binary);}
async function transmitFiles(files,epoch){
 const status=await rpc({action:"status"});
 if(!status.focus?.allowed)throw new Error("请先点击 Claude 输入框，再粘贴文件");
 const target=status.focus.xid;
 for(const file of files){
  if(epoch!==queueEpoch)throw new Error("连接已变更；剩余文件未传入");
  // Small clipboard PNGs retain the previously verified direct-image path.
  if(file.type==="image/png"&&file.size<=16*1024*1024){
   const bytes=new Uint8Array(await file.arrayBuffer());
   const header=bytes.length>=24?new DataView(bytes.buffer,bytes.byteOffset,bytes.byteLength):null;
   if(header&&header.getUint32(16)*header.getUint32(20)<=32*1024*1024){
    await rpc({action:"paste_png",target_xid:target,png_base64:base64(bytes)});
    continue;
   }
  }
  let token=null,committed=false;
  try{
   const start=await rpc({action:"file_begin",name:file.name||"clipboard-file",size:file.size});token=start.token;
   const chunk=Math.min(start.chunk_bytes||196608,196608);
   for(let offset=0;offset<file.size;offset+=chunk){
    if(epoch!==queueEpoch)throw new Error("连接已变更；文件未重放");
    const bytes=new Uint8Array(await file.slice(offset,offset+chunk).arrayBuffer());
    const hash=new Uint8Array(await crypto.subtle.digest("SHA-256",bytes));
    const sha256=Array.from(hash,x=>x.toString(16).padStart(2,"0")).join("");
    await rpc({action:"file_chunk",token,offset,base64:base64(bytes),sha256});
   }
   await rpc({action:"file_end",token});committed=true;
   await rpc({action:"paste_file",token,target_xid:target});
  }catch(error){
   // Finished files remain available for 24 hours: Claude may open them later.
   // Never repeat a paste whose outcome is uncertain.
   if(token&&!committed&&epoch===queueEpoch&&session&&ws?.readyState===1){try{await rpc({action:"file_cancel",token});}catch(_){}}
   throw error;
  }
 }
}
function commit(text){
 if(typeof text!=="string"||!text.length)return;
 // Long pasted text is one queued task, delivered in bounded UTF-8-safe pieces.
 if(text.length<=262144){enqueue({action:"commit_text",text});return;}
 enqueue({texts:text});
}
async function copyToWindows(shortcut){
 const result=await rpc({action:"copy_out",shortcut});
 let blob;
 if(result.copy_mime==="text/plain"&&typeof result.copy_text==="string"){
  blob=new Blob([result.copy_text],{type:"text/plain"});
 }else if(result.copy_mime==="image/png"&&typeof result.copy_base64==="string"){
  const raw=atob(result.copy_base64);
  blob=new Blob([Uint8Array.from(raw,c=>c.charCodeAt(0))],{type:"image/png"});
 }else throw new Error("没有可复制的文字或PNG图片");
 delete result.copy_text;delete result.copy_base64;
 const write=()=>navigator.clipboard.write([new ClipboardItem({[blob.type]:blob})]);
 try{await write();blob=null;state(remoteMode?"已复制到设备剪贴板":"已复制到Windows剪贴板");}
 catch(_){
  // An explicit second gesture handles browser clipboard permission policies.
  state("浏览器需要你确认写入剪贴板",true);
  clearTimeout(badgeTimer);
  const button=document.createElement("button");button.textContent="点击完成复制";
  badge.appendChild(button);badge.style.pointerEvents="auto";
  const expire=setTimeout(()=>{blob=null;button.remove();badge.style.pointerEvents="none";badge.style.display="none";},15000);
  button.onclick=async()=>{
   try{if(!blob)return;await write();state(remoteMode?"已复制到设备剪贴板":"已复制到Windows剪贴板");}
   catch(_){state("浏览器拒绝写入剪贴板；本次复制未完成",true);}
   finally{clearTimeout(expire);blob=null;button.remove();badge.style.pointerEvents="none";}
  };
 }
}
function key(name,e){enqueue({action:"key",name,modifiers:[...(e&&e.ctrlKey?["Control"]:[]),...(e&&e.shiftKey?["Shift"]:[]),...(e&&e.altKey?["Alt"]:[])]});}
function active(e){return pasteboard&&(e.target===pasteboard||document.activeElement===pasteboard);}
const nav={Enter:"Return",Backspace:"BackSpace",Delete:"Delete",ArrowLeft:"Left",ArrowRight:"Right",ArrowUp:"Up",ArrowDown:"Down",Home:"Home",End:"End",PageUp:"Prior",PageDown:"Next",Tab:"Tab",Escape:"Escape"};
window.addEventListener("keydown",e=>{
 if(nativeInput||!active(e))return;
 e.stopImmediatePropagation();
 if(composing||e.isComposing||e.keyCode===229)return;
 if(["Control","Shift","Alt","Meta","CapsLock"].includes(e.key))return;
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="r")return; // Refresh the local display, not Linux.
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="v")return; // Native paste event is the single source.
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==="c"){
  e.preventDefault();enqueue({copyToWindows:true,shortcut:!e.shiftKey});return;
 }
 if((e.ctrlKey||e.metaKey)&&/^[acxz]$/i.test(e.key)){
  e.preventDefault();key(e.key.toLowerCase(),e);return;
 }
 if(nav[e.key]){e.preventDefault();key(nav[e.key],e);return;}
 if(e.ctrlKey||e.altKey||e.metaKey){e.preventDefault();return;}
 // Printable keys must keep their browser default, so original IME remains active.
},true);
window.addEventListener("keyup",e=>{if(!nativeInput&&active(e))e.stopImmediatePropagation();},true);
window.addEventListener("keypress",e=>{if(!nativeInput&&active(e))e.stopImmediatePropagation();},true);
window.addEventListener("compositionstart",e=>{
 if(nativeInput||!active(e))return;e.stopImmediatePropagation();composing=true;lastCommit=null;
},true);
window.addEventListener("compositionupdate",e=>{if(!nativeInput&&active(e))e.stopImmediatePropagation();},true);
window.addEventListener("compositionend",e=>{
 if(nativeInput||!active(e))return;e.stopImmediatePropagation();composing=false;
 const value=e.data||"";lastCommit={text:value,time:performance.now()};
 if(value)commit(value); // Empty composition means cancellation.
 setTimeout(()=>{if(!composing)pasteboard.value="";},0);
},true);
window.addEventListener("beforeinput",e=>{
 if(nativeInput||!active(e))return;e.stopImmediatePropagation();
 if(composing||e.isComposing)return;
 if(e.inputType==="deleteContentBackward"){e.preventDefault();key("BackSpace");}
 else if(e.inputType==="deleteContentForward"){e.preventDefault();key("Delete");}
 else if(e.inputType==="insertParagraph"||e.inputType==="insertLineBreak"){e.preventDefault();key("Return");}
},true);
window.addEventListener("input",e=>{
 if(nativeInput||!active(e))return;e.stopImmediatePropagation();
 if(composing||e.isComposing)return;
 const value=typeof e.data==="string"?e.data:pasteboard.value;
 const duplicate=lastCommit&&performance.now()-lastCommit.time<120&&value===lastCommit.text;
 if(!duplicate&&value&&!(e.inputType||"").startsWith("delete"))commit(value);
 lastCommit=null;pasteboard.value="";
},true);
window.addEventListener("paste",async e=>{
 if(nativeInput||!active(e))return;
 e.preventDefault();e.stopImmediatePropagation();
 const files=Array.from(e.clipboardData?.files||[]);
 if(!files.length)for(const item of Array.from(e.clipboardData?.items||[]))if(item.kind==="file"){const file=item.getAsFile();if(file)files.push(file);}
 if(files.length){enqueue({files});return;}
 const text=e.clipboardData?.getData("text/plain")||"";
 if(text)commit(text);else state("剪贴板没有向窗口提供文字或文件；可将文件直接拖入窗口",true);
},true);
window.addEventListener("dragover",e=>{
 if(Array.from(e.dataTransfer?.types||[]).includes("Files")){e.preventDefault();e.stopImmediatePropagation();e.dataTransfer.dropEffect="copy";}
},true);
window.addEventListener("drop",e=>{
 const files=Array.from(e.dataTransfer?.files||[]);if(!files.length)return;
 e.preventDefault();e.stopImmediatePropagation();enqueue({files});
},true);
function setup(){
 pasteboard=document.getElementById("pasteboard");
 if(!pasteboard)return setTimeout(setup,100);
 pasteboard.removeAttribute("readonly");pasteboard.setAttribute("aria-label","文字输入");
 pasteboard.setAttribute("autocomplete","off");pasteboard.setAttribute("autocorrect","off");pasteboard.setAttribute("spellcheck","false");
 pasteboard.setAttribute("data-ms-editor","false");
 pasteboard.setAttribute("data-gramm","false");
 pasteboard.setAttribute("data-enable-grammarly","false");
 pasteboard.setAttribute("aria-autocomplete","none");
 // Keep a real editable control inside the viewport. Mobile browsers refuse
 // to open the native keyboard for display:none, off-screen or opacity:0
 // inputs; 0.01 opacity is visually invisible but still focusable.
 pasteboard.style.cssText="display:block;position:fixed;left:8px;top:8px;width:2px;height:24px;opacity:0.01;z-index:99999;resize:none;border:0;padding:0;margin:0;pointer-events:none;font:16px sans-serif;caret-color:transparent;background:transparent;color:transparent;";
 // Native IME candidates follow this local control, whose position must stay
 // inside the viewport even though the remote application is drawn on canvas.
 function placeInputAnchor(x,y){
  pasteboard.style.left=Math.max(0,Math.min(x,window.innerWidth-2))+"px";
  pasteboard.style.top=Math.max(0,Math.min(y-10,window.innerHeight-24))+"px";
 }
 window.addEventListener("resize",()=>{
  const rect=pasteboard.getBoundingClientRect();
  placeInputAnchor(rect.left,rect.top+10);
 });
 function focusCapture(x,y){
  placeInputAnchor(x,y);
  // Must run synchronously inside the trusted click gesture; a setTimeout here
  // is rejected by iOS Safari and Android Chrome.
  try{pasteboard.focus({preventScroll:true});}catch(_){}
 }
 function isDisplaySurface(target){
  return !!target&&(target.closest("#screen")||target.tagName==="CANVAS");
 }
 function inInputZone(y){
  // Only the bottom composer strip. Tapping chat content, buttons or panels
  // must not open the keyboard.
  return !MOBILE||y>=window.innerHeight*0.78;
 }
 let touchStart=null,touchLastY=0,touchMoved=false,suppressClick=false;
 document.addEventListener("touchstart",e=>{
  if(e.touches.length!==1){touchStart=null;return;}
  const touch=e.touches[0];
  touchStart={x:touch.clientX,y:touch.clientY,time:Date.now()};
  touchLastY=touch.clientY;touchMoved=false;suppressClick=false;
 },{capture:true,passive:true});
 document.addEventListener("touchmove",e=>{
  if(!touchStart||e.touches.length!==1||!isDisplaySurface(e.target))return;
  const touch=e.touches[0];
  const dy=touch.clientY-touchLastY;
  const totalX=Math.abs(touch.clientX-touchStart.x);
  const totalY=Math.abs(touch.clientY-touchStart.y);
  if(totalY<10&&!touchMoved)return;
  if(totalY>totalX){
   e.preventDefault();
   touchMoved=true;suppressClick=true;
   const screen=document.getElementById("screen");
   if(screen&&dy){
    screen.dispatchEvent(new WheelEvent("wheel",{
     deltaY:-dy*2,deltaMode:0,clientX:touch.clientX,clientY:touch.clientY,
     bubbles:true,cancelable:true
    }));
   }
   touchLastY=touch.clientY;
  }
 },{capture:true,passive:false});
 document.addEventListener("touchend",()=>{touchStart=null;},{capture:true,passive:true});
 // Browsers synthesize click after a real tap. Scroll/drag sets suppressClick,
 // so dragging never opens the keyboard or triggers the remote click handler.
document.addEventListener("click",e=>{
 if(nativeInput)return;
 if(e.target.closest("#float_menu,.menu,.modal"))return;
  if(!isDisplaySurface(e.target))return;
  const moved=suppressClick;suppressClick=false;
  if(moved)return;
  if(inInputZone(e.clientY))focusCapture(e.clientX,e.clientY);
  else if(document.activeElement===pasteboard)pasteboard.blur();
 },true);
 connect();
 // New channel handshakes only; failed or unacknowledged input is never replayed.
 // Never autofocus: phones reject it and it would pop the keyboard on load.
 // Focus only happens synchronously from a real canvas tap.
 document.addEventListener("connection-established",()=>{connect();});
 window.addEventListener("focus",()=>{if(!document.hidden)connect();});
 setInterval(()=>{if(ws&&ws.readyState===1&&!busy)ws.send(JSON.stringify({action:"status"}));},4000);
}
setup();
window.displayPilot={
 get status(){return {connected:!!session,composing,queued:queue.length,busy,hadConnection};},
 // Only state is exposed. No user text, image bytes, or session credentials.
};
})();

