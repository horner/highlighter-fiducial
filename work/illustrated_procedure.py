"""Generate the offline acquisition record using evidence saved during the run."""
from pathlib import Path
from html import escape
from base64 import b64encode
import json
import xml.etree.ElementTree as ET


out=Path("outputs")
shots=out/"Procedure"
def inline(path):
    return "data:image/png;base64,"+b64encode(path.read_bytes()).decode("ascii")

def figure(path,kind,name,caption):
    return f"""<figure><button type="button" class="enlarge" aria-label="Enlarge {escape(name)}"><img loading="lazy" src="{inline(path)}" alt="{escape(name)}"></button>
    <figcaption><small>{escape(kind)}</small><b>{escape(name)}</b>{escape(caption)}</figcaption></figure>"""

captions={
    "01_Saved_XYZ_positions.png":("Setup","Saved positions","The XY list contains five checked rows with individual Z coordinates. The XY acquisition dimension is still off at this stage."),
    "02_AX_five_point_surface_config.png":("Setup","Enable the five-point survey","XY is on, Include Z recalls each point’s focus, and the Z-stack dimension is off. The experiment strip shows five positions."),
    "03_AX_single_plane_result.png":("Survey result","Inspect a survey plane","The NIS image window displays the single-plane AX survey. The selected position is BIC green. Its ND2 file contains all five positions."),
    "04_AX_channels_powers_gains_and_objective.png":("Survey settings","Review the AX detector settings","The acquisition panel shows the active 4× objective, four fluorescence detectors and the TD reference. The visible settings apply to the single-plane survey."),
    "05_AX_stack_positions.png":("Final stack setup","Enable XY and Z","Both dimensions are enabled. The same five saved positions supply the center Z for each field."),
    "06_Relative_Z_stack.png":("Final stack setup","Set the stack relative to each point","The Z tab requests three planes at −8, 0 and +8 µm. The selected direction is bottom to top, with the active shutter closed during Z movement.")
}
extra=Path("work/procedure_final.json")
supp=json.loads(extra.read_text(encoding="utf8")) if extra.exists() else {}
captions.update(supp.get("captions",{}))
positions=[]
for i,p in enumerate(ET.parse(r"D:\dougfeducials\multipoints.xml").getroot().find("no_name").findall("*")):
    if p.tag.startswith("Point"):
        positions.append(tuple(float(p.find(k).get("value")) for k in ("dXPosition","dYPosition","dZPosition")))
names=["BIC green","BIC yellow","Graffiti yellow","Graffiti green","Sharpie green"]
rows="".join(f"<tr><td>{i}</td><td>{n}</td><td>{x/1000:.3f}</td><td>{y/1000:.3f}</td><td>{z:.2f}</td></tr>"
              for i,(n,(x,y,z)) in enumerate(zip(names,positions),1))
