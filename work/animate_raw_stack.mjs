// Generate frames with the same raw 488 nm data, display transform and volume renderer as the report.
import {spawn} from "node:child_process";
import assert from "node:assert/strict";
import {readFile,writeFile,mkdir,mkdtemp} from "node:fs/promises";
import {join,resolve,dirname} from "node:path";
import {fileURLToPath,pathToFileURL} from "node:url";
import {setTimeout as nap} from "node:timers/promises";
import {createHash} from "node:crypto";
const root=resolve(dirname(fileURLToPath(import.meta.url)),".."),work=join(root,"work");
const out=join(work,"raw-view-QA","animation"),frameDir=join(out,"frames");
await mkdir(frameDir,{recursive:true});
const meta=JSON.parse(await readFile(join(work,"raw-ink","metadata.json"),"utf8")).series.nsparc;
const engine=await readFile(join(work,"raw_ink_volume.js"),"utf8");
const data=await readFile(join(work,"raw-ink",meta.file));
const fixture=join(out,"render-volume.html"),profile=await mkdtemp(join(out,"profile-"));
await writeFile(fixture,`<!doctype html><style>*{box-sizing:border-box}body{background:#0d1314;margin:0}canvas{width:512px;height:412px;display:block}</style><canvas id="movie" width="512" height="412"></canvas><script>${engine}</script>
<script>window.renderReady=(async()=>{const m=${JSON.stringify(meta)},compressed=Uint8Array.from(atob("${data.toString("base64")}"),c=>c.charCodeAt(0));const stream=new Blob([compressed]).stream().pipeThrough(new DecompressionStream('gzip'));const voxels=new Uint16Array(await new Response(stream).arrayBuffer());const canvas=document.getElementById('movie');window.renderer=window.InkVolume.create(canvas,(...a)=>window.status_=a);window.renderer.setVolume({voxels,width:m.width,height:m.height,depth:m.depth,zs:m.zs,xyUm:m.xyUm,bitMax:m.bitMax});window.renderFrame=(yaw,pitch)=>{window.renderer.setOptions({black:m.display.black,white:m.display.white,gamma:m.display.gamma,mode:'mip',zScale:8,zoom:1,yaw,pitch});window.renderer.draw();return true;};return true;})();</script>`);
const proc=spawn("C:/Program Files/Google/Chrome/Application/chrome.exe",
 ["--headless=new","--no-first-run","--disable-sync","--disable-default-apps","--disable-background-networking","--disable-extensions","--disable-component-update",
  "--enable-unsafe-swiftshader","--use-angle=swiftshader","--remote-debugging-port=0","--remote-debugging-address=127.0.0.1","--user-data-dir="+profile,"about:blank"],
 {windowsHide:true,stdio:"ignore"});
let ws,id=0;const messages=new Map();
const cmd=(m,p={})=>new Promise((ok,bad)=>{const i=++id;messages.set(i,{ok,bad});ws.send(JSON.stringify({id:i,method:m,params:p}));});
const js=async e=>{const r=await cmd("Runtime.evaluate",{expression:e,awaitPromise:true,returnByValue:true});if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);return r.result.value;};
const until=async fn=>{for(let i=0;i<160;i++){try{const v=await fn();if(v)return v;}catch{}await nap(100);}throw Error("browser failed to start");};
const hashes=new Set();
try{
 const port=await until(async()=>parseInt(await readFile(join(profile,"DevToolsActivePort"),"utf8"),10));
 const t=await until(async()=>(await(await fetch("http://127.0.0.1:"+port+"/json/list")).json()).find(x=>x.type==="page"&&x.url==="about:blank"));
 ws=new WebSocket(t.webSocketDebuggerUrl);await new Promise((ok,bad)=>{ws.onopen=ok;ws.onerror=bad;});
 ws.onmessage=e=>{const m=JSON.parse(e.data);if(m.id&&messages.has(m.id)){const h=messages.get(m.id);messages.delete(m.id);m.error?h.bad(Error(m.error.message)):h.ok(m.result);}};
 await cmd("Page.enable");await cmd("Runtime.enable");await cmd("Network.enable");
 await cmd("Network.emulateNetworkConditions",{offline:true,latency:0,downloadThroughput:0,uploadThroughput:0});
 await cmd("Emulation.setDeviceMetricsOverride",{width:512,height:412,deviceScaleFactor:1,mobile:false});
 await cmd("Page.navigate",{url:pathToFileURL(fixture).href});
 await until(()=>js("typeof window.renderReady!=='undefined'"));assert(await js("window.renderReady"));
 const angles=[];
 for(let i=0;i<40;i++){
   const t=2*Math.PI*i/40;
   const yaw=38*Math.sin(t)+18, pitch=44-35*Math.cos(t);
   await js(`window.renderFrame(${yaw},${pitch});new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))`);
   const shot=await cmd("Page.captureScreenshot",{format:"png",captureBeyondViewport:false});
   const bytes=Buffer.from(shot.data,"base64");
   hashes.add(createHash("sha256").update(bytes).digest("hex"));
   await writeFile(join(frameDir,"frame-"+String(i).padStart(2,"0")+".png"),bytes);
   angles.push([yaw,pitch]);
 }
 assert(hashes.size>=38,"Volume did not move across frames");
 await writeFile(join(out,"render-details.json"),JSON.stringify({angles,bitSha:meta.rawSha256,display:meta.display,status:await js("window.status_"),width:512,height:412},null,2));
 console.log("Rendered",hashes.size,"distinct native fluorescence projections.");
}finally{
 if(ws?.readyState===WebSocket.OPEN){ws.send(JSON.stringify({id:++id,method:"Browser.close"}));await nap(350);ws.close();}
 if(proc.exitCode===null)proc.kill();
}
