// Offline Chromium QA using a dedicated, disposable headless profile.
import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {gunzipSync} from "node:zlib";
import {createHash} from "node:crypto";
import {readFile,writeFile,mkdir,mkdtemp} from "node:fs/promises";
import {resolve,basename,dirname,join} from "node:path";
import {fileURLToPath,pathToFileURL} from "node:url";
import {setTimeout as pause} from "node:timers/promises";

const root=resolve(dirname(fileURLToPath(import.meta.url)),"..");
const qa=join(root,"work","multi-view-QA");
const html=join(root,"outputs","Surface-series","Raw-fluorescence.html");
const url=pathToFileURL(html).href;
const noGL=process.argv.includes("--no-gl");
const results={forceCpu:noGL,exceptions:[],externalRequests:[],checks:{}};
const folder=join(root,"work","channel-volume");
const meta=JSON.parse(await readFile(join(folder,"data.json"),"utf8"));
const reference=JSON.parse(await readFile(join(folder,"reference-pixels.json"),"utf8"));
const waves=meta.order, volumes={};
for(const key of ["nsparc","ax"]){
  volumes[key]={};
  for(const w of waves) {
    const data=gunzipSync(await readFile(join(folder,meta.series[key].channels[w].file)));
    assert.equal(createHash("sha256").update(data).digest("hex"),meta.series[key].channels[w].rawSha256);
    volumes[key][w]=data;
  }
  for(const row of reference[key]) for(const w of waves) {
    assert.equal(volumes[key][w].readUInt16LE(2*((row.plane*512+row.y)*512+row.x)),row.counts[w]);
  }
}
await mkdir(qa,{recursive:true});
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
const selectedBands=()=>evaluate(`[405,488,561,640].filter(w=>document.getElementById("band-"+w).checked)`);
const volumeHash=()=>evaluate('document.getElementById("volume").toDataURL()').then(v=>createHash("sha256").update(v).digest("hex"));
async function waitVolume(){
  await waitFor(async()=>{const v=await volumeHash();await pause(180);return v===await volumeHash();},18000);
}
async function selectPixel(x,y){
  await evaluate(`(()=>{const el=document.querySelector("#slice");const r=el.getBoundingClientRect();el.dispatchEvent(new MouseEvent("click",{clientX:r.left+(${x}+.5)*r.width/512,clientY:r.top+(${y}+.5)*r.height/512,bubbles:true}));})()`);
  const txt=await get("#voxel-readout");const coords=/Pixel \((\d+),\s*(\d+)\)/i.exec(txt);
  assert(coords,"No coordinates in "+txt);
  return {x:Number(coords[1]),y:Number(coords[2]),txt};
}
function native(key,k,x,y,w){
  return volumes[key][w].readUInt16LE(2*((k*512+y)*512+x));
}
async function checkVoxel(key,k,target){
  const {x,y,txt}=await selectPixel(...target);
  assert(Math.abs(x-target[0])<=2&&Math.abs(y-target[1])<=2,"Wrong selected pixel "+txt);
  for(const w of waves){
    const m=new RegExp(w+"\\s*nm\\s*[:·=]?\\s*([\\d,]+)","i").exec(txt);
    assert(m,"No "+w+" readout in "+txt);
    assert.equal(Number(m[1].replaceAll(",","")),native(key,k,x,y,w),`${key} ${k} (${x},${y}) ${w} nm`);
  }
  return {k,x,y,txt};
}
async function sliceAt(x,y){
  return evaluate(`Array.from(document.querySelector('#slice').getContext('2d').getImageData(${x},${y},1,1).data).slice(0,3)`);
}
function expectedRgb(key,k,x,y,enabled){
  const rgb=[0,0,0];
  for(const w of enabled){
    const ch=meta.series[key].channels[w],d=ch.display;
    const value=native(key,k,x,y,w),amp=Math.min(1,Math.max(0,(value-d.black)/(d.white-d.black)))**(1/d.gamma);
    for(let i=0;i<3;i++)rgb[i]+=amp*parseInt(ch.color.slice(1+2*i,3+2*i),16);
  }
  return rgb.map(v=>Math.min(255,Math.round(v)));
}
async function checkRgb(key,k,on){
  for(const [x,y] of [[255,255],[120,124],[200,110],[392,221],[288,347],[31,34],[105,456]]){
    const actual=await sliceAt(x,y),expected=expectedRgb(key,k,x,y,on);
    assert(actual.every((v,i)=>Math.abs(v-expected[i])<=3),
      `${key} ${k} ${on} at (${x},${y}): actual ${actual} expected ${expected}`);
  }
}
async function changeDetector(key){
  await change("#detector",key);
  await waitFor(async()=>!(await evaluate('document.getElementById("viewer").hidden')) && new RegExp(key==="ax"?"AX":"NSPARC","i").test(await get("#slice-kind")) && !(await get("#status")).toLowerCase().includes("loading"),30000);
  await afterPaint();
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


  assert.deepEqual(await selectedBands(),waves);
  for(const key of ["nsparc","ax"]){
    stage="raw and mixed readouts "+key;
    if(await val("#detector")!==key)await changeDetector(key);
    results.checks[key]=[];
    await click("#all-channels");
    for(const k of [0,meta.series[key].focusIndex,12]){
      await change("#z-index",k,"input");
      for(const xy of [[255,255],[350,64],[123,320]]){
        results.checks[key].push(await checkVoxel(key,k,xy));
      }
      const numbers=((await get("#plane-label")).match(/[\d,]+(?:\.\d+)?/g)||[]).map(x=>Number(x.replaceAll(",","")));
      assert(numbers.some(x=>Math.abs(x-meta.series[key].zs[k])<.011),"Unexpected physical stage Z");
      await checkRgb(key,k,waves);
    }
    stage="solo/merged channels "+key;
    const k=meta.series[key].focusIndex;
    await change("#z-index",k,"input");
    for(const w of waves){
      await click(`[data-solo="${w}"]`);assert.deepEqual(await selectedBands(),[w]);await checkRgb(key,k,[w]);
    }
    await click("#band-561");assert.deepEqual(await selectedBands(),[561,640]);
    await checkRgb(key,k,[561,640]);await click("#all-channels");
    assert.deepEqual(await selectedBands(),waves);
    for(const w of waves)await click("#band-"+w);
    assert.deepEqual(await selectedBands(),[]);await checkRgb(key,k,[]);
    await click("#all-channels");await checkRgb(key,k,waves);
  }
  stage="channel controls and detector context";
  await click('[data-solo="488"]');await click("#band-561");await click("#rotate-right");
  await change("#z-index",4,"input");const angle0=await get("#angle-readout");
  await changeDetector("nsparc");assert.deepEqual(await selectedBands(),[488,561]);
  assert.equal(await get("#angle-readout"),angle0);assert.equal(await val("#z-index"),"4");
  await checkRgb("nsparc",4,[488,561]);results.checks.remembersContext=true;
  for(const w of waves){
    if((await selectedBands()).includes(w))continue;
    await click("#band-"+w);
  }
  await click("#reset-view");await change("#z-index",6,"input");
  stage="per-channel contrast";
  await change("#contrast-band","405");const black405=await val("#black");
  const white405=await val("#white");const gamma405=await val("#gamma");
  const rgb0=await sliceHash();
  await change("#white",Number(white405)*2);
  await change("#gamma","2","input");
  assert.notEqual(await sliceHash(),rgb0);
  await change("#contrast-band","488");
  assert.equal(Number(await val("#white")),meta.series.nsparc.channels["488"].display.white);
  await change("#contrast-band","405");
  assert.equal(Number(await val("#white")),Number(white405)*2);assert.equal(Number(await val("#gamma")),2);
  await changeDetector("ax");
  if(await val("#contrast-band")!=="405")await change("#contrast-band","405");
  assert.equal(Number(await val("#white")),meta.series.ax.channels["405"].display.white);
  await changeDetector("nsparc");
  if(await val("#contrast-band")!=="405")await change("#contrast-band","405");
  assert.equal(Number(await val("#white")),Number(white405)*2);
  await change("#black",black405);await change("#white",white405);await change("#gamma",gamma405,"input");
  assert.equal(await sliceHash(),rgb0);results.checks.independentContrast=true;
  stage="volume bands";
  const hashes=[];
  for(const w of waves){
    await click(`[data-solo="${w}"]`);await waitVolume();hashes.push(await volumeHash());
  }
  assert.equal(new Set(hashes).size,4,"Solo renders differ for all four bands");
  await click("#all-channels");await waitVolume();assert(!hashes.includes(await volumeHash()));
  results.checks.soloAndCompositeVolumes=true;
  stage="volume projection and rotation";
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
  await change("#contrast-band","488");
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
    await event("Emulation.setScriptExecutionDisabled",{value:true});await event("Page.reload",{ignoreCache:true});
    await waitFor(()=>evaluate("document.readyState==='complete' && [...document.images].some(i=>i.clientWidth>20&&i.naturalWidth>100)"));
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
