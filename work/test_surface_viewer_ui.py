"""Exercise this local visualization in an isolated, headless Edge renderer."""
import json
from pathlib import Path
import re
import subprocess
from PIL import Image

work=Path(__file__).parent.resolve()
out=work/"surface-viewer-check"
out.mkdir(exist_ok=True)
data=(work/"ink-surface-data.json").read_text(encoding="utf-8")
css=(work/"ink_surface_viewer.css").read_text(encoding="utf-8")
js=(work/"ink_surface_viewer.js").read_text(encoding="utf-8")
test="""
const field=document.querySelector('[data-key="field"]'), scale=document.querySelector('[data-key="scale"]');
const empty=document.querySelector('.sv-empty'), map=document.querySelector('[data-plot="map"]');
const tests={};
tests.defaultIsGraffitiYellow=field.value==='2';
tests.defaultScale=scale.value==='12';
tests.visible3D=empty.hidden;
document.querySelector('[data-action="left"]').click();
document.querySelector('[data-action="tilt"]').click();
tests.topView=document.querySelector('[data-action="tilt"]').textContent==='Oblique view';
document.querySelector('[data-action="reset"]').click();
tests.reset=document.querySelector('[data-action="tilt"]').textContent==='Top view';
scale.value='1';scale.dispatchEvent(new Event('change'));
field.value='4';field.dispatchEvent(new Event('change'));
tests.sharpieMasked=!empty.hidden && empty.textContent.includes('upper Z limit');
map.dispatchEvent(new KeyboardEvent('keydown',{key:'ArrowRight'}));
tests.noFakeHeight=document.querySelector('.sv-pick').textContent.includes('unresolved');
field.value='2';field.dispatchEvent(new Event('change'));
scale.value='12';scale.dispatchEvent(new Event('change'));
const c=document.querySelector('[data-plot="3d"]');
const m=map.getBoundingClientRect();
const r=document.querySelector('#surface-explorer').getBoundingClientRect();
tests.fitsViewport=r.right<=document.documentElement.clientWidth+1 && m.right<=r.right && m.left>=r.left;
setTimeout(()=>{
  const p=c.getContext('2d').getImageData(0,0,c.width,c.height).data;
  const colors=new Set();
  for(let i=0;i<p.length;i+=16)if(p[i+3] && p[i+1]>95 && p[i]>15) colors.add(65536*p[i]+256*p[i+1]+p[i+2]);
  tests.depthColorsDrawn=colors.size>8;
  let n=0;const a=map.getContext('2d').getImageData(0,0,map.width,map.height).data;
  for(let i=0;i<a.length;i+=16)if(a[i+1]>0)n++;
  tests.mapPixels=n>1000;
  document.querySelector('#tests').textContent=JSON.stringify(tests);
},250);
"""
page=out/"viewer-check.html"
page.write_text(f"""<!DOCTYPE html><meta name="viewport" content="width=device-width,initial-scale=1">
<meta charset="utf-8"><style>body{{font:16px/1.5 system-ui;background:white;max-width:1040px;margin:auto;padding:14px;}}{css}
@media(max-width:720px){{body{{width:395px;max-width:100%;box-sizing:border-box;margin-left:0;}}}}</style>
<h1>Local depth of fluorescent ink</h1><div id="surface-explorer"></div>
<script type="application/json" id="surface-data">{data}</script><script>{js}</script>
<output id="tests" hidden></output><script>{test}</script>""",encoding="utf-8")
exe=Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")
for width,height in [(1100,770),(430,920)]:
    web_args=[str(exe),"--headless","--disable-gpu","--disable-extensions","--no-first-run",
              f"--user-data-dir={out/'headless-profile'}",f"--window-size={width},{height}",
              "--hide-scrollbars","--virtual-time-budget=1600"]
    result=subprocess.run([*web_args,"--dump-dom",page.as_uri()],capture_output=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
    html=result.stdout.decode("utf-8",errors="replace")
    match=re.search(r'<output id="tests" hidden="">([^<]+)</output>',html)
    if not match:
        raise RuntimeError("Renderer did not return test results: "+result.stderr.decode(errors="replace")[-350:])
    results=json.loads(match.group(1))
    print(width,results,flush=True)
    if not all(results.values()):raise RuntimeError("Interactive viewer test failed.")
    shot=out/f"viewer-{width}.png"
    subprocess.run([*web_args,f"--screenshot={shot}",page.as_uri()],capture_output=True,timeout=45,creationflags=subprocess.CREATE_NO_WINDOW)
    im=Image.open(shot).convert("RGB")
    im.thumbnail((860,680))
    im.save(out/f"viewer-{width}-thumb.jpg",quality=92)
