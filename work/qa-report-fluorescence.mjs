import assert from "node:assert/strict";
import {spawn} from "node:child_process";
import {mkdir,mkdtemp,readFile,writeFile} from "node:fs/promises";
import {resolve,join} from "node:path";
import {pathToFileURL} from "node:url";
import {setTimeout as pause} from "node:timers/promises";

const qa=resolve("work/inreport-qa");await mkdir(qa,{recursive:true});
const profile=await mkdtemp(join(qa,"profile-"));
const chrome=spawn("C:/Program Files/Google/Chrome/Application/chrome.exe",["--headless=new","--disable-extensions","--disable-background-networking","--no-first-run","--disable-sync","--disable-default-apps","--disable-component-update","--remote-debugging-address=127.0.0.1","--remote-debugging-port=0","--user-data-dir="+profile,"about:blank"],{windowsHide:true,stdio:"ignore"});
const pending=new Map();let ws,id=0,phase="Startup";const errors=[],requests=[],checks={};
async function wait(f){
  const until=Date.now()+30000;let last;
  while(Date.now()<until){try{last=await f();if(last)return last;}catch(e){last=e;}await pause(100);}
  throw Error("Timed out during "+phase+" "+String(last));
}
function call(method,params={}){
  return new Promise((resolve,reject)=>{pending.set(++id,[resolve,reject]);ws.send(JSON.stringify({id,method,params}));});
}
async function js(expression){
  const r=await call("Runtime.evaluate",{expression,returnByValue:true,awaitPromise:true});
  if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description||r.exceptionDetails.text);
  return r.result.value;
}
const documentExpr="document.querySelector('#fluorescence-volume iframe').contentDocument";
const frameJs=expression=>js("(()=>{const doc="+documentExpr+";return "+expression+"})()");
const setViewport=(width,height)=>call("Emulation.setDeviceMetricsOverride",{width,height,deviceScaleFactor:1,mobile:false});
try{
  const port=await wait(async()=>parseInt(await readFile(join(profile,"DevToolsActivePort"),"utf8"),10));
  const tab=await wait(async()=>(await(await fetch("http://127.0.0.1:"+port+"/json/list")).json()).find(t=>t.type==="page"));
  ws=new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((done,fail)=>{ws.addEventListener("open",done,{once:true});ws.addEventListener("error",fail,{once:true});});
  ws.onmessage=e=>{const m=JSON.parse(e.data);
    if(m.id){const p=pending.get(m.id);if(p){pending.delete(m.id);m.error?p[1](Error(m.error.message)):p[0](m.result);}}
    if(m.method==="Runtime.exceptionThrown")errors.push(m.params.exceptionDetails.text);
    if(m.method==="Network.requestWillBeSent"&&/^https?:/.test(m.params.request.url))requests.push(m.params.request.url);
  };
  await call("Page.enable");await call("Runtime.enable");await call("Network.enable");
  await call("Network.emulateNetworkConditions",{offline:true,latency:0,downloadThroughput:0,uploadThroughput:0});
  await setViewport(1280,900);
  const url=pathToFileURL(resolve("outputs/Surface-series/Run-record.html")).href;
  await call("Page.navigate",{url});
  if(process.argv.includes("--inspect")){
    await pause(2000);console.log(await js(`(()=>{const frame=document.querySelector("#fluorescence-volume iframe"),d=frame?.contentDocument;return {url:location.href,parentTitle:document.title,frameTitle:d?.title,frameUrl:d?.URL,frameSrc:frame?.srcdoc.length,bodyHeight:d?.body?.getBoundingClientRect().height,frameChildren:d?.body?.children.length,scripts:d?.scripts?.length,status:d?.querySelector("#status")?.textContent,hidden:d?.querySelector("#viewer")?.hidden,live:document.querySelector("#fluorescence-volume")?.className}})()`));console.log(await call('Page.getFrameTree'));
  }
  phase="Full native viewer visible";await wait(()=>js("document.querySelector('#fluorescence-volume')?.classList.contains('viewer-live')"));
  const renderState=()=>frameJs("['width','height'].map(k=>doc.getElementById('slice')[k])");
  assert.deepEqual(await renderState(),[512,512]);
  assert.deepEqual(await frameJs("[405,488,561,640].map(w=>doc.getElementById('band-'+w).checked)"),[true,true,true,true]);
  const getChanged=()=>frameJs("doc.getElementById('volume').toDataURL().slice(100,300000)");
  phase="Solo changes 3D image";const all=await getChanged();await frameJs("doc.querySelector('[data-solo=\"488\"]').click()");
  await wait(async()=>await getChanged()!==all);
  assert.deepEqual(await frameJs("[405,488,561,640].map(w=>doc.getElementById('band-'+w).checked)"),[false,true,false,false]);
  const before=await frameJs("doc.getElementById('angle-readout').textContent");await frameJs("doc.getElementById('rotate-right').click()");
  await wait(async()=>await frameJs("doc.getElementById('angle-readout').textContent")!==before);
  await frameJs("(()=>{const e=doc.getElementById('detector');e.value='ax';e.dispatchEvent(new Event('change'));})()");
  phase="AX";await wait(()=>frameJs("/^AX/.test(doc.getElementById('slice-kind').textContent)"));
  checks.rotates=checks.ax=checks.channels=true;
  const layout=()=>js("(()=>{const frame=document.querySelector('#fluorescence-volume iframe'),d=frame.contentDocument,b=d.body.getBoundingClientRect();return {pageWidth:document.documentElement.scrollWidth,viewport:innerWidth,frameWidth:frame.clientWidth,frameContentWidth:d.documentElement.scrollWidth,frameHeight:frame.clientHeight,contentHeight:b.height,poster:getComputedStyle(document.querySelector('.volume-poster')).display}})()");
  await wait(async()=>{const r=await layout();return Math.abs(r.frameHeight-r.contentHeight)<5;});
  checks.desktop=await layout();
  phase="Mobile";await setViewport(390,844);await wait(async()=>{const r=await layout();return r.pageWidth<=390&&r.frameWidth<=390&&Math.abs(r.frameHeight-r.contentHeight)<5;});
  checks.mobile=await layout();assert(checks.mobile.frameContentWidth<=checks.mobile.frameWidth);
  await frameJs("doc.querySelector('details').open=true");
  await wait(async()=>{const r=await layout();return r.frameHeight>checks.mobile.frameHeight&&Math.abs(r.frameHeight-r.contentHeight)<5;});
  checks.mobileExpanded=await layout();
  phase="Print";await call("Emulation.setEmulatedMedia",{media:"print"});
  assert(await js("getComputedStyle(document.querySelector('.volume-poster')).display!=='none' && getComputedStyle(document.querySelector('#fluorescence-volume iframe')).display==='none'"));
  checks.print=true;
  phase="Page links";assert(await js("document.querySelector('.volume-links a').href.endsWith('/Raw-fluorescence.html')"));
  await call("Emulation.setEmulatedMedia",{media:"screen"});
  phase="Scripts disabled";await call("Emulation.setScriptExecutionDisabled",{value:true});
  await call("Page.reload",{ignoreCache:true});
  await wait(()=>js("document.readyState==='complete'&&document.querySelector('.volume-poster img')?.naturalWidth>100"));
  assert(await js("getComputedStyle(document.querySelector('.volume-poster')).display!=='none'"));
  checks.noJs=true;
  assert.deepEqual(errors,[]);assert.deepEqual(requests,[]);
  console.log(JSON.stringify(checks));
}finally{
  if(ws?.readyState===WebSocket.OPEN){ws.send(JSON.stringify({id:++id,method:"Browser.close"}));await pause(300);ws.close();}
  if(chrome.exitCode===null)chrome.kill();
  await writeFile(join(qa,"checks.json"),JSON.stringify({phase,checks,errors,requests},null,2));
}
