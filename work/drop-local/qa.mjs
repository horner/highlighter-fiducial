import assert from "node:assert/strict";
import {spawn,spawnSync} from "node:child_process";
import {readFile,writeFile,mkdtemp} from "node:fs/promises";
import {join,dirname,resolve} from "node:path";
import {fileURLToPath,pathToFileURL} from "node:url";
import {setTimeout as delay} from "node:timers/promises";
import {createHash} from "node:crypto";
const here=dirname(fileURLToPath(import.meta.url));
const source=resolve(here,process.argv[2]??"../graffiti-yellow-488-dropoff.html");
const page=join(here,"wrapped.html");
const renderer="C:/Users/AX Confocal/.codex/plugins/cache/openai-curated-remote/visualize/1.0.131/skills/visualize/scripts/render.py";
const rr=spawnSync("python",["-B",renderer,source,page,"--force"],{encoding:"utf8",windowsHide:true});
if(rr.status!==0)throw Error(rr.stderr);
const headless=spawn("C:/Program Files/Google/Chrome/Application/chrome.exe",[
  "--headless=new","--disable-background-networking","--disable-sync","--disable-extensions",
  "--disable-component-update","--disable-default-apps","--disable-crash-reporter","--disable-site-isolation-trials",
  "--no-first-run","--no-default-browser-check","--no-proxy-server","--remote-debugging-address=127.0.0.1",
  "--remote-debugging-port=0","--user-data-dir="+(global.profile=await mkdtemp(join(here,"profile-"))),"about:blank"
],{stdio:"ignore",windowsHide:true});
let ws,seq=0,context=0,stage="boot",ctxs=[],errors=[],requests=[],pending=new Map();
const checks={};
async function until(fn,time=12000){const t=Date.now();let err;while(Date.now()-t<time){try{const v=await fn();if(v)return v;}catch(e){err=e;}await delay(75);}throw Error(stage+" timeout "+(err??""));}
function send(method,params={}){return new Promise((ok,bad)=>{const id=++seq;pending.set(id,{ok,bad});ws.send(JSON.stringify({id,method,params}));});}
async function ev(expression,ctx=context){const opts={expression,returnByValue:true,awaitPromise:true};if(ctx)opts.contextId=ctx;
 const r=await send("Runtime.evaluate",opts);if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description??r.exceptionDetails.text);return r.result.value;}
