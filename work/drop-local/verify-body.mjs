 const close = (a,b) => Math.abs(a-b)<0.055;
 const reference = JSON.parse(await readFile(join(here,"validation.json"),"utf8"));
 const numeric=(t)=>[...t.matchAll(/[\d,]+(?:\.\d+)?/g)].map(x=>Number(x[0].replaceAll(",","")));
 for (const key of ["nsparc","ax","pilot"]){
   await sel("scan",key);
   for(const outcome of reference[key]){
     await sel("z",String(outcome.plane));await until(async()=>await ev('Array.from(document.querySelectorAll("#p3-drop-plane img")).every(im=>im.complete&&im.naturalWidth===192)'));
     const [Z]=numeric(await ev(qs("left-z")+".textContent"));
     const [ink,bg]=numeric(await ev(qs("counts")+".textContent"));
     const [net,pct]=numeric(await ev(qs("value")+".textContent"));
     assert(close(Z,outcome.z)&&close(ink,outcome.ink)&&close(bg,outcome.bg)&&close(net,outcome.net));
     if(key==="pilot"){assert(pct===undefined);assert(await ev(qs("peak")+".disabled"));}
     else {assert(close(pct,outcome.pct));}
     const val=await ev(`(()=>{const c=document.createElement("canvas");c.width=c.height=192;const ctx=c.getContext("2d");ctx.drawImage(${qs("left")},0,0);return ctx.getImageData(108,97,1,1).data[0]})()`);
     assert.equal(val,outcome.probe);
   }
   checks[key]=reference[key].length;
 }
 await sel("scan","nsparc");await ev(qs("peak")+".click()");assert.equal(+await ev(qs("z")+".value"),6);
 await ev(qs("high")+".click()");assert.equal(+await ev(qs("z")+".value"),13);await ev(qs("low")+".click()");assert.equal(+await ev(qs("z")+".value"),1);
 await anim();
 const screen=async n=>{const img=await send("Page.captureScreenshot",{format:"png"});await writeFile(join(here,n),Buffer.from(img.data,"base64"));};
 await screen("desktop.png");
 await send("Emulation.setDeviceMetricsOverride",{width:320,height:780,deviceScaleFactor:1,mobile:false});await delay(200);
 checks.mobile=await ev('({width:innerWidth,document:document.documentElement.scrollWidth,fieldWidth:document.querySelector("#p3-drop-plane img").getBoundingClientRect().width})');
 assert(checks.mobile.document<=checks.mobile.width);await screen("mobile.png");
 assert.deepEqual(errors,[]);checks.errors=errors;console.log(JSON.stringify(checks));
