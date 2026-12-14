(() => {
  "use strict";
  const el = id => document.getElementById(id);
  const {series, order, colors} = JSON.parse(el("raw-metadata").textContent);
  const stage = el("volume"), slice = el("slice"), selector = el("detector");
  const levels = el("z-index"), black = el("black"), white = el("white"), gamma = el("gamma");
  const editBand = el("contrast-band"), scale = el("z-scale"), mode = el("projection"), clip = el("clip");
  const cache = new Map(), settings = {};
  for (const [key,s] of Object.entries(series)) {
    settings[key] = {};
    for (const band of order) settings[key][band] = {...s.channels[band].display};
  }
  const ctx = slice.getContext("2d", {alpha:false});
  const fmt = v => v.toLocaleString("en-US", {minimumFractionDigits:2, maximumFractionDigits:2});
  const clamp = (v,a,b) => Math.max(a, Math.min(b,v));
  const isOn = band => el("band-"+band).checked;
  let engine, info, loadedKey, volumes, image, luts={}, pending=0;
  let selected=null, yaw=-22, pitch=48, zoom=1, drag=null;

  async function loadChannel(key,band) {
    const encoded = atob(el("data-"+key+"-"+band).textContent.trim());
    const bytes = new Uint8Array(encoded.length);
    for (let i=0;i<encoded.length;i++) bytes[i]=encoded.charCodeAt(i);
    const stream = new Blob([bytes]).stream().pipeThrough(new DecompressionStream("gzip"));
    const buffer = await new Response(stream).arrayBuffer();
    if (buffer.byteLength!==series[key].channels[band].rawByteCount) throw new Error("Incomplete fluorescence stack");
    if (new Uint8Array(new Uint16Array([1]).buffer)[0]===1) return new Uint16Array(buffer);
    const native=new Uint16Array(buffer.byteLength/2), view=new DataView(buffer);
    for (let i=0;i<native.length;i++) native[i]=view.getUint16(i*2,true);
    return native;
  }
  function loadSeries(key) {
    if (!cache.has(key)) {
      cache.set(key,Promise.all(order.map(async band=>[band,await loadChannel(key,band)]))
        .then(pairs=>Object.fromEntries(pairs)).catch(error=>{cache.delete(key);throw error;}));
    }
    return cache.get(key);
  }
  function channelOptions() {
    return order.map(band=>({id:String(band),enabled:isOn(band),color:colors[band],...settings[loadedKey][band]}));
  }
  function renderVolume(channelsChanged=false) {
    if (!info) return;
    const options = {yaw,pitch,zoom,zScale:Number(scale.value),mode:mode.value,
      lastPlane:clip.checked?Number(levels.value):null};
    if (channelsChanged) options.channels=channelOptions();
    engine.setOptions(options);
    el("angle-readout").textContent=`Turn ${Math.round(yaw)}° · Tilt ${Math.round(pitch)}° · ${Math.round(zoom*100)}%`;
    el("extent-note").textContent=clip.checked?`Planes 1–${Number(levels.value)+1} of ${info.depth} contribute to this view.`:
      `All ${info.depth} planes contribute to this view.`;
  }
  function readPixel() {
    const mark=el("sample-marker"), result=el("voxel-readout");
    if (!selected || !info) {
      mark.hidden=true;result.textContent="Select a pixel to read its raw counts in all four channels.";return;
    }
    const {x,y}=selected, idx=(Number(levels.value)*info.height+y)*info.width+x;
    mark.hidden=false;
    mark.style.left=100*(x+.5)/info.width+"%";mark.style.top=100*(y+.5)/info.height+"%";
    const counts=order.map(band=>band+" nm "+volumes[band][idx].toLocaleString("en-US")).join(" · ");
    result.textContent=`Pixel (${x}, ${y}) · raw counts · ${counts}`;
  }
  function rebuildLut(band) {
    const s=settings[loadedKey][band];
    const lut=window.MultiInkVolume.makeLut(info.bitMax,s.black,s.white,s.gamma);
    luts[band]=colors[band].map(tint=>lut.map(value=>tint*value));
  }
  function renderSlice() {
    if (!info) return;
    const k=Number(levels.value), size=info.width*info.height, start=k*size;
    const bands=order.filter(isOn);
    const active=bands.map(band=>({voxels:volumes[band],rgb:luts[band]}));
    const rgba=image.data;
    for (let j=0;j<size;j++) {
      let r=0,g=0,b=0;
      for (let c=0;c<active.length;c++) {
        const {voxels,rgb}=active[c], v=voxels[start+j];
        r+=rgb[0][v];g+=rgb[1][v];b+=rgb[2][v];
      }
      const out=j*4;rgba[out]=r;rgba[out+1]=g;rgba[out+2]=b;rgba[out+3]=255;
    }
    ctx.putImageData(image,0,0);
    el("slice-kind").textContent=loadedKey.toUpperCase()+" · "+(bands.length?bands.join(" + ")+" nm":"channels off");
    el("empty-hint").hidden=bands.length>0;
    el("plane-label").textContent=`Plane ${k+1} of ${info.depth} · Z ${fmt(info.zs[k])} µm`;
    levels.setAttribute("aria-valuetext",el("plane-label").textContent);
    el("z-start").textContent=fmt(info.zs[0])+" µm";el("z-end").textContent=fmt(info.zs[info.depth-1])+" µm";
    el("prev-plane").disabled=k===0;el("next-plane").disabled=k===info.depth-1;
    readPixel();
  }
  function syncInputs() {
    if (!info) return;
    const band=editBand.value, s=settings[loadedKey][band], c=info.channels[band];
    black.value=s.black;white.value=s.white;gamma.value=s.gamma;
    el("gamma-value").textContent=s.gamma.toFixed(2);
    el("raw-range").textContent=`${info.detector} · ${band} nm excitation · ${c.channel} · ${c.emissionBandNm.join("–")} nm detection · recorded range ${c.rawMin}–${c.rawMax} counts.`;
  }
  function applyContrast(values) {
    if (!info) return;
    const band=editBand.value, b=clamp(Math.round(+values.black)||0,0,info.bitMax-1);
    settings[loadedKey][band]={black:b,white:clamp(Math.round(+values.white)||1,b+1,info.bitMax),
      gamma:clamp(+values.gamma||1,.5,3)};
    rebuildLut(band);syncInputs();renderSlice();renderVolume(true);
  }
  async function switchDetector() {
    const key=selector.value, ticket=++pending, oldZ=info?info.zs[Number(levels.value)]:null;
    el("status").textContent="Loading the four "+key.toUpperCase()+" stacks…";
    el("viewer").setAttribute("aria-busy","true");
    try {
      const arrays=await loadSeries(key);
      if (ticket!==pending) return;
      info=series[key];loadedKey=key;volumes=arrays;luts={};
      for (const band of order) rebuildLut(band);
      slice.width=info.width;slice.height=info.height;image=ctx.createImageData(info.width,info.height);
      levels.max=info.depth-1;
      levels.value=oldZ===null?info.focusIndex:info.zs.reduce((best,z,i)=>Math.abs(z-oldZ)<Math.abs(info.zs[best]-oldZ)?i:best,0);
      black.max=info.bitMax-1;white.max=info.bitMax;
      const channels=channelOptions().map(c=>({...c,voxels:volumes[c.id]}));
      engine.setVolume({channels,width:info.width,height:info.height,depth:info.depth,zs:info.zs,xyUm:info.xyUm,bitMax:info.bitMax});
      const link=el("download-stack");
      link.href=info.omeTiff;link.textContent="Download the four-channel "+key.toUpperCase()+" stack (OME-TIFF)";
      el("viewer").hidden=false;el("load-fallback").hidden=true;el("status").textContent="";
      el("viewer").setAttribute("aria-busy","false");syncInputs();renderSlice();renderVolume();
    } catch(e) {
      if (ticket!==pending) return;
      el("viewer").setAttribute("aria-busy","false");el("load-fallback").hidden=false;
      if (loadedKey) selector.value=loadedKey;
      el("status").textContent="The requested stack could not load. Open the four-channel OME-TIFF or the image preview below.";
      console.error("Fluorescence volume load failed",e);
    }
  }
  function setPlane(n) {
    if (!info) return;
    levels.value=clamp(Math.round(n),0,info.depth-1);renderSlice();if(clip.checked)renderVolume();
  }
  function orient(newYaw,newPitch) {
    yaw=((newYaw+180)%360+360)%360-180;pitch=clamp(newPitch,0,180);renderVolume();
  }
  function updateBands() {if (info){renderSlice();renderVolume(true);}}
  for (const band of order) el("band-"+band).addEventListener("change",updateBands);
  el("channel-controls").addEventListener("click",e=>{
    const solo=e.target.closest("button[data-solo]");
    if (!solo && e.target.id!=="all-channels") return;
    for (const band of order) el("band-"+band).checked=!solo || String(band)===solo.dataset.solo;
    if (solo) {editBand.value=solo.dataset.solo;syncInputs();}
    updateBands();
  });
  selector.addEventListener("change",switchDetector);
  levels.addEventListener("input",()=>setPlane(+levels.value));
  el("prev-plane").onclick=()=>setPlane(+levels.value-1);
  el("next-plane").onclick=()=>setPlane(+levels.value+1);
  el("best-plane").onclick=()=>{if(info)setPlane(info.focusIndex);};
  for (const control of [clip,scale,mode]) control.onchange=()=>renderVolume();
  el("rotate-left").onclick=()=>orient(yaw-15,pitch);el("rotate-right").onclick=()=>orient(yaw+15,pitch);
  el("front-view").onclick=()=>orient(0,0);el("side-view").onclick=()=>orient(0,90);
  el("reset-view").onclick=()=>{zoom=1;orient(-22,48);};
  el("zoom-in").onclick=()=>{zoom=clamp(zoom*1.25,.6,3);renderVolume();};
  el("zoom-out").onclick=()=>{zoom=clamp(zoom/1.25,.6,3);renderVolume();};
  editBand.addEventListener("change",syncInputs);
  el("contrast-auto").onclick=()=>{if(info)applyContrast(info.channels[editBand.value].display);};
  el("contrast-full").onclick=()=>{if(info)applyContrast({black:0,white:info.bitMax,gamma:1});};
  const edited=()=>applyContrast({black:black.value,white:white.value,gamma:gamma.value});
  black.onchange=edited;white.onchange=edited;gamma.oninput=edited;
  stage.addEventListener("pointerdown",e=>{
    if(!e.isPrimary || e.button!==0)return;
    drag={x:e.clientX,y:e.clientY,yaw,pitch,id:e.pointerId};
    stage.setPointerCapture(e.pointerId);stage.focus({preventScroll:true});
  });
  stage.addEventListener("pointermove",e=>{
    if(drag?.id===e.pointerId) orient(drag.yaw+(e.clientX-drag.x)*.42,drag.pitch+(e.clientY-drag.y)*.4);
  });
  stage.addEventListener("lostpointercapture",()=>{drag=null;});
  stage.addEventListener("keydown",e=>{
    const d={ArrowLeft:[-10,0],ArrowRight:[10,0],ArrowUp:[0,-10],ArrowDown:[0,10]}[e.key];
    if(d){e.preventDefault();orient(yaw+d[0],pitch+d[1]);}
    if(e.key==="Home"){e.preventDefault();el("reset-view").click();}
  });
  slice.addEventListener("click",e=>{
    if(!info)return;
    const r=slice.getBoundingClientRect();
    selected={x:clamp(Math.floor((e.clientX-r.left)/r.width*info.width),0,info.width-1),
              y:clamp(Math.floor((e.clientY-r.top)/r.height*info.height),0,info.height-1)};readPixel();
  });
  slice.addEventListener("keydown",e=>{
    const d={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[e.key];
    if(!info||!d)return;
    e.preventDefault();
    const p=selected||{x:Math.floor(info.width/2),y:Math.floor(info.height/2)};
    selected={x:clamp(p.x+d[0],0,info.width-1),y:clamp(p.y+d[1],0,info.height-1)};readPixel();
  });
  try {
    engine=window.MultiInkVolume.create(stage,()=>{});
    switchDetector();
  } catch(e) {
    el("status").textContent="The volume viewer could not initialize. The preview and original four-channel stacks are available below.";
    el("load-fallback").hidden=false;
  }
})();
