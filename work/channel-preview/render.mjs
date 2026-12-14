// Render each measured channel with the same projection and optical sampling as the single-channel viewer.
import assert from 'node:assert/strict';
import {createHash} from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import vm from 'node:vm';
import {gunzipSync} from 'node:zlib';

const here=path.dirname(fileURLToPath(import.meta.url));
const data=path.join(here,'source');
const series=JSON.parse(fs.readFileSync(path.join(data,'data.json'))).series.nsparc;
const code=fs.readFileSync(path.join(here,'..','raw_ink_volume.js'),'utf8');
const runner={window:{devicePixelRatio:1},requestAnimationFrame:()=>1,cancelAnimationFrame(){},setTimeout:()=>0,clearTimeout(){}};
vm.createContext(runner);
vm.runInContext(code,runner);
const cw=650,ch=526;
const panels=[];
for(const wave of [405,488,561,640]){
  const c=series.channels[String(wave)];
  const raw=gunzipSync(fs.readFileSync(path.join(data,c.file)));
  assert.equal(createHash('sha256').update(raw).digest('hex'),c.rawSha256);
  const voxels=new Uint16Array(raw.buffer,raw.byteOffset,raw.byteLength/2);
  let rendered=null,hull=[];
  const ctx={createImageData:(w,h)=>({width:w,height:h,data:new Uint8ClampedArray(4*w*h)}),
    putImageData:i=>{rendered=i;},save(){},restore(){},setLineDash(){},beginPath(){},moveTo(x,y){hull=[[x,y]];},
    lineTo(x,y){hull.push([x,y]);},closePath(){},stroke(){}};
  const canvas={getContext:()=>ctx,getBoundingClientRect:()=>({width:cw,height:ch})};
  const renderer=runner.window.InkVolume.create(canvas);
  renderer.setVolume({width:512,height:512,depth:13,xyUm:series.xyUm,zs:series.zs,bitMax:4095,voxels});
  const options={...c.display,mode:'mip',box:true,yaw:-22,pitch:48,zScale:8,zoom:1};
  renderer.setOptions(options);
  const stat=renderer.draw();
  assert.equal(stat.displayedPlanes,13);
  assert.equal(stat.rasterWidth,cw);
  const grey=Buffer.alloc(cw*ch);
  for(let i=0;i<grey.length;++i){grey[i]=rendered.data[i*4];}
  fs.writeFileSync(path.join(here,`mip-${wave}.pgm`),Buffer.concat([Buffer.from(`P5\n${cw} ${ch}\n255\n`),grey]));
  panels.push({wave,rawSha256:c.rawSha256,display:c.display,stat,options,hull});
  renderer.destroy();
}
fs.writeFileSync(path.join(here,'projections.json'),JSON.stringify(panels,null,2));