const anim=()=>ev("new Promise(ok=>requestAnimationFrame(()=>requestAnimationFrame(ok)))");
const s=r=>`[data-ui="${r}"]`;
const sel=async(r,value)=>{await ev(`(()=>{const e=document.querySelector(${JSON.stringify(s(r))});e.value=${JSON.stringify(value)};e.dispatchEvent(new Event('input',{bubbles:true}));e.dispatchEvent(new Event('change',{bubbles:true}));})()`);await anim();};
const hash=async(role="volume")=>createHash("sha256").update(await ev(`document.querySelector('${s(role)}').toDataURL()`)).digest("hex");
async function signal(){return ev(`(()=>{const c=document.querySelector('${s("volume")}'), g=c.getContext('2d'),v=g.getImageData(0,0,c.width,c.height).data;let energy=0,max=0;for(let i=0;i<v.length;i+=28){const x=v[i]+v[i+1]+v[i+2];energy+=x;max=Math.max(max,x)}return [energy,max,c.width,c.height]})()`);}
const qs=r=>"document.querySelector("+JSON.stringify(s(r))+")";
try{
 const port=await until(async()=>parseInt(await readFile(join(profile,"DevToolsActivePort"),"utf8"),10));
 const tab=await until(async()=>(await(await fetch("http://127.0.0.1:"+port+"/json/list")).json()).find(t=>t.type==="page"));
 ws=new WebSocket(tab.webSocketDebuggerUrl);await new Promise((ok,bad)=>{ws.onopen=ok;ws.onerror=bad;});
 ws.onmessage=e=>{const m=JSON.parse(e.data),p=pending.get(m.id);if(p){pending.delete(m.id);m.error?p.bad(Error(m.error.message)):p.ok(m.result);}
   if(m.method==="Runtime.executionContextCreated")ctxs.push(m.params.context);
   if(m.method==="Runtime.exceptionThrown")errors.push(m.params.exceptionDetails.exception?.description??m.params.exceptionDetails.text);
   if(m.method==="Network.requestWillBeSent"&&/^https?:\/\//.test(m.params.request.url))requests.push(m.params.request.url);};
 await send("Runtime.enable");await send("Page.enable");await send("Network.enable");
 await send("Emulation.setDeviceMetricsOverride",{width:736,height:780,deviceScaleFactor:1,mobile:false});
 await send("Page.navigate",{url:pathToFileURL(page).href});
 stage="sandbox frame";
 context=await until(async()=>{for(const c of ctxs.filter(c=>c.auxData.isDefault).reverse()){
   try{if(await ev("!!document.querySelector('#p3-drop-plane')",c.id))return c.id;}catch{} }});
 assert(await ev("self!==top"));checks.sandbox=true;
 const close = (a,b) => Math.abs(a-b)<0.055;
 const reference = JSON.parse(await readFile(join(here,"validation.json"),"utf8"));
 const numeric=(t)=>[...t.matchAll(/[\d,]+(?:\.\d+)?/g)].map(x=>Number(x[0].replaceAll(",","")));
 for (const key of ["nsparc","ax","pilot"]){
   await sel("scan",key);
   for(const outcome of reference[key]){
     await sel("z",String(outcome.plane));await until(async()=>await ev('Array.from(document.querySelectorAll("#p3-drop-plane img")).every(im=>im.complete&&im.naturalWidth===192)'));
     const [Z]=numeric(await ev(qs("left-z")+".textContent"));
     const [ink,bg]=numeric(await ev(qs("counts")+".textContent"));
     const [net,pct]=numeric(await ev(qs("value")+".textContent"));
     assert(close(Z,outcome.z)&&close(ink,outcome.ink)&&close(bg,outcome.bg)&&close(net,outcome.net));
     if(key==="pilot"){assert(pct===undefined);assert(await ev(qs("peak")+".disabled"));}
     else {assert(close(pct,outcome.pct));}
     const val=await ev(`(()=>{const c=document.createElement("canvas");c.width=c.height=192;const ctx=c.getContext("2d");ctx.drawImage(${qs("left")},0,0);return ctx.getImageData(108,97,1,1).data[0]})()`);
     assert.equal(val,outcome.probe);
   }
   checks[key]=reference[key].length;
 }
 await sel("scan","nsparc");await ev(qs("peak")+".click()");assert.equal(+await ev(qs("z")+".value"),6);
 await ev(qs("high")+".click()");assert.equal(+await ev(qs("z")+".value"),13);await ev(qs("low")+".click()");assert.equal(+await ev(qs("z")+".value"),1);
 await anim();
 const screen=async n=>{const img=await send("Page.captureScreenshot",{format:"png"});await writeFile(join(here,n),Buffer.from(img.data,"base64"));};
 await screen("desktop.png");
 await send("Emulation.setDeviceMetricsOverride",{width:320,height:780,deviceScaleFactor:1,mobile:false});await delay(200);
 checks.mobile=await ev('({width:innerWidth,document:document.documentElement.scrollWidth,fieldWidth:document.querySelector("#p3-drop-plane img").getBoundingClientRect().width})');
 assert(checks.mobile.document<=checks.mobile.width);await screen("mobile.png");
 assert.deepEqual(errors,[]);checks.errors=errors;console.log(JSON.stringify(checks));

}catch(e){checks.failure={stage,error:String(e)};checks.errors=errors;checks.networkRequests=requests;console.error(checks);process.exitCode=1;}
finally {await writeFile(join(here,"checks.json"),JSON.stringify(checks,null,2));
 if(ws?.readyState===WebSocket.OPEN){ws.send(JSON.stringify({id:++seq,method:"Browser.close"}));await delay(220);ws.close();}if(headless.exitCode===null)headless.kill();}
