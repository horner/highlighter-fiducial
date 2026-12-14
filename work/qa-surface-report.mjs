import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {createHash} from 'node:crypto';
import {mkdir, mkdtemp, readFile, writeFile} from 'node:fs/promises';
import {resolve, join, basename, dirname} from 'node:path';
import {pathToFileURL, fileURLToPath} from 'node:url';
import {setTimeout as nap} from 'node:timers/promises';

const root=resolve(dirname(fileURLToPath(import.meta.url)),'..');
const page=resolve(root, process.argv[2] || 'outputs/Surface-series/3D-surface.html');
const report=join(dirname(page),'Run-record.html');
const output=join(root,'work','surface-page-QA');
await mkdir(output,{recursive:true});
await readFile(page);
// Use a new disposable profile and the ephemeral DevTools port written by exactly that browser.
const profile=await mkdtemp(join(output,'isolated-profile-'));
const exe='C:/Program Files/Google/Chrome/Application/chrome.exe';
const proc=spawn(exe,['--headless=new','--disable-background-networking','--disable-sync','--disable-extensions',
  '--disable-component-update','--disable-default-apps','--disable-crash-reporter','--no-first-run',
  '--no-default-browser-check','--no-proxy-server','--remote-debugging-address=127.0.0.1',
  '--remote-debugging-port=0','--user-data-dir='+profile,'about:blank'], {windowsHide:true,stdio:'ignore'});
const state={consoleErrors:[],externalRequests:[],checks:{}};
let socket, id=0, seq=0;
const handles=new Map();
let commands;
const until=async (probe,timeout=25000)=>{
  const started=Date.now();
  while(Date.now()-started<timeout){let result;try{result=await probe();}catch{} if(result)return result; await nap(120);}
  throw new Error('Timeout waiting for '+String(probe).slice(0,130));
};
async function request(method,params={}) {
  const cmd=++id, response=new Promise((resolve,reject)=>handles.set(cmd,{resolve,reject}));
  socket.send(JSON.stringify({id:cmd,method,params}));
  return response;
}
const js=async(expression)=>{const d=await request('Runtime.evaluate',{expression,awaitPromise:true,returnByValue:true});
  if(d.exceptionDetails)throw Error(d.exceptionDetails.exception?.description || d.exceptionDetails.text);
  return d.result.value;};
const render=async()=>{await js('new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)))');};
async function screenshot(name){const {data}=await request('Page.captureScreenshot',{format:'png',captureBeyondViewport:false}); await writeFile(join(output,name),Buffer.from(data,'base64'));}
async function navigate(path){
  const url=pathToFileURL(path).href;const d=await request('Page.navigate',{url});
  assert(!d.errorText,d.errorText);await until(()=>js('document.readyState==="complete" && location.href==='+JSON.stringify(url)));
}
const snapshot=()=>js(`(()=>{const sel=document.querySelector('select[data-key="field"]'),canvas=document.querySelector('canvas[data-plot="3d"]');
  return {title:document.title,selected:sel?.selectedOptions[0]?.text, options:sel&&[...sel.options].map(o=>o.text),
  status:document.querySelector('.sv-stats')?.textContent, empty:document.querySelector('.sv-empty')?.hidden===false,
  width:document.documentElement.scrollWidth, viewport:innerWidth, panel:canvas&&[canvas.clientWidth,canvas.clientHeight],
  map:getComputedStyle(document.querySelector('.sv-map')).display};})()`);
