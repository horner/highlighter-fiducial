import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {mkdtemp, readFile} from 'node:fs/promises';
import {resolve, join} from 'node:path';
import {pathToFileURL} from 'node:url';
import {setTimeout as delay} from 'node:timers/promises';

const profile=await mkdtemp(resolve('work/inreport-qa/extended-profile-'));
const chrome=spawn('C:/Program Files/Google/Chrome/Application/chrome.exe',
  ['--headless=new','--disable-extensions','--disable-background-networking','--no-first-run',
   '--disable-sync','--disable-default-apps','--disable-component-update','--remote-debugging-port=0',
   '--user-data-dir='+profile,'about:blank'],{windowsHide:true,stdio:'ignore'});
const pending=new Map();
let ws,seq=0;
async function until(f){
  let seen;
  for(let i=0;i<180;i++){
    try{seen=await f();if(seen)return seen;}catch(e){seen=e;}
    await delay(200);
  }
  throw Error('Timed out: '+String(seen)+' '+f);
}
function call(method,params={}){
  return new Promise((ok,fail)=>{const id=++seq;pending.set(id,{ok,fail});ws.send(JSON.stringify({id,method,params}));});
}
async function evaluate(expression,contextId){
  const r=await call('Runtime.evaluate',{expression,contextId,returnByValue:true});
  if(r.exceptionDetails)throw Error(r.exceptionDetails.exception?.description??r.exceptionDetails.text);
  return r.result.value;
}
try{
  const port=await until(async()=>parseInt(await readFile(join(profile,'DevToolsActivePort'),'utf8'),10));
  const tab=await until(async()=>(await(await fetch('http://127.0.0.1:'+port+'/json/list')).json()).find(t=>t.type==='page'));
  ws=new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((ok,fail)=>{ws.onopen=ok;ws.onerror=fail;});
  ws.onmessage=e=>{const r=JSON.parse(e.data),p=pending.get(r.id);if(p){pending.delete(r.id);r.error?p.fail(Error(r.error.message)):p.ok(r.result);}};
  await call('Page.enable');await call('Runtime.enable');
  await call('Network.enable');
  await call('Network.emulateNetworkConditions',{offline:true,latency:0,downloadThroughput:0,uploadThroughput:0});
  for(const page of ['Raw-fluorescence.html','Run-record.html']){
    await call('Page.navigate',{url:pathToFileURL(resolve('outputs/Surface-series',page)).href+'#dropoff-488'});
    await until(()=>evaluate("document.querySelectorAll('#dropoff-488 iframe').length===3"));
    const header=await evaluate("document.querySelector('#dropoff-488 > p').innerText");
    assert(header.includes('293 newly acquired'));
    const overview=await evaluate("document.querySelectorAll('#dropoff-488 > p')[1].innerText");
    assert(overview.includes('14 of 51') && overview.includes('28.8'));
    const figure=await until(()=>evaluate("document.querySelector('#dropoff-488 > figure img').naturalWidth"));
    assert(figure>600);
    for(const [idx,expected] of [161,81,51].entries()){
      const href=await evaluate("(()=>{const f=document.querySelectorAll('#dropoff-488 iframe')["+idx+"];if(f.closest('details'))f.closest('details').open=true;f.scrollIntoView();return f.src;})()");
      const frame=await until(async()=>(await call('Page.getFrameTree')).frameTree.childFrames?.find(f=>f.frame.url===href));
      const {executionContextId:ctx}=await call('Page.createIsolatedWorld',{frameId:frame.frame.id});
      const raw=await until(()=>evaluate("!document.querySelector('#image')?.hidden && document.querySelector('#readout')?.innerText",ctx));
      assert(raw.includes(' of '+expected+' '));
      assert.equal(await evaluate("document.querySelector('#volume-mode').textContent",ctx),'Rotate in 3D');
      await evaluate("(()=>{const a=document.querySelector('#plane');a.value=1;a.dispatchEvent(new Event('input'));})()",ctx);
      await until(()=>evaluate("document.querySelector('#readout').innerText.startsWith('Plane 2 of ')",ctx));
      console.log(page,expected,'raw planes, functional slider, rotation available');
    }
    await call('Page.navigate',{url:'about:blank'});
    await until(()=>evaluate("document.URL==='about:blank'"));
  }
}finally{
  if(ws?.readyState===WebSocket.OPEN){ws.send(JSON.stringify({id:++seq,method:'Browser.close'}));await delay(300);ws.close();}
  if(chrome.exitCode===null)chrome.kill();
}
