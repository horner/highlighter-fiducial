"""Build the offline 3D surface page of the existing instrument report."""
from base64 import b64encode
from html import escape
import json

from ink_surface_analysis import FILES, OUT, WORK


def embedded(path, mime):
    return "data:"+mime+";base64,"+b64encode(path.read_bytes()).decode("ascii")


def main():
    data=json.loads((WORK/"ink-surface-data.json").read_text(encoding="utf8"))
    light=json.loads((WORK/"face-bare"/"surface.json").read_text(encoding="utf8"))
    data["brightfield"]=light["fields"]
    assert [f["label"] for f in data["fields"]]==[f["label"] for f in light["fields"]]
    face_figure=embedded(OUT/"Disc-face-height.png","image/png")
    transmitted_figure=embedded(WORK/"face-td"/"P3-off-ink-focus.png","image/png")
    overview=embedded(OUT/"3D-surface-overview.png","image/png")
    section=embedded(WORK/"ink-3d-cross-section.png","image/png")
    audit=embedded(WORK/"ink-3d-patch-audit.csv","text/csv")
    rows=[]
    for i,f in enumerate(data["fields"],1):
        relative=f["p10p90"]
        band="–".join(f"{z:,.1f}" for z in relative) if relative else "Unresolved"
        median=f"{f['reference']:,.1f}" if f["count"] else "—"
        rows.append(f'<tr><th scope="row">{i}. {escape(f["label"])}</th><td>{f["count"]:,} / 1,024</td><td>{f["coverage"]:.0%}</td><td>{median}</td><td>{band}</td></tr>')
    ns,ax=(p.relative_to(OUT).as_posix() for p in FILES)
    viewer=(WORK/"ink_surface_viewer.js").read_text(encoding="utf8")
    style=(WORK/"ink_surface_viewer.css").read_text(encoding="utf8")
    data_json=json.dumps(data,allow_nan=False,separators=(",",":")).replace("<","\\u003c")
    doc=f"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Disc face height in stage Z | 10× acquisition record</title>