const select=async (needle)=>{
  await js(`(()=>{const s=document.querySelector('select[data-key="field"]'),o=[...s.options].find(o=>o.text.toLowerCase().includes(${JSON.stringify(needle)}));if(!o)throw Error('missing mark');s.value=o.value;s.dispatchEvent(new Event('change',{bubbles:true}));})()`);await render();
};
const hash=async(sel)=>createHash('sha256').update(await js(`document.querySelector(${JSON.stringify(sel)}).toDataURL()`)).digest('hex');
const thumb=async()=>{await js("document.getElementById('surface-explorer').scrollIntoView({block:'start'});");await render();};
const viewport=async(w,h)=>request('Emulation.setDeviceMetricsOverride',{width:w,height:h,deviceScaleFactor:1,mobile:false});
const stub=async(desired)=>{
  // Keep DOM access to permit evaluation of layout while site scripts are disabled.
  return js(`(()=>{const box=el=>{const r=el.getBoundingClientRect();return r.width>10&&r.height>10&&getComputedStyle(el).visibility!=='hidden';};return {
    heading:document.querySelector('h1')?.textContent, canvases:[...document.querySelectorAll('canvas')].filter(box).length,
    images:[...document.images].filter(im=>box(im)&&im.complete&&im.naturalWidth>50).map(im=>({alt:im.alt,width:im.naturalWidth,height:im.naturalHeight})),
    tables:[...document.querySelectorAll('table')].filter(box).length,
    reportLink:[...document.links].some(a=>a.href.endsWith('/Run-record.html'))};})()`);
};
try {
  const port=await until(async()=>parseInt(await readFile(join(profile,'DevToolsActivePort'),'utf8'),10));
  const tabs=await until(async()=>{const t=await (await fetch('http://127.0.0.1:'+port+'/json/list')).json();return t.filter(x=>x.type==='page'&&x.url==='about:blank')[0];});
  socket=new WebSocket(tabs.webSocketDebuggerUrl);
  await new Promise((ok,bad)=>{socket.addEventListener('open',ok,{once:true});socket.addEventListener('error',bad,{once:true});});
  socket.addEventListener('message',e=>{const m=JSON.parse(e.data);
    if(m.id){const h=handles.get(m.id);if(h){handles.delete(m.id);if(m.error)h.reject(Error(m.error.message));else h.resolve(m.result);}}
    else if(m.method==='Runtime.exceptionThrown')state.consoleErrors.push(m.params.exceptionDetails.exception?.description||m.params.exceptionDetails.text);
    else if(m.method==='Network.requestWillBeSent'){const u=m.params.request.url;if(/^https?:\/\//i.test(u))state.externalRequests.push(u);}
  });
  await request('Page.enable'); await request('Runtime.enable');await request('Network.enable');
  await request('Network.emulateNetworkConditions',{offline:true,latency:0,downloadThroughput:0,uploadThroughput:0});
  await viewport(1365,950);await navigate(page);await render();
  state.checks.desktop=await snapshot();
  assert.equal(state.checks.desktop.options.length,5);
  assert.match(state.checks.desktop.selected,/graffiti yellow/i);assert(!state.checks.desktop.empty);
  assert.match(state.checks.desktop.status,/43 of 352/);
  const control=async(key,value)=>{
    await js(`(()=>{const node=document.querySelector('[data-key="${key}"]');node.value=${JSON.stringify(value)};node.dispatchEvent(new Event('change'));})()`);
    await render();
  };
  assert.equal(await js("document.querySelector('[data-key=datum]').value"),'stage');
  await control('datum','relative');
  assert.match(await js("document.querySelector('[data-key=legend-title]').textContent"),/relative/i);
  await control('datum','stage');
  await select('graffiti green');
  assert.match((await snapshot()).status,/2 of 352/);
  await select('graffiti yellow');
  await control('signal','ink');
  assert.match((await snapshot()).status,/693 of 1024/);
  await control('signal','light');
  assert.match((await snapshot()).status,/43 of 352/);
  assert(state.checks.desktop.width<=state.checks.desktop.viewport+1);
  await thumb();await screenshot('desktop-P3.png');
  const canvas='canvas[data-plot="3d"]';
  const original=await hash(canvas);
  await js(`document.querySelector('${canvas}').focus()`);
  await request('Input.dispatchKeyEvent',{type:'keyDown',key:'ArrowRight',code:'ArrowRight',windowsVirtualKeyCode:39});
  await request('Input.dispatchKeyEvent',{type:'keyUp',key:'ArrowRight',code:'ArrowRight',windowsVirtualKeyCode:39});
  await render();state.checks.keyboardChanged=await hash(canvas)!==original;assert(state.checks.keyboardChanged);
  await js("document.querySelector('[data-action=reset]').click()");await render();assert.equal(await hash(canvas),original);
  const defaultScale=await js("document.querySelector('[data-key=scale]').value");
  await js("document.querySelector('[data-key=scale]').value='1'; document.querySelector('[data-key=scale]').dispatchEvent(new Event('change'));");await render();
  state.checks.trueScaleChangesRendering=await hash(canvas)!==original;assert(state.checks.trueScaleChangesRendering);
  await js(`document.querySelector('[data-key=scale]').value=${JSON.stringify(defaultScale)}; document.querySelector('[data-key=scale]').dispatchEvent(new Event('change'));`);await render();
  assert.equal(await hash(canvas),original);
  await select('sharpie');state.checks.sharpie=await snapshot();assert(state.checks.sharpie.empty);
  await screenshot('desktop-P5.png');await select('graffiti yellow');assert(!(await snapshot()).empty);
  await viewport(390,844);await render();await thumb();state.checks.mobile=await snapshot();
  assert(state.checks.mobile.width<=state.checks.mobile.viewport+1,'Mobile content overflows page width');
  await screenshot('mobile-P3.png');
  await viewport(1365,950);await navigate(report);
  const dest=pathToFileURL(page).href;const returnDest=pathToFileURL(report).href;
  assert(await js(`[...document.links].some(a=>a.href===${JSON.stringify(dest)})`),'No outgoing link to 3D');
  await js(`[...document.links].find(a=>a.href===${JSON.stringify(dest)}).click()`);
  await until(()=>js(`location.href===${JSON.stringify(dest)}&&document.readyState==="complete"`));
  assert(await js(`[...document.links].some(a=>a.href===${JSON.stringify(returnDest)})`),'No return link');
  state.checks.navigation=true;await request('Emulation.setEmulatedMedia',{media:'print'});await render();
  state.checks.print=await stub();assert(state.checks.print.images.length>0,'No visible figure in print');
  await request('Emulation.setEmulatedMedia',{media:'screen'});
  await request('Emulation.setScriptExecutionDisabled',{value:true});await request('Page.reload',{ignoreCache:true});await nap(1000);
  state.checks.noJavascript=await stub();
  assert.equal(state.checks.noJavascript.canvases,0);assert(state.checks.noJavascript.images.length>0,'No visible resolved static fallback');
  await screenshot('without-JavaScript.png');
  assert.deepEqual(state.externalRequests,[]);assert.deepEqual(state.consoleErrors,[]);
  console.log(JSON.stringify(state,null,2));
} finally {
  await writeFile(join(output,'checks.json'),JSON.stringify(state,null,2));
  if(socket?.readyState===WebSocket.OPEN){socket.send(JSON.stringify({id:++id,method:'Browser.close'}));await nap(300);socket.close();}
  if(proc.exitCode===null)proc.kill();
}
