// Offline Chromium QA using a dedicated, disposable headless profile.
import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {createHash} from "node:crypto";
import {readFile,writeFile,mkdir,mkdtemp} from "node:fs/promises";
import {resolve,basename,dirname,join} from "node:path";
import {fileURLToPath,pathToFileURL} from "node:url";
import {setTimeout as pause} from "node:timers/promises";

const root=resolve(dirname(fileURLToPath(import.meta.url)),"..");
const qa=join(root,"work","raw-view-QA");
const html=join(root,"outputs","Surface-series","Raw-fluorescence.html");
const url=pathToFileURL(html).href;
const noGL=process.argv.includes("--no-gl");
const results={forceCpu:noGL,exceptions:[],externalRequests:[],checks:{}};
const reference=JSON.parse(await readFile(join(qa,"reference.json"),"utf8"));
await readFile(html);
const profile=await mkdtemp(join(qa,"profile-"));
const browser=spawn("C:/Program Files/Google/Chrome/Application/chrome.exe",
  ["--headless=new","--disable-background-networking","--disable-sync","--disable-extensions","--disable-component-update",
    "--disable-default-apps","--disable-crash-reporter","--no-first-run","--no-default-browser-check","--no-proxy-server",
    "--remote-debugging-address=127.0.0.1","--remote-debugging-port=0","--enable-unsafe-swiftshader","--use-angle=swiftshader",
    "--user-data-dir="+profile,"about:blank"],{windowsHide:true,stdio:"ignore"});