css="""
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;color:#182e34;font:16px/1.53 'Segoe UI',system-ui,sans-serif;background:#f5f7f4}main{max-width:1110px;margin:0 auto;padding:3.5rem clamp(1rem,4vw,4rem) 5rem;background:white}header{padding-bottom:1.3rem;border-bottom:2px solid #234d51}
h1{font-size:clamp(1.85rem,4.5vw,3.25rem);letter-spacing:-.045em;line-height:1.1;margin:.4rem 0 .7rem}
h2{font-size:1.55rem;letter-spacing:-.025em;line-height:1.2;margin:2.3rem 0 .65rem}p{max-width:84ch;margin:.6rem 0 1.1rem}header p{color:#516166;margin:0}
.identifier{font-size:.78rem;font-weight:650;color:#22625b}
table{border-collapse:collapse;margin:.8rem 0 1.2rem;font-variant-numeric:tabular-nums;font-size:.94rem;width:100%}th{background:#eaf2ed;text-align:left;color:#244b4d}th,td{padding:.53rem .75rem;border-bottom:1px solid #d9e3de}tr:last-child td{border-bottom:1px solid #8ea9a1}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:1rem}figure{margin:0;background:#f4f6f3;border:1px solid #d4dfd8;border-radius:5px;overflow:hidden}
figcaption{padding:.7rem .9rem 1rem;font-size:.91rem;color:#485c5e}figcaption small{font-weight:bold;color:#42716c;font-size:.73rem}figcaption b{display:block;font-size:1rem;color:#17383c;margin:.06rem 0 .21rem}
.enlarge{display:block;width:100%;background:#e1e9e4;cursor:zoom-in;border:0;padding:.45rem}img{display:block;max-width:100%}.enlarge img{margin:auto;width:100%;height:245px;object-fit:contain}dialog{position:fixed;inset:1.5vh 1vw;width:98vw;height:97vh;max-width:none;max-height:none;border:0;padding:0;border-radius:4px;background:#171b1d}dialog::backdrop{background:#1a2629df}dialog .panel{height:calc(100% - 48px);overflow:auto;display:flex;align-items:flex-start}#detail{object-fit:contain;width:100%;height:100%;max-width:none;cursor:zoom-in}#detail.full{width:auto;height:auto;cursor:zoom-out}dialog form{height:48px;display:flex;justify-content:space-between;align-items:center;padding:0 .8rem;background:#eff4ef}dialog button{padding:.3rem .8rem} @media(max-width:680px){.grid{grid-template-columns:1fr}table{font-size:.8rem}th,td{padding:.4rem .25rem}}
@media print{body,main{background:white;padding:0}figure{break-inside:avoid}h2{break-after:avoid}.enlarge img{height:160px}dialog{display:none}header{padding-top:0}}
"""
parts=[f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>Hydroxyapatite ink imaging · Acquisition record</title><style>{css}</style></head>
<body><main><header><div class="identifier">Nikon Ti2 · NIS-Elements AR · 12 December 2026</div><h1>Hydroxyapatite ink imaging</h1><p>Acquisition procedure and instrument record for five marked sites on one disk.</p></header>"""]
parts.append(f"""<section><h2>1. Locate the five marks</h2><p>Use the existing stitched brightfield scan to locate the disk. In ND Acquisition, open the XY tab and check the five rows in their stored order. Enable Include Z so each position uses its saved focus.</p><table><thead><tr><th>Point</th><th>Mark</th><th>X (mm)</th><th>Y (mm)</th><th>Z (µm)</th></tr></thead><tbody>{rows}</tbody></table>
<div class="grid">{figure(out/"Disk-overview.png","Brightfield result","Whole-disk map","Markers project the saved stage coordinates onto the original mosaic. The rectangular brightness differences come from the source tiles.")}{figure(shots/"01_Saved_XYZ_positions.png",*captions["01_Saved_XYZ_positions.png"])}</div></section>""")
parts.append(f"""<section><h2>2. Capture the color reference</h2><p>Select Fi3 and retain the 4× objective. For the five-position capture, auto-exposure was off, exposure was 220 ms and gain was 2.0×. Each native color frame contains 2,880 × 2,048 pixels at 1.093 µm/pixel. The five saved frames are in <b>Optical_Fi3.nd2</b>.</p>
<div class="grid">{figure(out/"Optical_Fi3_five_fields.png","Fi3 result","Five color fields","The marked center in each panel is a 219 µm square. These fields document visible appearance at the saved focus.")}{figure(out/"Fi3-visible-ink-regions.png","Fi3 analysis","Marked and visually unmarked regions","Local sample and reference squares are labeled I and B. Their centers are recorded in Fi3-reference-regions.csv.")}</div></section>""")
parts.append("""<section><h2>3. Survey fluorescence on AX</h2><p>Select AX, keep the 4× objective, and run one 512 × 512 plane at each stored position. The survey used a 1.0 µs dwell, 1× zoom and two line-series passes. The first grouped GFP, RFP and transmitted light (TD). The second grouped DAPI and Cy5. TD records transmitted light. Channel names refer to instrument bands.</p>
<table><thead><tr><th>Survey band</th><th>Excitation (nm)</th><th>Detection (nm)</th><th>Laser power (%)</th><th>Gain</th></tr></thead><tbody>
<tr><td>GFP</td><td>488</td><td>500–550</td><td>1.0</td><td>43.1</td></tr><tr><td>RFP</td><td>561</td><td>577–622</td><td>1.0</td><td>22.2</td></tr>
<tr><td>DAPI</td><td>405</td><td>429–474</td><td>1.0</td><td>50.0</td></tr><tr><td>Cy5</td><td>640</td><td>650–850</td><td>1.0</td><td>50.0</td></tr>
<tr><td>TD</td><td>Shared illumination</td><td>Transmitted light</td><td>—</td><td>38.7</td></tr></tbody></table>
<p>Check the raw range of each fluorescence channel before setting final powers. The single-plane survey is retained as <b>AX_surface_pilot.nd2</b>.</p><div class="grid">""")
parts.extend(figure(shots/n,*captions[n]) for n in list(captions)[1:4])
parts.append("</div></section>")
parts.append("""<section><h2>4. Set the AX surface stack</h2><p>In ND Acquisition, enable XY and Z. Choose Relative with a 16 µm range and 8 µm step. At each saved point this places one plane at the recorded focus and one on either side.</p>""")
parts.append(supp.get("ax",""))
parts.append('<div class="grid">')
parts.extend(figure(shots/n,*captions[n]) for n in list(captions)[4:6])
parts.extend(figure(shots/n,*captions[n]) for n in supp.get("ax_shots",[]))
parts.append("</div></section>")
for key,title in [("nsparc","5. Image the same fields with NSPARC"),("repeat","6. Check signal after repeat exposure")]:
    if key in supp:
        parts+=["<section><h2>"+title+"</h2>",supp[key],'<div class="grid">']
        parts.extend(figure(shots/n,*captions[n]) for n in supp.get(key+"_shots",[]))
        parts.append("</div></section>")
parts.append(supp.get("extras",""))
parts.append("""</main><dialog id="viewer"><form method="dialog"><strong id="imgtitle"></strong><button aria-label="Close image">Close</button></form><div class="panel"><img id="detail" alt=""></div></dialog>
<script>
const viewer=document.querySelector('#viewer'), image=document.querySelector('#detail');
for(const btn of document.querySelectorAll('.enlarge'))btn.addEventListener('click',()=>{let thumb=btn.querySelector('img');image.src=thumb.src;image.alt=thumb.alt;image.classList.remove('full');document.querySelector('#imgtitle').textContent=thumb.alt;viewer.showModal()});
image.addEventListener('click',()=>image.classList.toggle('full'));
</script></body></html>""")
target=out/"Illustrated-acquisition-procedure.html"
html="".join(parts)
html=html.replace("Use the existing stitched brightfield scan to locate the disk.",'Use the existing stitched brightfield scan to locate the disk. The <a href="Ink_disk_five_positions.xml">saved NIS XYZ list</a> contains all five points.')
html=html.replace("The two screens below record the move from the initial SR setup to CF mode.","On reuse, the saved optical preset initially opens in SR mode. Select CF explicitly and confirm the integration setting before acquisition.")
destinations=[("1. Locate","locations","Saved points"),("2. Capture","color","Fi3"),("3. Survey","survey","AX survey"),("4. Set","ax","AX stack"),("5. Image","nsparc","NSPARC"),("6. Check","repeat","Repeat check")]
nav=[]
for prefix,anchor,label in destinations:
    match="<section><h2>"+prefix
    if match in html:
        html=html.replace(match,f'<section id="{anchor}"><h2>'+prefix,1)
        nav.append(f'<a href="#{anchor}">{label}</a>')
html=html.replace("</header>","</header><nav aria-label='Acquisition stages'>"+"".join(nav)+"</nav>",1)
for p in sorted(out.glob("*.nd2")):
    html=html.replace("<b>"+p.name+"</b>",f'<a href="{p.name}">{p.name}</a>')
html=html.replace("</style>","nav{display:flex;flex-wrap:wrap;gap:.25rem 1.25rem;padding:.65rem 0;border-bottom:1px solid #b7c8c0}nav a{color:#245c57;text-underline-offset:.2rem;font-size:.9rem;font-weight:600}section{scroll-margin-top:1.2rem}</style>")
target.write_text(html,encoding="utf8")
print(f"{target} · {target.stat().st_size:,} bytes")
