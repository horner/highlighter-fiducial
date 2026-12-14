// Run the literal report script against a lightweight, file-only DOM fixture.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import vm from 'node:vm';
import {gunzipSync} from 'node:zlib';
import {setTimeout as sleep} from 'node:timers/promises';
const file=process.argv[2];
const doc=fs.readFileSync(file,'utf8');
const json=doc.match(/<script type="application\/json" id="volumes">([\s\S]*?)<\/script>/)[1];
const series=JSON.parse(json);
const js=doc.match(/<script>\s*([\s\S]*?)<\/script>/)[1];
let pixels;
const el=new Map();
function get(id){
  if(!el.has(id))el.set(id,{attrs:{},style:{},callbacks:{},textContent:'',value:'0',
    getContext(){return {createImageData(w,h){return {width:w,height:h,data:new Uint8ClampedArray(w*h*4)};},putImageData(i){pixels=i;}};},
    getBoundingClientRect(){return {left:0,top:0,width:320,height:320};},
    addEventListener(e,f){this.callbacks[e]=f;},setAttribute(k,v){this.attrs[k]=v;}});
  return el.get(id);
}
get('volumes').textContent=json;
const sandbox={document:{getElementById:get},DecompressionStream,Response,Uint16Array,Uint8Array,Blob,atob};
vm.runInNewContext(js,sandbox);
for(const [i,s] of series.entries()){
  if(i>0){get('stack').value=i;get('stack').callbacks.change();}
  for(let t=0;t<200&&!get('stage').textContent;t++)await sleep(30);
  assert(get('stage').textContent.includes('Plane '+(s.initial+1)+' of '+s.n));
  const native=gunzipSync(Buffer.from(s.gz,'base64'));
  const sampleX=s.w>>1,sampleY=s.h>>1;
  for(const at of [0,s.n-1,s.initial]){
    get('plane').value=at;get('plane').callbacks.input();
    get('plane-image').callbacks.click({clientX:160,clientY:160});
    const pix=native.readUInt16LE(2*(at*s.w*s.h+sampleY*s.w+sampleX));
    assert(get('pixel').textContent.includes(pix.toLocaleString('en-US')+' detector counts'));
    const displayed=Math.max(0,Math.min(255,Math.round((pix-s.low)*255/(s.high-s.low))));
    assert.equal(pixels.data[(sampleY*s.w+sampleX)*4],displayed);
    assert.equal(get('before').disabled,at===0);
    assert.equal(get('after').disabled,at===s.n-1);
  }
  console.log(s.label, 'first, selected and last plane plus native readout verified');
}
