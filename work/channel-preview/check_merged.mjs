// Produce the actual interactive-viewer raster and validate its merged pixels against four isolated views.
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
import {gunzipSync} from 'node:zlib';
import assert from 'node:assert/strict';

const here=path.dirname(fileURLToPath(import.meta.url)), src=path.join(here,'..','channel-volume');
const m=JSON.parse(fs.readFileSync(path.join(src,'data.json'))).series.nsparc;
globalThis.window={devicePixelRatio:1};
globalThis.requestAnimationFrame=()=>0;
globalThis.cancelAnimationFrame=()=>{};
await import(pathToFileURL(path.join(here,'..','multi_volume_engine.js')));
const rgb={405:[96,148,255],488:[83,239,129],561:[255,171,80],640:[235,101,222]};
const channels=Object.keys(rgb).map(id=>{
  const c=m.channels[id], bytes=gunzipSync(fs.readFileSync(path.join(src,c.file)));
  return {id,voxels:new Uint16Array(bytes.buffer,bytes.byteOffset,bytes.byteLength/2),color:rgb[id],...c.display};
});
let img,hull;
const ctx={createImageData:(w,h)=>({width:w,height:h,data:new Uint8ClampedArray(w*h*4)}),putImageData:value=>{img=value;},
  save(){},restore(){},setLineDash(){},beginPath(){},moveTo(x,y){hull=[[x,y]];},lineTo(x,y){hull.push([x,y]);},closePath(){},stroke(){}};
const canvas={getBoundingClientRect:()=>({width:600,height:486}),getContext:()=>ctx};
const engine=window.MultiInkVolume.create(canvas);
engine.setVolume({channels,width:m.width,height:m.height,depth:m.depth,xyUm:m.xyUm,zs:m.zs,bitMax:4095});
engine.setOptions({mode:'mip',box:true,yaw:-22,pitch:48,zScale:8,zoom:1});
function save(file){
  const st=engine.draw();
  const w=st.rasterWidth,h=st.rasterHeight;
  const a=Buffer.alloc(w*h*3);
  for(let i=0;i<w*h;i++)for(let c=0;c<3;c++)a[i*3+c]=img.data[i*4+c];
  fs.writeFileSync(path.join(here,`full-${file}.ppm`),Buffer.concat([Buffer.from(`P6\n${w} ${h}\n255\n`),a]));
  return a;
}
const all=save('merged'), sum=new Uint16Array(all.length);
for(const c of channels){
  engine.setOptions({channels:channels.map(d=>({id:d.id,enabled:c.id===d.id}))});
  const layer=save(c.id);
  for(let i=0;i<layer.length;i++)sum[i]+=layer[i];
}
let worst=0;
for(let i=0;i<all.length;i++)worst=Math.max(worst,Math.abs(all[i]-Math.min(255,sum[i])));
assert(worst<=2,'unexpected intensity algebra');
fs.writeFileSync(path.join(here,'full-hull.json'),JSON.stringify(hull));
engine.destroy();
console.log('Shared viewer projections passed; maximum merged discrepancy by adding separately rounded solo channels:',worst);
