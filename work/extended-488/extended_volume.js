const volumeCanvas=el('volume');
const vctx=volumeCanvas.getContext('2d');
let volumePromise=null,scheduledFrame=null,volumeActive=false;
function showSlices(){
  volumeActive=false;
  el('volume-pane').hidden=true;el('slice-pane').hidden=false;
  el('slice-mode').setAttribute('aria-pressed','true');el('volume-mode').setAttribute('aria-pressed','false');
}
function volumeSamples(){
  if(!volumePromise){
    volumePromise=(async()=>{
      const source=atob(el('volume-data').textContent.trim());
      const packed=Uint8Array.from(source,c=>c.charCodeAt(0));
      const decoded=await new Response(new Blob([packed]).stream().pipeThrough(new DecompressionStream('gzip'))).arrayBuffer();
      const expected=model.width/2*model.height/2*model.planes.length;
      if(decoded.byteLength!==expected)throw new Error('Incomplete volume');
      return new Uint8Array(decoded);
    })();
  }
  return volumePromise;
}
function project(voxels){
  const yaw=Number(el('yaw').value)*Math.PI/180,tilt=Number(el('tilt').value)*Math.PI/180;
  const c=Math.cos(yaw),s=Math.sin(yaw),ct=Math.cos(tilt),st=Math.sin(tilt);
  const n=volumeCanvas.width, w=model.width/2,h=model.height/2, count=w*h;
  const fullX=model.width*model.pixel_um,fullY=model.height*model.pixel_um;
  const z0=model.planes[0].z,z1=model.planes.at(-1).z,centerZ=(z0+z1)/2;
  // A single uniform scale fits every rotation and preserves the measured physical aspect.
  const pxPerUm=(n-9)/Math.hypot(fullX,fullY,z1-z0);
  const xPixels=new Int16Array(count),yBelowCenter=new Float32Array(count);
  for(let j=0;j<h;j++)for(let i=0;i<w;i++){
    const x=((i+.5)/w-.5)*fullX,y=((j+.5)/h-.5)*fullY,k=j*w+i;
    xPixels[k]=Math.floor(n/2+(c*x+s*y)*pxPerUm);
    yBelowCenter[k]=n/2+(-s*x+c*y)*ct*pxPerUm;
  }
  const maximum=new Uint8Array(n*n);
  for(let k=0;k<model.planes.length;k++){
    const shift=(model.planes[k].z-centerZ)*st*pxPerUm, off=k*count;
    for(let i=0;i<count;i++){
      const pixel=Math.floor(yBelowCenter[i]-shift)*n+xPixels[i],v=voxels[off+i];
      if(v>maximum[pixel])maximum[pixel]=v;
    }
  }
  const image=vctx.createImageData(n,n);
  for(let i=0;i<maximum.length;i++){
    const p=i*4,v=maximum[i];
    image.data[p]=v;image.data[p+1]=v;image.data[p+2]=v;image.data[p+3]=255;
  }
  vctx.putImageData(image,0,0);
  const x0=35,y0=n-31;
  const axes=[[c,-s*ct,'X','#ffb86b'],[s,c*ct,'Y','#73d4dd'],[0,-st,'Z','#c9aeff']];
  vctx.lineWidth=1.5;vctx.font='10px sans-serif';
  for(const [dx,dy,label,color] of axes){
    if(Math.hypot(dx,dy)<.22)continue;
    vctx.strokeStyle=color;vctx.fillStyle=color;vctx.beginPath();
    vctx.moveTo(x0,y0);vctx.lineTo(x0+16*dx,y0+16*dy);vctx.stroke();
    vctx.fillText(label,x0+22*dx-3,y0+22*dy+3);
  }
  el('yaw-value').textContent=el('yaw').value+'°';el('tilt-value').textContent=el('tilt').value+'°';
}
function scheduleProjection(){
  if(!volumeActive||scheduledFrame!==null)return;
  scheduledFrame=requestAnimationFrame(async()=>{
    scheduledFrame=null;
    try{
      const voxels=await volumeSamples();
      if(volumeActive){project(voxels);el('volume-status').textContent='';}
    }catch(err){el('volume-status').textContent='Could not open the volume in this browser. '+err.message;}
  });
}
function showVolume(){
  volumeActive=true;++generation;
  el('slice-pane').hidden=true;el('volume-pane').hidden=false;
  el('slice-mode').setAttribute('aria-pressed','false');el('volume-mode').setAttribute('aria-pressed','true');
  if(!volumePromise)el('volume-status').textContent='Loading the measured volume…';
  scheduleProjection();
}
el('slice-mode').addEventListener('click',()=>selectPlane(chosen));
el('volume-mode').addEventListener('click',showVolume);
for(const k of ['yaw','tilt'])el(k).addEventListener('input',scheduleProjection);
function angles(yaw,tilt){
  el('yaw').value=String(Math.round((yaw+540)%360-180));
  el('tilt').value=String(Math.round(Math.max(-90,Math.min(90,tilt))));
  scheduleProjection();
}
el('face').addEventListener('click',()=>angles(0,0));el('side').addEventListener('click',()=>angles(0,90));
let drag=null;
volumeCanvas.addEventListener('pointerdown',e=>{
  volumeCanvas.setPointerCapture(e.pointerId);
  drag=[e.clientX,e.clientY,Number(el('yaw').value),Number(el('tilt').value)];
});
volumeCanvas.addEventListener('pointermove',e=>{
  if(drag)angles(drag[2]+(e.clientX-drag[0])*.7,drag[3]-(e.clientY-drag[1])*.5);
});
volumeCanvas.addEventListener('pointerup',()=>{drag=null});
volumeCanvas.addEventListener('pointercancel',()=>{drag=null});
