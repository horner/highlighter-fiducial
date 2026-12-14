(() => {
  "use strict";
  const root = document.getElementById("surface-explorer");
  const source = document.getElementById("surface-data");
  if (!root || !source) return;
  const {fields, brightfield, dz} = JSON.parse(source.textContent);
  if (!fields.length) return;
  root.innerHTML = `
    <div class="sv-controls">
      <label>Surface signal<select data-key="signal" aria-label="Surface signal">
        <option value="light">Low-ink brightfield texture</option><option value="ink">488 nm fluorescent ink</option>
      </select></label>
      <label>Ink mark<select data-key="field" aria-label="Ink mark"></select></label>
      <label>Height display<select data-key="datum" aria-label="Height display">
        <option value="stage">Ti2 stage Z</option><option value="relative">Relative to field median</option>
      </select></label>
      <label>Vertical scale<select data-key="scale" aria-label="Vertical scale">
        <option value="1">True scale (1×)</option><option value="4">4× exaggeration</option>
        <option value="12" selected>12× exaggeration</option><option value="20">20× exaggeration</option>
      </select></label>
    </div>
    <p class="sv-stats" aria-live="polite"></p>
    <div class="sv-panels">
      <section class="sv-panel" aria-label="Three-dimensional optical focus heights">
        <div class="sv-title"><b>Local focus height</b></div>
        <div class="sv-plane"><canvas data-plot="3d" tabindex="0" aria-label="Rotate the 3D field with the arrow keys. Home resets the view."></canvas>
          <div class="sv-empty" hidden><strong>Surface unresolved</strong><span></span></div>
        </div>
        <footer>
          <div class="sv-toolrow" aria-label="Rotate view">
            <button type="button" data-action="left" aria-label="Rotate view left">↶ Left</button>
            <button type="button" data-action="right" aria-label="Rotate view right">Right ↷</button>
            <button type="button" data-action="tilt" aria-label="Switch between oblique and overhead view">Top view</button>
            <button type="button" data-action="reset">Reset view</button>
          </div>Drag the plot to rotate or tilt. X and Y follow the image axes.
        </footer>
      </section>
      <section class="sv-panel" aria-label="Recorded field and local focus measurements">
        <div class="sv-title"><b data-key="image-title"></b>
          <label class="sv-toggle"><input type="checkbox" data-key="mask" checked> Show depths</label>
        </div>
        <div class="sv-map"><canvas data-plot="map" tabindex="0" aria-label="Select a patch to read its depth. Arrow keys select neighboring patches."></canvas></div>
        <footer><output class="sv-pick">Select a patch to read its depth.</output></footer>
      </section>
    </div>
    <div class="sv-legend"><span data-key="legend-title"></span><span data-key="low"></span>
      <span class="sv-gradient" aria-hidden="true"></span><span data-key="high"></span></div>`;

  const el = (selector) => root.querySelector(selector);
  const select = el('[data-key="field"]'), scale = el('[data-key="scale"]'), datum = el('[data-key="datum"]');
  const signal = el('[data-key="signal"]');
  const plot = el('[data-plot="3d"]'), map = el('[data-plot="map"]');
  const mask = el('[data-key="mask"]'), stats = el(".sv-stats"), empty = el(".sv-empty");
  const resetAngles = {yaw:-0.69, pitch:0.57};
  let yaw = resetAngles.yaw, pitch = resetAngles.pitch, pointer = null, field;
  let chosen = null, points = [], loaded = null, redraw = 0;
  const limit = (n,a,b) => Math.max(a,Math.min(b,n));
  const signed = (n, precision=0) => (n > 0 ? "+" : "") + n.toFixed(precision).replace("-","−");
  const number = (x) => x.toLocaleString("en-US",{maximumFractionDigits:1});
  const stops = [[45,75,139],[47,157,139],[248,185,68]];
  let largest = dz, stageMin=Infinity, stageMax=-Infinity;
  fields.forEach((f,i)=>select.add(new Option(f.label,String(i))));
  [...fields,...brightfield].forEach(f => {
    for (const row of f.z) for (const h of row) {
      if (Number.isFinite(h) && Number.isFinite(f.reference)) {
        largest=Math.max(largest,Math.abs(h-f.reference));
        stageMin=Math.min(stageMin,h);stageMax=Math.max(stageMax,h);
      }
    }
  });
  const extent = Math.ceil(largest/dz)*dz;
  const floorZ=dz*Math.floor(stageMin/dz), ceilZ=dz*Math.ceil(stageMax/dz);
  function ramp(fraction) {
    const t=limit(2*fraction,0,2), index=Math.min(1,Math.floor(t));
    const rgb = stops[index].map((v,j) => Math.round(v + (stops[index+1][j]-v)*(t-index)));
    return "rgb("+rgb.join(",")+")";
  }
  function color(offset) {
    return ramp(datum.value==="stage" ? (field.reference+offset-floorZ)/(ceilZ-floorZ) : .5+offset/(2*extent));
  }
  function legend() {
    const abs=datum.value==="stage";
    el('[data-key="legend-title"]').textContent=abs?"Stage Z · common scale across fields":"Z relative to this field’s median";
    el('[data-key="low"]').textContent=(abs?number(floorZ):signed(-extent))+" µm";
    el('[data-key="high"]').textContent=(abs?number(ceilZ):signed(extent))+" µm";
    el(".sv-gradient").style.background="linear-gradient(90deg,"+[0,.5,1].map(ramp).join(",")+")";
  }

  function changeField(i) {
    const isLight=signal.value==="light";
    field=(isLight?brightfield:fields)[i];
    const current=field;
    select.value=String(i); chosen=null; loaded=null; points=[];
    el('[data-key="image-title"]').textContent=isLight?"Fi3 brightfield · analyzed area":"NSPARC 488 nm projection";
    field.z.forEach((row,y) => row.forEach((h,x) => {
      if (Number.isFinite(h)) points.push({x,y,z:h-field.reference});
    }));
    const count = field.width*field.height;
    const pct = (100*points.length/count).toLocaleString("en-US",{maximumFractionDigits:1});
    stats.textContent=(points.length ? "Median stage Z "+number(field.reference)+" µm. " : "")+
      points.length+" of "+count+" patches have a height estimate ("+pct+"%)."+
      (isLight&&i===3&&points.length?" Only two adjacent patches support a local reading here.":"");
    empty.hidden=Boolean(points.length);
    empty.querySelector("span").textContent=field.reason || "No patches met the detection criteria.";
    el(".sv-legend").hidden=!points.length;
    mask.disabled=!points.length;
    map.style.aspectRatio = field.width+"/"+field.height;
    const im=new Image();
    im.onload=() => {if (field===current) {loaded=im; drawMap();}};
    im.src=field.image;
    legend();updateReadout(); schedule();
  }
  function resize(canvas,w,h) {
    const ratio=Math.min(window.devicePixelRatio || 1,2);
    const px=Math.max(1,Math.round(w*ratio)), py=Math.max(1,Math.round(h*ratio));
    if (canvas.width!==px || canvas.height!==py) { canvas.width=px;canvas.height=py; }
    const ctx=canvas.getContext("2d");
    ctx.setTransform(ratio,0,0,ratio,0,0);ctx.clearRect(0,0,w,h);
    return ctx;
  }
  function drawMap() {
    if (!field) return;
    const w=map.parentElement.clientWidth,h=w*field.height/field.width;
    if (w<2) return;
    const ctx=resize(map,w,h);
    if (loaded) ctx.drawImage(loaded,0,0,w,h);
    const dx=w/field.width,dy=h/field.height;
    if (mask.checked) {
      ctx.globalAlpha=0.57;
      for (const p of points) {
        ctx.fillStyle=color(p.z);ctx.fillRect(p.x*dx,p.y*dy,dx,dy);
      }
      ctx.globalAlpha=1;
    }
    if (chosen) {
      ctx.lineWidth=3;ctx.strokeStyle="#162522";
      ctx.strokeRect(chosen.x*dx,chosen.y*dy,dx,dy);
      ctx.lineWidth=1.4;ctx.strokeStyle="#fff";
      ctx.strokeRect(chosen.x*dx,chosen.y*dy,dx,dy);
    }
  }
  function updateReadout() {
    if (!chosen) {el(".sv-pick").textContent="Select a patch to read its depth.";return;}
    const {x,y}=chosen,h=field.z[y][x];
    const pos="Field X "+number((x+.5)*field.stepXY)+", Y "+number((y+.5)*field.stepXY)+" µm";
    el(".sv-pick").textContent=pos+(Number.isFinite(h)
      ? ". Stage Z "+number(h)+" µm ("+signed(h-field.reference,1)+" µm from median)."
      : ". Depth unresolved.");
  }
  function drawPlot() {
    const w=plot.clientWidth,h=plot.clientHeight;
    if (w<2 || h<2 || !field) return;
    const ctx=resize(plot,w,h);
    if (!points.length) return;
    const size=field.stepXY,X=field.width*size,Y=field.height*size,stretch=Number(scale.value);
    let low=0,high=0;
    for (const p of points) {low=Math.min(low,p.z);high=Math.max(high,p.z);}
    const bottom=dz*(Math.floor(low/dz)-1), top=dz*Math.max(1,Math.ceil(high/dz));
    const cs=Math.cos(yaw),sn=Math.sin(yaw),ce=Math.cos(pitch),se=Math.sin(pitch);
    const projected=(x,y,z)=>[cs*x-sn*y, (sn*x+cs*y)*se-z*ce*stretch];
    const box=[];
    for (const x of [0,X]) for (const y of [0,Y]) for (const z of [bottom,top]) box.push(projected(x,y,z));
    const xs=box.map(v=>v[0]),ys=box.map(v=>v[1]),minX=Math.min(...xs),maxX=Math.max(...xs),minY=Math.min(...ys),maxY=Math.max(...ys);
    const fit=Math.min((w-(w<390?85:100))/(maxX-minX),(h-73)/Math.max(1,maxY-minY));
    const p2=(x,y,z)=>{const [a,b]=projected(x,y,z);return [w/2+(a-(minX+maxX)/2)*fit,h/2+(b-(minY+maxY)/2)*fit-1];};
    function path(coords,stroke,fill,lineWidth=1) {
      ctx.beginPath();coords.forEach(([x,y],i)=>i?ctx.lineTo(x,y):ctx.moveTo(x,y));
      if (fill) {ctx.closePath();ctx.fillStyle=fill;ctx.fill();}
      if (stroke) {ctx.strokeStyle=stroke;ctx.lineWidth=lineWidth;ctx.stroke();}
    }
    const base=[[0,0],[X,0],[X,Y],[0,Y]];
    path(base.map(([x,y])=>p2(x,y,bottom)),"#c4d1cd","#f4f7f5");
    for (let i=1;i<4;i++) {
      path([p2(i*X/4,0,bottom),p2(i*X/4,Y,bottom)],"#dce5e1");
      path([p2(0,i*Y/4,bottom),p2(X,i*Y/4,bottom)],"#dce5e1");
    }
    const depth=(p)=>(sn*p.x+cs*p.y)*size*ce+p.z*stretch*se;
    function tile(p) {
      const a=p.x*size,b=p.y*size,z=p.z;
      return [p2(a,b,z),p2(a+size,b,z),p2(a+size,b+size,z),p2(a,b+size,z)];
    }
    const sorted=points.slice().sort((a,b)=>depth(a)-depth(b));
    for (const p of sorted) path(tile(p),null,color(p.z));
    if (chosen && Number.isFinite(field.z[chosen.y][chosen.x])) {
      const polygon=tile({...chosen,z:field.z[chosen.y][chosen.x]-field.reference});
      path([...polygon,polygon[0]],"#142c34",null,3.5);
      path([...polygon,polygon[0]],"#fff",null,1.5);
    }
    ctx.font=(w<390?"10":"11")+"px system-ui, sans-serif";
    ctx.textBaseline="middle";
    function label(t,at,align="center") {
      ctx.textAlign=align;ctx.fillStyle="#29484b";ctx.fillText(t,at[0],at[1]);
    }
    // Label the two outward-facing edges; axes refer to the detector image, with Y increasing downwards.
    const yAxisX=sn>=0?X:0,xAxisY=cs>=0?Y:0;
    function groundAxis(name,P,Q,length) {
      const dx=Q[0]-P[0],dy=Q[1]-P[1],norm=Math.hypot(dx,dy);
      if (!norm) return;
      let nx=-dy/norm,ny=dx/norm;
      const middle=[(P[0]+Q[0])/2,(P[1]+Q[1])/2],center=p2(X/2,Y/2,bottom);
      if (nx*(middle[0]-center[0])+ny*(middle[1]-center[1])<0) {nx=-nx;ny=-ny;}
      path([P,Q],"#718b87");
      for (const t of [.25,.5,.75]) {
        const pos=[P[0]+dx*t,P[1]+dy*t];
        path([pos,[pos[0]+4*nx,pos[1]+4*ny]],"#718b87");
      }
      label(name+" 0–"+number(Math.round(length))+" µm",[middle[0]+19*nx,middle[1]+19*ny]);
    }
    groundAxis("X",p2(0,xAxisY,bottom),p2(X,xAxisY,bottom),X);
    groundAxis("Y",p2(yAxisX,0,bottom),p2(yAxisX,Y,bottom),Y);
    if (pitch<1.40) {
      const left=base.reduce((a,b)=>p2(...a,bottom)[0]<p2(...b,bottom)[0]?a:b);
      const b=p2(...left,bottom),t=p2(...left,top);
      path([b,t],"#718b87");
      if (b[1]-t[1]>24) {
        for (const value of [bottom,top]) {
          const at=p2(...left,value);path([[at[0]-4,at[1]],at],"#718b87");
          label(datum.value==="stage"?number(Math.round(field.reference+value)):signed(value),[at[0]-7,at[1]],"right");
        }
      }
    }
    // The vertical height annotation stays visible even when true scale compresses the Z axis.
    label((datum.value==="stage"?"Ti2 stage Z":"Relative Z")+" (µm) · "+stretch+"× vertical",[11,12],"left");
  }
  function schedule() {
    if (redraw) return;
    redraw=requestAnimationFrame(()=>{redraw=0;drawPlot();drawMap();});
  }
  function orient(a,b) {
    yaw=a; pitch=limit(b,.19,Math.PI/2);
    el('[data-action="tilt"]').textContent=pitch>1.45 ? "Oblique view" : "Top view";
    schedule();
  }
  select.addEventListener("change",()=>changeField(Number(select.value)));
  signal.addEventListener("change",()=>changeField(Number(select.value)));
  datum.addEventListener("change",()=>{legend();schedule();});
  scale.addEventListener("change",schedule);
  mask.addEventListener("change",drawMap);
  root.querySelectorAll("button[data-action]").forEach(btn=>btn.addEventListener("click",()=>{
    const a=btn.dataset.action;
    if (a==="reset") orient(resetAngles.yaw,resetAngles.pitch);
    else if (a==="tilt") orient(pitch>1.45?resetAngles.yaw:0,pitch>1.45?resetAngles.pitch:Math.PI/2);
    else orient(yaw+(a==="left"?-.24:.24),pitch);
  }));
  plot.addEventListener("pointerdown",e=>{
    if(e.button!==0) return;
    plot.setPointerCapture(e.pointerId);pointer={x:e.clientX,y:e.clientY};
  });
  plot.addEventListener("pointermove",e=>{
    if (!pointer) return;
    orient(yaw+(e.clientX-pointer.x)*.009,pitch+(e.clientY-pointer.y)*.006);
    pointer={x:e.clientX,y:e.clientY};
  });
  plot.addEventListener("lostpointercapture",()=>{pointer=null;});
  plot.addEventListener("keydown",e=>{
    const steps={ArrowLeft:[-.15,0],ArrowRight:[.15,0],ArrowUp:[0,.12],ArrowDown:[0,-.12]};
    if(e.key==="Home"){e.preventDefault();orient(resetAngles.yaw,resetAngles.pitch);}
    else if (steps[e.key]) {e.preventDefault();orient(yaw+steps[e.key][0],pitch+steps[e.key][1]);}
  });
  function pick(x,y) {
    chosen={x:limit(Math.floor(x),0,field.width-1),y:limit(Math.floor(y),0,field.height-1)};
    updateReadout();schedule();
  }
  map.addEventListener("click",e=>{
    const b=map.getBoundingClientRect();pick((e.clientX-b.left)*field.width/b.width,(e.clientY-b.top)*field.height/b.height);
  });
  map.addEventListener("keydown",e=>{
    const d={ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]};
    if (!d[e.key]) return;
    e.preventDefault();
    if (!chosen) pick(field.width/2,field.height/2);
    else pick(chosen.x+d[e.key][0],chosen.y+d[e.key][1]);
  });
  changeField(Math.min(2,fields.length-1));
  if (window.ResizeObserver) new ResizeObserver(schedule).observe(root);
  else window.addEventListener("resize",schedule);
})();