const pending=new Map();
let ws,id=0,stage="initialization";
const event=(method,params={})=>new Promise((ok,bad)=>{
  ++id;pending.set(id,{ok,bad});ws.send(JSON.stringify({id,method,params}));
});
async function waitFor(fn,time=35000){
  const start=Date.now();let last;
  while(Date.now()-start<time){
    try{const r=await fn();if(r)return r;}catch(e){last=e;}
    await pause(150);
  }
  throw new Error(stage+": wait expired for "+String(fn).slice(0,150)+(last?" "+last:""));
}
async function evaluate(expression){
  const r=await event("Runtime.evaluate",{expression,awaitPromise:true,returnByValue:true});
  if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description??r.exceptionDetails.text);
  return r.result.value;
}
const afterPaint=()=>evaluate("new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))");
const get=sel=>evaluate(`document.querySelector(${JSON.stringify(sel)})?.textContent?.trim()`);
const val=sel=>evaluate(`document.querySelector(${JSON.stringify(sel)})?.value`);
async function change(sel,value,kind="change"){
  await evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(sel)});e.value=${JSON.stringify(String(value))};e.dispatchEvent(new Event(${JSON.stringify(kind)},{bubbles:true}));})()`);
  await afterPaint();
}
async function click(sel){
  await evaluate(`document.querySelector(${JSON.stringify(sel)}).click()`);await afterPaint();
}
async function bitmap(which){
  const d=await evaluate(`(()=>{const e=document.querySelector(${JSON.stringify(which)});e.scrollIntoView({block:"center"});const b=e.getBoundingClientRect(); const x=b.left+scrollX,y=b.top+scrollY;return {x:x+.18*b.width,y:y+.18*b.height,width:b.width*.64,height:b.height*.64,scale:1};})()`);
  await afterPaint();
  const {data}=await event("Page.captureScreenshot",{format:"png",captureBeyondViewport:true,clip:d});
  return createHash("sha256").update(Buffer.from(data,"base64")).digest("hex");
}
const sliceHash=()=>evaluate(`document.querySelector("#slice").toDataURL()`).then(s=>createHash("sha256").update(s).digest("hex"));
async function screen(name,scrollTo){
  if(scrollTo)await evaluate(`document.querySelector(${JSON.stringify(scrollTo)}).scrollIntoView({block:"start"})`);
  await afterPaint();
  const {data}=await event("Page.captureScreenshot",{format:"png",captureBeyondViewport:false});
  await writeFile(join(qa,name),Buffer.from(data,"base64"));
}
const setViewport=(w,h)=>event("Emulation.setDeviceMetricsOverride",{width:w,height:h,deviceScaleFactor:1,mobile:false});
async function go(link){
  const n=await event("Page.navigate",{url:link});assert(!n.errorText,n.errorText);
  await waitFor(()=>evaluate(`location.href===${JSON.stringify(link)}&&document.readyState==="complete"`));
}
async function pointAtCenter(){
  const pos=await evaluate(`(()=>{const e=document.querySelector("#slice");e.scrollIntoView({block:"center"});const b=e.getBoundingClientRect();return {x:b.left+b.width*(256.3/512),y:b.top+b.height*(256.3/512)};})()`);
  await event("Input.dispatchMouseEvent",{type:"mouseMoved",...pos});
  await event("Input.dispatchMouseEvent",{type:"mousePressed",button:"left",clickCount:1,...pos});
  await event("Input.dispatchMouseEvent",{type:"mouseReleased",button:"left",clickCount:1,...pos});
  await afterPaint();
  return get("#voxel-readout");
}
function centreMatches(txt,mode,i){
  const value=/Pixel \((\d+), (\d+)\) · ([\d,]+) detector counts/.exec(txt);
  if(!value||value[1]!==value[2]||!["255","256"].includes(value[1]))return false;
  return reference[mode]["center"+value[1]][i]===Number(value[3].replaceAll(",",""));
}
try{
  const port=await waitFor(async()=>parseInt(await readFile(join(profile,"DevToolsActivePort"),"utf8"),10));
  const tab=await waitFor(async()=>(await(await fetch("http://127.0.0.1:"+port+"/json/list")).json()).find(t=>t.type==="page"&&t.url==="about:blank"));
  ws=new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((ok,bad)=>{ws.addEventListener("open",ok,{once:true});ws.addEventListener("error",bad,{once:true});});
  ws.addEventListener("message",e=>{
    const m=JSON.parse(e.data);
    if(m.id){const h=pending.get(m.id);if(h){pending.delete(m.id);m.error?h.bad(Error(m.error.message)):h.ok(m.result);}}
    if(m.method==="Runtime.exceptionThrown")results.exceptions.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text);
    if(m.method==="Network.requestWillBeSent"&&/^https?:/.test(m.params.request.url))results.externalRequests.push(m.params.request.url);
  });
  await event("Page.enable");await event("Network.enable");await event("Runtime.enable");
  await event("Network.emulateNetworkConditions",{offline:true,latency:0,downloadThroughput:0,uploadThroughput:0});
  if(noGL)await event("Page.addScriptToEvaluateOnNewDocument",{source:`const oldContext=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext=function(kind,...args){return ['webgl','webgl2','experimental-webgl'].includes(kind)?null:oldContext.call(this,kind,...args);};`});
  await setViewport(1280,900);stage="load and native slice";await go(url);
  await waitFor(()=>evaluate(`(()=>{const c=document.querySelector("#slice");if(!c||c.width!==512||document.querySelector("#volume").clientWidth===0)return false;const g=c.getContext("2d"), a=g.getImageData(0,0,512,512).data;let low=255,high=0;for(let i=0;i<a.length;i+=196){low=Math.min(low,a[i]);high=Math.max(high,a[i]);}return high-low>10;})()`));
  results.checks.header=await evaluate("document.querySelector('h1').textContent");
  results.checks.initialStatus=await get("#status");
  assert.equal(await val("#detector"),"nsparc");
  assert.deepEqual(await evaluate("['width','height'].map(k=>document.querySelector('#slice')[k])"),[512,512]);

  for(const mode of ["nsparc","ax"]){
    stage="raw readouts for "+mode;
    if(await val("#detector")!==mode)await change("#detector",mode);
    results.checks[mode]={};
    let previous=null;
    for(const k of [0,6,12]){
      await change("#z-index",k,"input");
      let text="";
      await waitFor(async()=>{await change("#z-index",k,"input");text=await pointAtCenter();return centreMatches(text,mode,k);});
      const frame=await sliceHash();assert.notEqual(frame,previous);previous=frame;
      const label=await get("#plane-label");const numbers=(label.match(/[\d,]+(?:\.\d+)?/g)||[]).map(x=>Number(x.replaceAll(",","")));
      const expectedZ=reference[mode].stageZ[k];assert(numbers.some(x=>Math.abs(x-expectedZ)<=.11),`Unexpected stage Z (${mode} plane ${k+1}): ${label}; expected ${expectedZ}`);
      results.checks[mode][k]={expectedZ,label,voxelReadout:text,frameHash:frame};
    }
  }
  stage="volume projection and rotation";
  await change("#detector","nsparc");await change("#z-index",6,"input");
  await waitFor(async()=>centreMatches(await pointAtCenter(),"nsparc",6));
  const a=await bitmap("#volume");const angle=await get("#angle-readout");await click("#rotate-right");
  const b=await bitmap("#volume");assert.notEqual(a,b,"Rotation failed to change central rendered volume");
  assert.notEqual(await get("#angle-readout"),angle,"Angle did not change");
  const dragOrigin=await evaluate('(()=>{const c=document.querySelector("#volume");c.scrollIntoView({block:"center"});const r=c.getBoundingClientRect();return {x:r.left+r.width/2,y:r.top+r.height/2};})()');
  const dragStart=await get("#angle-readout");
  await event("Input.dispatchMouseEvent",{type:"mouseMoved",...dragOrigin});
  await event("Input.dispatchMouseEvent",{type:"mousePressed",button:"left",buttons:1,clickCount:1,...dragOrigin});
  const dragEnd={x:dragOrigin.x+50,y:dragOrigin.y+30};
  await event("Input.dispatchMouseEvent",{type:"mouseMoved",button:"left",buttons:1,...dragEnd});
  await event("Input.dispatchMouseEvent",{type:"mouseReleased",button:"left",clickCount:1,...dragEnd});
  await afterPaint();
  assert.notEqual(await get("#angle-readout"),dragStart,"Canvas drag did not rotate");
  assert.notEqual(await bitmap("#volume"),b,"Canvas drag did not move fluorescence");
  results.checks.directDrag=true;
  await click("#front-view");const front=await bitmap("#volume");await click("#side-view");const side=await bitmap("#volume");
  assert.notEqual(front,side,"Face-on and side render identically");await click("#reset-view");
  results.checks.rotation={rotated:true,frontHash:front,sideHash:side};
  const modes=await evaluate("[...document.querySelector('#projection').options].map(x=>x.value)");
  if(modes.includes("alpha")){
    const init=await bitmap("#volume");await change("#projection","alpha");const trans=await bitmap("#volume");
    assert.notEqual(init,trans);await change("#projection","mip");results.checks.modeSwitch=true;
  }
  const previousScale=await val("#z-scale");
  await change("#z-scale","1");await click("#side-view");const s1=await bitmap("#volume");
  await change("#z-scale","12");const s12=await bitmap("#volume");assert.notEqual(s1,s12);
  await change("#z-scale",previousScale);await click("#reset-view");
  await change("#z-index",0,"input");await click("#clip");const singlePlane=await bitmap("#volume");
  assert((await get("#extent-note")).includes("1–1"));
  await change("#z-index",12,"input");const fullStack=await bitmap("#volume");
  assert((await get("#extent-note")).includes("1–13"));
  assert.notEqual(singlePlane,fullStack,"Axial clipping did not change volume");
  await click("#clip");await change("#z-index",6,"input");
  results.checks.clipChangesVolume=true;

  stage="contrast and layout";
  const gamma=Number(await val("#gamma"));const beforeGamma=await sliceHash();
  await change("#gamma",gamma===1?1.5:1,"input");assert.notEqual(await sliceHash(),beforeGamma,"Gamma did not change visible slice");
  await change("#gamma",gamma,"input");
  results.checks.contrastChangesPixels=true;
  await screen("desktop"+(noGL?"-cpu":"")+".png","#viewer");
  await setViewport(390,844);await afterPaint();
  results.checks.mobile=await evaluate("({screen:innerWidth,width:document.documentElement.scrollWidth,canvases:[...document.querySelectorAll('#volume,#slice')].map(c=>[c.id,c.clientWidth,c.clientHeight])})");
  assert(results.checks.mobile.width<=391);assert(results.checks.mobile.canvases.every(item=>item[1]>100&&item[1]<=390));
  await screen("mobile"+(noGL?"-cpu":"")+".png","#viewer");await setViewport(1280,900);

  stage="report navigation";
  const originals=["Run-record.html","3D-surface.html"];
  for(const name of originals){
    const u=pathToFileURL(join(dirname(html),name)).href;
    assert(await evaluate(`[...document.links].some(a=>a.href===${JSON.stringify(u)})`));
    await go(u);assert(await evaluate(`[...document.links].some(a=>a.href===${JSON.stringify(url)})`));await go(url);
  }
  results.checks.navigation=true;
  if(!noGL){
    stage="static fallback";
    await event("Emulation.setScriptExecutionDisabled",{value:true});await event("Page.reload",{ignoreCache:true});await pause(750);
    results.checks.noJavascriptFigures=await evaluate("[...document.images].filter(i=>i.clientWidth>20&&i.naturalWidth>100).map(i=>i.alt)");
    assert(results.checks.noJavascriptFigures.length>0);
  }
  assert.deepEqual(results.exceptions,[]);assert.deepEqual(results.externalRequests,[]);
  console.log(JSON.stringify(results,null,2));
}catch(err){results.failure={stage,error:String(err)};console.error(results.failure);process.exitCode=1;}
finally{
  await writeFile(join(qa,noGL?"no-webgl-checks.json":"checks.json"),JSON.stringify(results,null,2));
  if(ws?.readyState===WebSocket.OPEN){ws.send(JSON.stringify({id:++id,method:"Browser.close"}));await pause(350);ws.close();}
  if(browser.exitCode===null)browser.kill();
}