<style>
*{{box-sizing:border-box}}body{{font:16px/1.55 system-ui,'Segoe UI',sans-serif;color:#17323b;max-width:1150px;margin:0 auto;padding:25px clamp(16px,4vw,48px) 64px}}a{{color:#09655e;text-underline-offset:.15em}}nav{{display:flex;flex-wrap:wrap;gap:.6rem 1.35rem;padding-bottom:14px;border-bottom:1px solid #c4d4d0;color:#315655;font-size:.93rem}}nav span{{font-weight:700}}header small{{color:#56676c}}header{{margin-top:1.65rem}}h1,h2{{line-height:1.15;letter-spacing:-.025em}}h1{{font-size:clamp(2rem,4.3vw,3.2rem);margin:.48rem 0 .72rem}}h2{{font-size:clamp(1.42rem,3vw,1.83rem);margin:2.45rem 0 .6rem}}p{{max-width:82ch;margin:.65rem 0}}.lead{{font-size:1.13rem}}.note,figcaption{{font-size:.9rem;color:#49636a}}figure{{margin:1.3rem 0}}figure img{{width:100%;height:auto;display:block}}figcaption{{margin-top:.55rem}}.statictip{{margin:.75rem 0;}}.static-view{{display:block}}body.enhanced .static-view{{display:none}}.scroll{{overflow-x:auto}}table{{border-collapse:collapse;width:100%;font-size:.92rem;font-variant-numeric:tabular-nums;font-feature-settings:'tnum'}}thead{{background:#edf5f1;color:#365150}}th,td{{padding:.58rem .58rem;border-bottom:1px solid #d9e5e1;text-align:right;vertical-align:top}}th:first-child{{text-align:left}}thead th{{font-weight:600}}tbody th{{font-weight:550}}details{{margin:1.5rem 0;border-block:1px solid #d4e0dc;padding:.85rem 0}}summary{{font-weight:650;color:#205d57;cursor:pointer}}details p{{font-size:.93rem}}.links{{display:flex;flex-wrap:wrap;gap:.5rem 1.15rem;margin-top:.8rem}}.source-list{{margin:.35rem 0;padding-left:1.4rem}}.source-list li{{margin:.4rem 0}}
{style}
@media(max-width:580px){{table{{font-size:.80rem}}th,td{{padding:.5rem .35rem}}}}
@media print{{@page{{margin:12mm}}body{{max-width:none;padding:0;font-size:10pt}}nav,.statictip,.links,.print-hide{{display:none}}header{{margin-top:0}}body.enhanced .static-view{{display:block}}.static-view img{{max-height:150mm;object-fit:contain}}figure,table{{break-inside:avoid}}h2{{break-after:avoid}}.section-figure img{{max-height:82mm;object-fit:contain}}}}
</style></head><body>
<nav aria-label="Report pages"><a href="Run-record.html">1 · Acquisition record</a><span aria-current="page">2 · Disc face height</span><a href="Raw-fluorescence.html">3 · Four-channel fluorescence</a><a href="Disc-rim-and-thickness.html">4 · Disc rim and thickness</a></nav>
<header><small>12 December 2026 · Hydroxyapatite disc · Dry 10× objective</small><h1>Height of the glass-facing disc surface</h1></header>
<p class="lead"><strong>At point 3, Graffiti yellow, the best estimate for the disc face is about Z 4300–4303 µm on the Ti2.</strong> In 43 low-ink areas alongside the mark, brightfield texture came into focus on both sides of the dye. The middle 80% of focus heights fell between two adjacent planes, 4298.9 and 4302.9 µm. A low-fluorescence strip in the AX transmitted-light image independently peaked at 4301.9 µm.</p>
<p>These are microscope focus coordinates through the slide. Assigning them to the mineral face assumes the weakly fluorescent texture is on that face. The 488 nm ink at the same point focused at a lower stage setting, with a field median of 4293.9 µm on NSPARC and 4298.0 µm on AX.</p>
<h2>Explore the measured heights</h2>
<p>Each tile shows the Z of the sharpest acquired plane in one roughly 55 µm patch. Select a patch on the image to read its stage Z. The default view uses low-ink brightfield texture. Select fluorescent ink to explore the four marked fields with usable fluorescence. Gaps are unmeasured.</p>
<div id="surface-explorer"></div>
<figure><a href="Disc-face-height.png"><img src="{face_figure}" alt="Graffiti yellow brightfield field with the low-ink patches used to measure local stage Z."></a></figure>
<h2>Surface focus at the five positions</h2>
<div class="scroll"><table><thead><tr><th scope="col">Position</th><th scope="col">Brightfield / transmitted-light evidence for face Z (µm)</th><th scope="col">NSPARC ink median Z (µm)</th></tr></thead><tbody>
<tr><th scope="row">1. BIC green</th><td>Low-ink face unresolved. Marked texture has a broad peak near 4360–4362.</td><td>4352</td></tr>
<tr><th scope="row">2. BIC yellow</th><td>Low-ink face unresolved. Marked texture peaks near 4356–4359.</td><td>4352</td></tr>
<tr><th scope="row">3. Graffiti yellow</th><td>About 4300–4303 across low-ink patches. AX transmitted light peaks at 4302 in a weakly fluorescent strip.</td><td>4294</td></tr>
<tr><th scope="row">4. Graffiti green</th><td>About 4303 in two adjacent low-ink patches. Across the broader marked field, Fi3 and AX transmitted light peak near 4311–4312.</td><td>4300</td></tr>
<tr><th scope="row">5. Sharpie green</th><td>Unresolved. Marked texture was still sharpening at the upper scan limit.</td><td>Unresolved</td></tr></tbody></table></div>
<p class="note">The stage Z values refer to local areas. The map leaves unsampled areas between fields open. The spread across patches describes spatial variation, and the 4 µm plane spacing limits axial sampling.</p>
<details><summary>How the low-ink face estimate was tested</summary>
<p>The Fi3 brightfield focus survey recorded 23 planes in 4 µm steps. The visible-ink mask from the earlier 4× Fi3 images and the 10× NSPARC 488 nm projection were mapped into each Fi3 field using image calibration and stage coordinates. The analysis selected low-fluorescence patches with little visible ink and a texture maximum bracketed by softer images on both sides. Each retained patch stores the measured Ti2 Z of its sharpest brightfield plane.</p>
<p>For the displayed map, visible ink occupied less than 2% of each qualifying patch and the 488 nm signal was in the lowest 35% of its field. Repeating the analysis with three visible-ink cutoffs from 1% to 5% and three fluorescence cutoffs from the 25th to the 50th percentile retained 40–47 patches at point 3. The middle 80% of their heights stayed at 4298.9–4302.9 µm in all nine combinations.</p>
<p>At Graffiti yellow, 21 patches peaked at 4298.9 µm, 21 at 4302.9 µm and one at 4306.9 µm. The corresponding AX transmitted-light focus check used native columns 32–127 and rows 128–383 in the weakly fluorescent part of the field. The same recorded plane at 4301.94 µm maximized the image-gradient score at two smoothing scales. Contrast from glass, residue or the coating can also contribute to optical focus. The data give a local optical estimate without a separately identified mineral interface.</p>
<figure><img src="{transmitted_figure}" alt="The off-ink transmitted-light strip at point 3 and its focus curves across the AX stack."></figure>
<p class="links"><a href="Focus-surveys/Fi3-190855722840/10x-Fi3-five-inks-4271-4359.nd2">Original 10× Fi3 stack</a><a href="Disc-face-heights.csv" download>Low-ink focus measurements by patch</a></p></details>
<h2>Fluorescent ink as a surface marker</h2>
<p>The paired 488 nm detectors agreed within one nominal Z step on the retained patches. The median in each row is an estimate for the coating where it follows the disc face.</p>
<figure class="static-view"><img src="{overview}" alt="Oblique plots of the four detected ink layers, with gaps wherever local depth was uncertain."></figure>
<p class="statictip"><a href="3D-surface-overview.png">Open the four ink-focus maps side by side</a></p>
<div class="scroll"><table><thead><tr><th scope="col">Ink mark</th><th scope="col">Accepted patches</th><th scope="col">Field coverage</th><th scope="col">Median Ti2 Z (µm)</th><th scope="col">Middle 80% of Z (µm)</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>
<p class="note">The Z statistics use accepted patches only. The 4 µm spacing sets the depth sampling. Decimal places identify encoder readings. Sharpie had two isolated candidate depths, with too little neighboring support to draw a surface.</p>
<figure class="section-figure"><img src="{section}" alt="Side views of a Graffiti yellow strip in both detectors. Their focus measurements follow similar depths across the fluorescent region."><figcaption>The rings follow local texture through 13 acquired planes. The images average intensity over field Y = 880–935 µm on the image grid. Each detector has its own contrast scale.</figcaption></figure>
<details><summary>How the surface was detected</summary>
<p>The analysis used the 488 nm fluorescence channel from the final NSPARC and AX stacks. All five image pairs had a measured median registration shift of zero pixels. Each 512 × 512 image was split into 1,024 non-overlapping 16 × 16 pixel patches (54.98 µm per side). For each patch and detector, the focus score was the mean squared image gradient after square-root intensity scaling and Gaussian smoothing at 1.5 pixels. The highest score selected one of the recorded Z planes.</p>
<p>A patch needed a peak inside both scans, with the focus score at both ends at most 80% of its peak in each detector. The measured peaks had to agree within one nominal 4 µm step, allowing 0.3 µm for encoder variation. The AX and NSPARC focus curves needed correlation ≥0.70 and their local image texture correlation ≥0.60 at the NSPARC peak plane. Separated competing peaks were excluded. Only groups of four or more edge-connected passing patches were drawn. All displayed Z values come from the NSPARC encoder events. No heights were filled across gaps.</p>
<p>The result locates the best-focused fluorescent texture through the glass. Ink thickness, substrate fluorescence and optical blur can affect that depth. Absolute mineral-surface height and roughness would require independent calibration.</p></details>
<h2>Source stacks and patch measurements</h2>
<p>Each native file contains five marked fields and 13 measured planes per field. The patch table records both detectors’ peak Z, focus-curve agreement, image correlation and the final inclusion flag.</p>
<p class="links"><a href="{ns}">NSPARC fluorescence stack</a><a href="{ax}">AX fluorescence stack</a><a download="10x-488nm-surface-patches.csv" href="{audit}">Download the patch measurements</a></p>
<script id="surface-data" type="application/json">{data_json}</script><script>{viewer}
if (document.querySelector('#surface-explorer canvas')) document.body.classList.add('enhanced');
</script></body></html>"""
    (OUT/"3D-surface.html").write_text(doc,encoding="utf8")

if __name__=="__main__":
    main()
