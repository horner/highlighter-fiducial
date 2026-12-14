(() => {
  "use strict";
  const el = id => document.getElementById(id);
  const series = JSON.parse(el("raw-metadata").textContent).series;
  const stage = el("volume"), slice = el("slice"), selector = el("detector");
  const levels = el("z-index"), black = el("black"), white = el("white"), gamma = el("gamma");
  const scale = el("z-scale"), mode = el("projection"), clip = el("clip");
  const cache = new Map();
  const ctx = slice.getContext("2d", {alpha:false});
  let engine, stack = null, info = null, pending = 0;
  let selected = null, angles = {yaw:-22, pitch:48}, zoom = 1, drag = null, mapped;
  const fmt = v => v.toLocaleString("en-US", {minimumFractionDigits:2, maximumFractionDigits:2});
  const clamp = (v,a,b) => Math.max(a, Math.min(b, v));

  async function decode(key) {
    if (cache.has(key)) return cache.get(key);
    const promise = (async () => {
      const source = el("data-"+key).textContent.trim();
      const bytes = Uint8Array.from(atob(source), c=>c.charCodeAt(0));
      const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
      const buffer = await new Response(stream).arrayBuffer();
      const m = series[key];
      if (buffer.byteLength !== 2*m.width*m.height*m.depth) throw new Error("Incomplete stack");
      if (new Uint8Array(new Uint16Array([1]).buffer)[0] === 1) return new Uint16Array(buffer);
      const pixels = new Uint16Array(buffer.byteLength/2), view = new DataView(buffer);
      for(let i=0;i<pixels.length;i++) pixels[i]=view.getUint16(i*2,true);
      return pixels;
    })();
    cache.set(key,promise);
    try { return await promise; } catch(e) {cache.delete(key);throw e;}
  }

  function options() {
    return {black:+black.value,white:+white.value,gamma:+gamma.value,mode:mode.value,
      zScale:+scale.value,zoom,yaw:angles.yaw,pitch:angles.pitch,lastPlane:clip.checked?+levels.value:null};
  }
  function renderVolume() {
    if (!engine || !stack) return;
    engine.setOptions(options());
    el("angle-readout").textContent=`Turn ${Math.round(angles.yaw)}° · Tilt ${Math.round(angles.pitch)}° · ${Math.round(zoom*100)}%`;
    el("extent-note").textContent=clip.checked
      ? `Planes 1–${Number(levels.value)+1} of ${info.depth} contribute to this view.`
      : `All ${info.depth} planes contribute to this view.`;
  }
  function displayLut() {
    const low=+black.value, high=+white.value, g=+gamma.value;
    mapped=new Uint8Array(info.bitMax+1);
    for(let i=0;i<mapped.length;i++)
      mapped[i]=Math.round(255*Math.pow(clamp((i-low)/(high-low),0,1),1/g));
  }
  function renderSlice() {
    if (!stack) return;
    const k=+levels.value, {width,height}=info;
    const pixels=ctx.createImageData(width,height), rgba=pixels.data;
    const start=k*width*height;
    for (let j=0;j<width*height;j++) {
      const val=mapped[stack[start+j]], out=4*j;
      rgba[out]=val;rgba[out+1]=val;rgba[out+2]=val;rgba[out+3]=255;
    }
    ctx.putImageData(pixels,0,0);
    el("plane-label").textContent=`Plane ${k+1} of ${info.depth} · Z ${fmt(info.zs[k])} µm`;
    levels.setAttribute("aria-valuetext",el("plane-label").textContent);
    el("z-start").textContent=fmt(info.zs[0])+" µm";
    el("z-end").textContent=fmt(info.zs[info.depth-1])+" µm";
    el("prev-plane").disabled=k===0;el("next-plane").disabled=k===info.depth-1;
    readPixel();
  }
  function readPixel() {
    const mark=el("sample-marker"), result=el("voxel-readout");
    if (!selected || !stack) {
      mark.hidden=true;result.textContent="Select a pixel to read its recorded intensity.";return;
    }
    const {x,y}=selected;
    mark.hidden=false;
    mark.style.left=100*(x+.5)/info.width+"%";
    mark.style.top=100*(y+.5)/info.height+"%";
    const value=stack[(+levels.value*info.height+y)*info.width+x];
    result.textContent=`Pixel (${x}, ${y}) · ${value.toLocaleString("en-US")} detector counts`;
  }
  function setDefaultContrast() {
    if (!info) return;
    black.value=info.display.black;white.value=info.display.white;gamma.value=info.display.gamma;
    applyContrast();
  }
  function applyContrast() {
    if(!stack) return;
    const b=clamp(Math.round(Number(black.value)||0),0,info.bitMax-1);
    const w=clamp(Math.round(Number(white.value)||1),b+1,info.bitMax);
    black.value=b;white.value=w;
    el("gamma-value").textContent=Number(gamma.value).toFixed(2);
    displayLut();renderSlice();renderVolume();
  }
  async function switchDetector() {
    const key=selector.value, ticket=++pending;
    const oldZ=stack?info.zs[Number(levels.value)]:null;
    el("status").textContent="Loading the recorded "+(key==="nsparc"?"NSPARC":"AX")+" planes…";
    try {
      const values=await decode(key);
      if(ticket!==pending) return;
      info=series[key];stack=values;
      slice.width=info.width;slice.height=info.height;
      const name=key==="nsparc"?"NSPARC":"AX";
      levels.max=info.depth-1;
      let k=info.focusIndex;
      if(oldZ!==null) k=info.zs.reduce((best,z,i)=>Math.abs(z-oldZ)<Math.abs(info.zs[best]-oldZ)?i:best,0);
      levels.value=k;black.max=info.bitMax-1;white.max=info.bitMax;
      engine.setVolume({voxels:values,width:info.width,height:info.height,depth:info.depth,
        zs:info.zs,xyUm:info.xyUm,bitMax:info.bitMax});
      el("slice-kind").textContent=name+" · 488 nm";
      const link=el("download-stack");
      link.href="Graffiti-yellow-488nm-"+name+".ome.tif";link.textContent="Download this "+name+" Z-stack (OME-TIFF)";
      link.setAttribute("download","");
      el("viewer").hidden=false;el("load-fallback").hidden=true;
      el("status").textContent="";
      setDefaultContrast();
    } catch (error) {
      if(ticket!==pending) return;
      el("status").textContent="The interactive view could not load. The image preview and original stacks are available below.";
      el("viewer").hidden=true;el("load-fallback").hidden=false;
    }
  }
  function setPlane(n) {
    if(!stack) return;
    levels.value=clamp(Math.round(n),0,info.depth-1);
    renderSlice();if(clip.checked)renderVolume();
  }
  function orient(yaw,pitch) {
    angles={yaw:((yaw+180)%360+360)%360-180,pitch:clamp(pitch,0,180)};
    renderVolume();
  }
  selector.addEventListener("change",switchDetector);
  levels.addEventListener("input",()=>setPlane(+levels.value));
  el("prev-plane").onclick=()=>setPlane(+levels.value-1);
  el("next-plane").onclick=()=>setPlane(+levels.value+1);
  el("best-plane").onclick=()=>{if(info)setPlane(info.focusIndex);};
  clip.onchange=renderVolume;scale.onchange=renderVolume;mode.onchange=renderVolume;
  el("rotate-left").onclick=()=>orient(angles.yaw-15,angles.pitch);
  el("rotate-right").onclick=()=>orient(angles.yaw+15,angles.pitch);
  el("front-view").onclick=()=>orient(0,0);
  el("side-view").onclick=()=>orient(0,90);
  el("reset-view").onclick=()=>{zoom=1;orient(-22,48);};
  el("zoom-in").onclick=()=>{zoom=clamp(zoom*1.25,.6,3);renderVolume();};
  el("zoom-out").onclick=()=>{zoom=clamp(zoom/1.25,.6,3);renderVolume();};
  el("contrast-auto").onclick=setDefaultContrast;
  el("contrast-full").onclick=()=>{if(info){black.value=0;white.value=info.bitMax;gamma.value=1;applyContrast();}};
  for(const e of [black,white])e.addEventListener("change",applyContrast);
  gamma.addEventListener("input",applyContrast);
  stage.addEventListener("pointerdown",e=>{
    if(!e.isPrimary || e.button!==0) return;
    drag={x:e.clientX,y:e.clientY,yaw:angles.yaw,pitch:angles.pitch,id:e.pointerId};
    stage.setPointerCapture(e.pointerId);stage.focus({preventScroll:true});
  });
  stage.addEventListener("pointermove",e=>{
    if(!drag || drag.id!==e.pointerId)return;
    orient(drag.yaw+(e.clientX-drag.x)*.42,drag.pitch+(e.clientY-drag.y)*.4);
  });
  stage.addEventListener("lostpointercapture",()=>{drag=null;});
  stage.addEventListener("keydown",e=>{
    const delta={ArrowLeft:[-10,0],ArrowRight:[10,0],ArrowUp:[0,-10],ArrowDown:[0,10]}[e.key];
    if(delta){e.preventDefault();orient(angles.yaw+delta[0],angles.pitch+delta[1]);}
    if(e.key==="Home"){e.preventDefault();el("reset-view").click();}
  });
  slice.addEventListener("click",e=>{
    if(!info)return;
    const rect=slice.getBoundingClientRect();
    selected={x:clamp(Math.floor((e.clientX-rect.left)/rect.width*info.width),0,info.width-1),
              y:clamp(Math.floor((e.clientY-rect.top)/rect.height*info.height),0,info.height-1)};
    readPixel();
  });
  slice.addEventListener("keydown",e=>{
    if(!info)return;
    const d={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];
    if(!d)return;
    e.preventDefault();
    const start=selected||{x:Math.floor(info.width/2),y:Math.floor(info.height/2)};
    selected={x:clamp(start.x+d[0],0,info.width-1),y:clamp(start.y+d[1],0,info.height-1)};readPixel();
  });
  try {
    engine=window.InkVolume.create(stage,()=>{});
    switchDetector();
  } catch(e) {
    el("status").textContent="This browser could not initialize the rotatable view. The source data and static preview are available below.";
    el("load-fallback").hidden=false;
  }
})();
