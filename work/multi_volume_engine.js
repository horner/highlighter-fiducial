/* Orthographic multichannel fluorescence rendering from native detector counts. */
(() => {
  "use strict";

  const finite = (value, fallback) => Number.isFinite(value) ? value : fallback;
  const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
  const EPS = 1e-9;
  const PADDING = 0.94;
  const MAX_RASTER = 600;

  // Optical depth -> opacity. A length-dependent transfer function gives the
  // same accumulated opacity when an integration interval is subdivided.
  const opacity = Float32Array.from({length:8193}, (_,i) => -Math.expm1(-i/1024));

  function makeLut(bitMax,black,white,gamma) {
    const exponent=1/Math.max(.05,gamma),range=Math.max(.001,white-black);
    return Float32Array.from({length:bitMax+1},(_,i)=>
      Math.pow(clamp((i-black)/range,0,1),exponent));
  }

  function create(canvas, statusCallback) {
    const context = canvas.getContext("2d", {alpha:false});
    if (!context) throw new Error("A 2D canvas context is required to display this volume.");
    const status = typeof statusCallback === "function" ? statusCallback : () => {};
    const options = {yaw:0, pitch:0,
                     zScale:1, zoom:1, mode:"mip", lastPlane:null, box:true};
    let volume = null, image = null, requested = 0,settleTimer=0;
    let stats = null;
    let cachedView=null;

    function updateChannel(channel,settings,bitMax) {
      const black=clamp(finite(settings.black,channel.black ?? 0),0,bitMax-1);
      const white=clamp(finite(settings.white,channel.white ?? bitMax),black+1,bitMax);
      const gamma=Math.max(.05,finite(settings.gamma,channel.gamma ?? 1));
      if (black!==channel.black || white!==channel.white || gamma!==channel.gamma) {
        channel.black=black;channel.white=white;channel.gamma=gamma;
        channel.lut=makeLut(bitMax,black,white,gamma);
      }
      if (settings.color) {
        if (settings.color.length!==3 || !Array.from(settings.color).every(Number.isFinite)) {
          throw new Error("A channel color requires three RGB components.");
        }
        channel.color=Array.from(settings.color,c=>clamp(c,0,255));
      }
      if (typeof settings.enabled==="boolean") channel.enabled=settings.enabled;
    }

    function schedule(preview=false) {
      if (requested) cancelAnimationFrame(requested);
      if (settleTimer) clearTimeout(settleTimer);
      requested = requestAnimationFrame(()=>draw(preview));
      if (preview) settleTimer=setTimeout(()=>{
        settleTimer=0;
        if (requested) cancelAnimationFrame(requested);
        requested=requestAnimationFrame(()=>draw(false));
      },180);
    }

    function setVolume(v) {
      if (!v || !Array.isArray(v.channels) || !v.channels.length ||
          !Number.isInteger(v.width) || !Number.isInteger(v.height) || !Number.isInteger(v.depth) ||
          v.width < 2 || v.height < 2 || v.depth < 2 ||
          !v.zs || v.zs.length !== v.depth ||
          !(v.xyUm > 0) || !Array.from(v.zs).every((z,i) =>
            Number.isFinite(z) && (!i || z>v.zs[i-1]))) {
        throw new Error("Malformed native fluorescence stack or Z coordinates.");
      }
      const z0=v.zs[0];
      const bitMax=clamp(Math.round(finite(v.bitMax,65535)),1,65535);
      const channels=v.channels.map((ch,i)=>{
        if (Object.prototype.toString.call(ch.voxels)!=="[object Uint16Array]" ||
            ch.voxels.length!==v.width*v.height*v.depth) throw new Error("Incomplete channel volume.");
        const channel={id:String(ch.id ?? i),voxels:ch.voxels,enabled:true,color:[255,255,255]};
        updateChannel(channel,ch,bitMax);
        return channel;
      });
      if (new Set(channels.map(ch=>ch.id)).size!==channels.length) throw new Error("Channel IDs must be unique.");
      volume={...v,channels,bitMax,heights:Float64Array.from(v.zs,z=>z-z0)};
      cachedView=null;
      status("Full native voxel grid · multichannel volume rendering");
      schedule();
    }

    function setOptions(update) {
      const orientationChanged=["yaw","pitch","zoom","zScale"].some(k=>Number.isFinite(update[k])&&options[k]!==update[k]);
      for (const key of ["yaw","pitch","zScale","zoom"]) {
        if (Number.isFinite(update[key])) options[key]=update[key];
      }
      if (update.mode === "mip" || update.mode === "alpha") options.mode=update.mode;
      if (typeof update.box === "boolean") options.box=update.box;
      if (update.lastPlane === null || Number.isInteger(update.lastPlane)) options.lastPlane=update.lastPlane;
      options.zScale=clamp(options.zScale,.05,100);options.zoom=clamp(options.zoom,.1,12);
      if (volume && Array.isArray(update.channels)) {
        for (const settings of update.channels) {
          const channel=volume.channels.find(ch=>ch.id===String(settings.id));
          if (channel) updateChannel(channel,settings,volume.bitMax);
        }
      }
      schedule(orientationChanged);
    }

    function draw(preview=false) {
      if (requested) { cancelAnimationFrame(requested); requested=0; }
      if (!preview && settleTimer) { clearTimeout(settleTimer);settleTimer=0; }
      if (!volume) return null;
      const box=canvas.getBoundingClientRect();
      if (box.width<1 || box.height<1) return null;
      const maxRaster=preview ? 220 : MAX_RASTER;
      const scale=Math.min(window.devicePixelRatio || 1,maxRaster/Math.max(box.width,box.height));
      const cw=Math.max(1,Math.round(box.width*scale)), ch=Math.max(1,Math.round(box.height*scale));
      if (!image || image.width!==cw || image.height!==ch) {
        canvas.width=cw;canvas.height=ch;
        image=context.createImageData(cw,ch);
      }
      const {width:w,height:h,depth:d,heights:levels,xyUm:px,bitMax}=volume;
      const words=new Uint32Array(image.data.buffer);
      // Native browsers on supported desktop and mobile machines are little endian.
      words.fill(0xff000000);
      const stride=w*h, fullDepth=levels[d-1], meanGap=fullDepth/(d-1);
      const last=options.lastPlane==null ? d-1 : clamp(options.lastPlane,0,d-1);
      const zTop=levels[last], zv=options.zScale, composite=options.mode==="alpha";
      const active=volume.channels.filter(ch=>ch.enabled);
      // A channel toggle or LUT adjustment can reuse this view's raw MIPs.
      // Only raw projections at the current angle and raster are retained.
      const viewKey=[cw,ch,options.yaw,options.pitch,zv,options.zoom,last].join(",");
      if (!cachedView || viewKey!==cachedView.key) cachedView={key:viewKey,mip:new Map()};
      const needed=composite ? active : active.filter(channel=>!cachedView.mip.has(channel.id));
      const planes=needed.map(channel=>{
        if (composite) return null;
        const result=new Uint16Array(cw*ch);
        cachedView.mip.set(channel.id,result);
        return result;
      });
      const sources=needed.map(ch=>ch.voxels),nChannels=needed.length;
      const maximum=new Float64Array(nChannels),contrast=needed.map(ch=>ch.lut);
      const red=needed.map(ch=>ch.color[0]),green=needed.map(ch=>ch.color[1]),blue=needed.map(ch=>ch.color[2]);
      const angle=options.yaw*Math.PI/180, tilt=options.pitch*Math.PI/180;
      const ca=Math.cos(angle),sa=Math.sin(angle),ct=Math.cos(tilt),st=Math.sin(tilt);
      // Right and down in the screen plane, followed by the unit vector
      // pointing toward the observer in displayed physical space.
      const rx=ca, ry=sa, sx=-sa*ct, sy=ca*ct, sz=-st;
      const nx=-sa*st, ny=ca*st, nz=ct;
      const dx=nx/px,dy=ny/px,dz=nz/zv;
      const verticalRay=Math.abs(dz)>EPS;
      const invX=Math.abs(dx)>EPS ? 1/dx : 0, invY=Math.abs(dy)>EPS ? 1/dy : 0;
      const invZ=verticalRay?1/dz:0;
      const physicalPerT=Math.hypot(nx,ny,dz);
      const screenW=(Math.abs(rx)*w + Math.abs(ry)*h)*px;
      const screenH=(Math.abs(sx)*w + Math.abs(sy)*h)*px+Math.abs(sz)*fullDepth*zv;
      const fit=PADDING*options.zoom*Math.min(cw/Math.max(1,screenW),ch/Math.max(1,screenH));
      const sampleRate=Math.max(Math.abs(dx),Math.abs(dy));
      const maxX=w-1,maxY=h-1;

      function slabAt(z) {
        let k=clamp(Math.floor(z/meanGap),0,d-2);
        while (k>0 && z<levels[k]) k--;
        while (k<d-2 && z>=levels[k+1]) k++;
        return k;
      }

      // The ray/voxel intersection and interpolation coordinates apply to
      // every recorded channel. Interpolate the original counts before LUT.
      function sample(raw,i0,fx,fy,zf) {
        const t0=raw[i0] + fx*(raw[i0+1]-raw[i0]);
        const b0=raw[i0+w] + fx*(raw[i0+w+1]-raw[i0+w]);
        const low=t0+fy*(b0-t0);
        if (zf===0) return low;
        const i1=i0+stride;
        const t1=raw[i1] + fx*(raw[i1+1]-raw[i1]);
        const b1=raw[i1+w]+fx*(raw[i1+w+1]-raw[i1+w]);
        return low+zf*(t1+fy*(b1-t1)-low);
      }

      // Limit ray start points to the projected specimen bounds, including
      // an anisotropically positioned cropped stack and slight pixel padding.
      let minV=Infinity,maxV=-Infinity;
      for (const z of [0,zTop]) {
        const vCenter=(z-fullDepth/2)*zv*sz;
        const half=(Math.abs(sx)*w+Math.abs(sy)*h)*px/2;
        minV=Math.min(minV,vCenter-half);maxV=Math.max(maxV,vCenter+half);
      }
      const minRow=clamp(Math.floor(ch/2+fit*minV)-1,0,ch);
      const maxRow=clamp(Math.ceil(ch/2+fit*maxV)+1,0,ch);
      const minCol=clamp(Math.floor((cw-fit*screenW)/2)-1,0,cw);
      const maxCol=clamp(Math.ceil((cw+fit*screenW)/2)+1,0,cw);
      const toByte=v=>clamp((v+.5)|0,0,255);
      const pack=(r,g,b)=>(0xff000000|toByte(r)|(toByte(g)<<8)|(toByte(b)<<16))>>>0;
      for (let row=minRow;nChannels && row<maxRow;row++) {
        const v=(row+.5-ch/2)/fit;
        const xRow=maxX/2+sx*v/px, yRow=maxY/2+sy*v/px;
        const oz=fullDepth/2+sz*v/zv;
        if (!verticalRay && (oz<0 || oz>zTop)) continue;
        const zRay0=(0-oz)*invZ, zRay1=(zTop-oz)*invZ;
        const nearZ=verticalRay ? Math.max(zRay0,zRay1) : Infinity;
        const farZ=verticalRay ? Math.min(zRay0,zRay1) : -Infinity;
        for (let col=minCol;col<maxCol;col++) {
          const u=(col+.5-cw/2)/fit;
          const ox=xRow+rx*u/px,oy=yRow+ry*u/px;
          let near=nearZ,far=farZ;
          if (invX) {
            const a=(-.5-ox)*invX,b=(w-.5-ox)*invX;
            far=Math.max(far,Math.min(a,b));near=Math.min(near,Math.max(a,b));
          } else if (ox<-.5 || ox>w-.5) continue;
          if (invY) {
            const a=(-.5-oy)*invY,b=(h-.5-oy)*invY;
            far=Math.max(far,Math.min(a,b));near=Math.min(near,Math.max(a,b));
          } else if (oy<-.5 || oy>h-.5) continue;
          if (near<far) continue;
          let outR=0,outG=0,outB=0,transmission=1;
          maximum.fill(0);
          if (last===0) {
            const x=clamp(ox+dx*near,0,maxX),y=clamp(oy+dy*near,0,maxY);
            const i=Math.min(x|0,maxX-1),j=Math.min(y|0,maxY-1);
            for (let c=0;c<nChannels;c++) {
              maximum[c]=sample(sources[c],j*w+i,x-i,y-j,0);
              if (composite) {
                const intensity=contrast[c][clamp((maximum[c]+.5)|0,0,bitMax)];
                outR+=red[c]*intensity;outG+=green[c]*intensity;outB+=blue[c]*intensity;
              }
            }
          } else {
            const startZ=clamp(oz+dz*near,0,zTop),endZ=clamp(oz+dz*far,0,zTop);
            const first=clamp(slabAt(startZ),0,last-1), final=clamp(slabAt(endZ),0,last-1);
            const increment=first<=final ? 1 : -1;
            for (let k=first;;k+=increment) {
              const lo=levels[k],hi=levels[k+1], invGap=1/(hi-lo);
              let front=near,back=far;
              if (verticalRay) {
                const ta=(lo-oz)*invZ, tb=(hi-oz)*invZ;
                front=Math.min(near,Math.max(ta,tb));back=Math.max(far,Math.min(ta,tb));
              }
              const length=front-back;
              if (length>EPS) {
                const steps=Math.max(1,Math.ceil(length*sampleRate-.000001));
                const delta=length/steps,s0=k*stride;
                // MIP explicitly samples both acquired end planes, including
                // the native internal plane crossings. Emission uses midpoints.
                const n=composite ? steps : steps+1;
                const t0=front-(composite?.5*delta:0);
                let x=ox+dx*t0,y=oy+dy*t0,weight=(oz+dz*t0-lo)*invGap;
                const ddx=dx*delta,ddy=dy*delta,ddz=dz*delta*invGap;
                const opticalStep=.5*delta*physicalPerT/meanGap;
                for (let l=0;l<n;l++,x-=ddx,y-=ddy,weight-=ddz) {
                  const vx=clamp(x,0,maxX),vy=clamp(y,0,maxY);
                  const i=Math.min(vx|0,maxX-1),j=Math.min(vy|0,maxY-1);
                  const i0=s0+j*w+i,fx=vx-i,fy=vy-j,zf=clamp(weight,0,1);
                  if (composite) {
                    let r=0,g=0,b=0,strongest=0;
                    for (let c=0;c<nChannels;c++) {
                      const amount=sample(sources[c],i0,fx,fy,zf);
                      const v=contrast[c][Math.min(bitMax,(amount+.5)|0)];
                      if (v>strongest) strongest=v;
                      r+=v*red[c];g+=v*green[c];b+=v*blue[c];
                    }
                    const alpha=opacity[Math.min(8192,(strongest*opticalStep*1024+.5)|0)];
                    const contribution=transmission*alpha;
                    outR+=contribution*Math.min(255,r);outG+=contribution*Math.min(255,g);
                    outB+=contribution*Math.min(255,b);transmission*=1-alpha;
                  } else {
                    for (let c=0;c<nChannels;c++) {
                      const amount=sample(sources[c],i0,fx,fy,zf);
                      if (amount>maximum[c]) maximum[c]=amount;
                    }
                  }
                }
              }
              if (k===final || (composite && transmission<.002)) break;
            }
          }
          const p=row*cw+col;
          if (composite) words[p]=pack(outR,outG,outB);
          else for (let c=0;c<nChannels;c++) planes[c][p]=Math.min(bitMax,(maximum[c]+.5)|0);
        }
      }
      if (!composite && active.length) {
        const projected=active.map(channel=>cachedView.mip.get(channel.id));
        const luts=active.map(channel=>channel.lut),tints=active.map(channel=>channel.color);
        // Code zero is mapped to zero by the fluorescence display black level.
        // Traced channels can then share the same black background.
        for (let row=minRow;row<maxRow;row++) {
          for (let p=row*cw+minCol,lim=row*cw+maxCol;p<lim;p++) {
            let r=0,g=0,b=0;
            for (let c=0;c<active.length;c++) {
              const v=luts[c][projected[c][p]], color=tints[c];
              r+=v*color[0];g+=v*color[1];b+=v*color[2];
            }
            words[p]=pack(r,g,b);
          }
        }
      }
      context.putImageData(image,0,0);
      if (options.box) {
        // Trace only the projected hull. A fine cyan dash distinguishes this
        // geometric guide from the white signal; no line crosses the volume.
        const corners=[];
        for (const x of [-w*px/2,w*px/2]) for (const y of [-h*px/2,h*px/2]) for (const level of [0,zTop]) {
          const z=(level-fullDepth/2)*zv;
          corners.push([cw/2+fit*(rx*x+ry*y),ch/2+fit*(sx*x+sy*y+sz*z)]);
        }
        corners.sort((a,b)=>a[0]-b[0] || a[1]-b[1]);
        const turn=(a,b,c)=>(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0]);
        const side=pts=>{
          const chain=[];
          for (const p of pts) {
            while (chain.length>1 && turn(chain.at(-2),chain.at(-1),p)<=1e-8) chain.pop();
            chain.push(p);
          }
          return chain.slice(0,-1);
        };
        const hull=side(corners).concat(side(corners.slice().reverse()));
        if (hull.length>1) {
          context.save();context.lineWidth=Math.max(.5,.9*scale);
          context.strokeStyle="#528886";context.setLineDash([4*scale,4*scale]);
          context.beginPath();context.moveTo(...hull[0]);
          hull.slice(1).forEach(p=>context.lineTo(...p));context.closePath();context.stroke();context.restore();
        }
      }
      stats={backend:"CPU",rasterWidth:cw,rasterHeight:ch,sourceWidth:w,sourceHeight:h,
             sourcePlanes:d,displayedPlanes:last+1,mode:options.mode,
             activeChannels:active.map(channel=>channel.id),
             preview,box:options.box,micronsPerCssPixel:scale/fit,exaggeration:zv};
      return {...stats};
    }

    const observer=typeof ResizeObserver==="function" ? new ResizeObserver(()=>schedule(false)) : null;
    if (observer) observer.observe(canvas);
    function destroy() {
      if (observer) observer.disconnect();
      if (requested) cancelAnimationFrame(requested);
      if (settleTimer) clearTimeout(settleTimer);
      volume=null;image=null;cachedView=null;requested=0;
    }
    return {setVolume,setOptions,draw,destroy,getState:()=>stats && {...stats}};
  }
  window.MultiInkVolume={create,makeLut};
})();
