from pathlib import Path
from html import escape
from base64 import b64encode
import mimetypes
import re
from dropoff_report import section as dropoff_section

root=Path("outputs/Surface-series")
run=root/"Runs/20261212_183551_808329_10x_light"
photos=[
    ("01-objective-clearance.png","Ti2 objective clearance","The clearance control was selected before switching from 4× to the dry 10× objective."),
    ("02-10x-Fi3-start.png","10× Fi3 light path","The acquisition panel shows the Fi3 camera selected before the five-point light capture."),
    ("03-10x-Fi3-result.png","Fresh brightfield capture","NIS displays the saved 10× image of BIC green at point 1. The ND2 contains all five fields."),
    ("04-10x-NSPARC-optical-preset.png","NSPARC setup","The AX NSPARC light path and the four-channel sequence are visible at 10×."),
    ("05-10x-NSPARC-pilot-status.png","Settings at the first attempt","The panel shows 10×, CF mode, 512 × 512 sampling and 405, 488, 561 and 640 nm excitation. This attempt stopped before saving an ND2."),
    ("06-recovery-10x-coordinate.png","Instrument readback after recovery","The fitted dry 10× lens and measured XYZ were checked before imaging resumed."),
    ("07-10x-NSPARC-four-channel-recovery.png","Stationary fluorescence capture","The first image after recovery used the four-channel NSPARC CF preset at Graffiti yellow."),
    ("08-repaired-10x-pilot-acquisition.png","Repaired NSPARC acquisition","The native Nikon job collected four fluorescence channels at each of nine measured Z positions."),
    ("09-10x-AX-gain25.jpg","Testing a lower AX detector gain","The AX panel shows the GFP detector gain at 25% and 488 nm power at 0.2%. The Ti2 reads 4292.96 µm at the focused Graffiti yellow position. The green image open on the left is from the earlier Fi3 data."),
    ("10-10x-Fi3-fine-survey.jpg","Fine brightfield survey","NIS during the follow-up survey of BIC green, BIC yellow and Sharpie green."),
    ("11-10x-AX-final-acquisition.jpg","Five-point AX acquisition","The Nikon progress dialog shows point 4 of 5, plane 9 of 13, and 4 µm Z spacing during the final AX acquisition."),
]
def link(p,label):
    return f'<a href="{escape(p)}">{escape(label)}</a>'
figs=[]
for name,title,caption in photos:
    assert (root/"Configuration"/name).is_file()
    src="Configuration/"+name
    figs.append(f'<figure><figcaption><strong>{title}</strong><br>{caption}</figcaption><a href="{src}"><img loading="lazy" src="{src}" alt="{escape(title)}"></a></figure>')
results=link((run/'10x_light.nd2').relative_to(root).as_posix(),"Original 10× ND2")+' · '+link('10x-brightfield.png',"Full-size brightfield images")+' · '+link((run/'working-points.xml').relative_to(root).as_posix(),"10× working point list")
html=f"""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Hydroxyapatite disk | 10× acquisition record</title>
<style>body{{font:16px/1.55 system-ui;color:#17323b;max-width:1030px;margin:auto;padding:30px 24px}}h1,h2{{line-height:1.15}}h1{{font-size:2.5rem}}h2{{margin-top:2rem}}a{{color:#09655e}}p{{max-width:78ch}}img{{max-width:100%;height:auto}}figure{{margin:20px 0 38px}}figcaption{{margin-bottom:8px}}header small{{color:#56676c}}</style>
<nav aria-label="Report pages" style="display:flex;flex-wrap:wrap;gap:.6rem 1.35rem;padding-bottom:14px;margin-bottom:22px;border-bottom:1px solid #c4d4d0;color:#315655;font-size:.93rem"><strong aria-current="page">1 · Acquisition record</strong><a href="3D-surface.html">2 · Disc face height</a><a href="Raw-fluorescence.html">3 · Four-channel fluorescence</a><a href="Disc-rim-and-thickness.html">4 · Disc rim and thickness</a></nav>
<header><small>12 December 2026 · Nikon Ti2 · hydroxyapatite disk, ink facing down against a full glass slide</small><h1>Surface focus at 10×</h1></header>
<p><strong>The glass-facing disc surface at Graffiti yellow focuses at about Ti2 Z 4300–4303 µm.</strong> The estimate comes from 43 low-ink brightfield patches and a transmitted-light check. <a href="3D-surface.html">Explore the local surface heights on page 2.</a></p>
<p><a href="Runs/20261214_060804_982325_remounted_40x/40x-results.html"><strong>14 December 2026 · Remounted disc at 40×</strong></a> · Brightfield, NSPARC and AX Z-stacks from the remounted field.</p>
<p><a href="#dropoff-488">Explore the new 488 nm stacks and find where the ink signal reaches background.</a></p>
<!-- FOUR_CHANNEL_VIEWER -->
<!-- AXIAL_DROPOFF -->
<p><strong>Four highlighters reached measurable fluorescence focus through the slide.</strong> All five positions were captured in visible light, then in four-channel NSPARC and AX stacks. At 488 nm the texture peaked inside both fluorescence stacks for each highlighter. The Sharpie peaked at the upper boundary in both detectors; its surface focus remains unresolved.</p>
<figure><a href="10x-light-NSPARC-AX.png"><img src="10x-light-NSPARC-AX.png" alt="Five ink marks in visible light, NSPARC and AX, with a comparison of all four fluorescence channels"></a><figcaption>One selected brightfield plane and a 488 nm maximum projection for each detector. Each fluorescence column uses a common contrast scale across the five marks. The channel table summarizes the alignment of nine regions in matched physical fields.</figcaption></figure>
<p><strong>Use Graffiti yellow, point 3, at 488 nm for registration.</strong> All nine regions agreed, with a median normalized correlation of 0.975. Graffiti green also aligned in all nine regions (0.961). On the two BIC marks, 405 and 640 nm provided additional matches. The 561 nm channel provided a secondary check for Graffiti yellow. The brightest AX frame in the final 488 nm stack clipped 0.00153% of pixels at Graffiti yellow. The other four marks had zero pixels at that detector ceiling across their 488 nm stacks.</p>
<p>{link('Runs/20261212_191602_762289_10x_nsparc/10x_nsparc.nd2','Full five-point NSPARC ND2')} · {link('Runs/20261212_192213_249714_10x_ax/10x_ax.nd2','Full five-point AX ND2')} · {link('10x-native-channel-measurements.csv','Measurements for all 20 mark and wavelength combinations')} · {link('Surface-acquisition-job.zip','Download the rerunnable acquisition job')}</p>
<h2>Finding the Graffiti yellow surface</h2>
<p>At point 3, four of five brightfield image regions reached peak sharpness at <strong>Z 4304.92 µm</strong>. The fifth peaked one 4 µm step lower. The 25-image survey sampled 4268.98–4364.98 µm. Texture fell below half its peak at both ends. The strongest plane lay 60.22 µm below the last pre-fault reading.</p>
<figure><a href="Recovery-10x/P3-Fi3-focus-profile.png"><img src="Recovery-10x/P3-Fi3-focus-profile.png" alt="Three measured brightfield planes and the focus curves through Graffiti yellow"></a><figcaption>The same area of Graffiti yellow viewed through the slide. Image crops use a common display scale.</figcaption></figure>
<p>{link('Recovery-10x/P3-Fi3-withdraw-185916/Fi3-15.nd2','Open the focused color image in NIS')} · {link('Recovery-10x/P3-Fi3-withdraw-185916/','All 24 withdrawal images and stage readbacks')} · {link('Recovery-10x/P3-Fi3-at-recovery-Z.nd2','Starting brightfield image')}</p>
<!-- FINAL_SURFACE_RESULTS -->
<h2>Five-point brightfield overview</h2>
<p>The DS-Fi3 recorded five single-plane color images at 10×/0.45 NA. Each field is 2,880 × 2,048 pixels at 0.4335 µm per pixel. The new fields matched the locations of the five ink regions in the earlier 4× overview.</p>
<p>{results}</p><a href="10x-brightfield.png"><img src="10x-brightfield.png" alt="Five fresh 10× brightfield images"></a>
<h2>What stopped the first run</h2><p>At 18:39 local time Windows recorded an access violation in the NIS optical-configuration module (v6_gnr_optconf.dll). The last pre-fault readback was X 5468.9, Y 5014.4, Z 4365.14 µm at point 3. The encoder held within 0.02 µm of that Z in the retained post-fault samples. The logs show no Z sweep or physical-contact event at failure. On reopening, the stage read 4365.08 µm at the same XY and objective.</p>
<p>The corrected job uses the detector preset’s four-channel sequence and positive distances on both sides of the center in the Nikon Z setup. It saves XYZ before and after configuration and checks the measured positions and image planes in the ND2. Its first successful 10× test collected nine planes at 2 µm spacing from 4357 to 4373 µm. The 488 nm texture peaked at the lowest plane, which led to the brightfield survey above.</p>
<p>{link('Crash-and-recovery.txt','Crash evidence and recovery log')} · {link('Runs/20261212_185315_819341_10x_nsparc_pilot/10x_nsparc_pilot.nd2','First repaired four-channel stack')}</p>
<p>The installed 20× and 40× lenses have shorter working distances. Clearance for those objectives requires an on-site check with the full slide in place. The 60× oil lens was excluded from this run.</p>
<h2>Configuration screenshots</h2>{''.join(figs)}
<h2>Repeat the acquisition</h2><p>{link('Surface-acquisition-job.zip','Download the complete job')} · {link('Job/RUN-GUIDE.txt','Read the run guide')} · {link('Job/Run surface series.cmd','Open the supervised launcher')}</p></html>"""
extra=Path('work/latest-surface-results.html')
if extra.exists():
    html=html.replace('<!-- FINAL_SURFACE_RESULTS -->',extra.read_text(encoding='utf-8'))
def inline_preview(match):
    return f'src="{image_uri(match.group(1))}"'
def image_uri(filename):
    source=root/filename
    mime=mimetypes.guess_type(source.name)[0]
    data=b64encode(source.read_bytes()).decode('ascii')
    return f'data:{mime};base64,{data}'
html=re.sub(r'src="([^"]+)"',inline_preview,html)
viewer_path=root/'Raw-fluorescence.html'
viewer=viewer_path.read_text(encoding='utf8')
style=viewer.split('<style>',1)[1].split('</style>',1)[0]
controls=viewer[viewer.index('<p id="status"'):viewer.index('</main>')+len('</main>')]
native_scripts=viewer[viewer.index('<script type="application/json" id="raw-metadata">'):viewer.index('</body>')]
notify_height="""<script>
const viewerPanel=document.querySelector('#viewer');
function reportHeight(){
  if(!viewerPanel.hidden){
    parent.postMessage({type:'p3-fluorescence-height',height:Math.ceil(document.body.getBoundingClientRect().height)+2},'*');
  }
}
new ResizeObserver(reportHeight).observe(document.body);
new MutationObserver(reportHeight).observe(viewerPanel,{attributes:true,attributeFilter:['hidden']});
reportHeight();
</script>"""
embedded=f'''<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><base target="_blank">
<title>Four-channel fluorescence at Graffiti yellow</title><style>{style}
html,body{{margin:0;padding:0;max-width:none}}html{{overflow:hidden}}.links{{margin-bottom:.2rem}}</style></head>
<body>{controls}<figure id="load-fallback" hidden></figure>{native_scripts}{notify_height}</body></html>'''
poster=image_uri("Graffiti-yellow-four-channel-volume.png")
report_viewer=f'''<section id="fluorescence-volume" aria-labelledby="volume-heading">
<style>
#fluorescence-volume iframe{{display:block;width:100%;height:1px;border:0;visibility:hidden}}
#fluorescence-volume.viewer-live iframe{{visibility:visible}}
#fluorescence-volume .volume-poster{{margin:0}}
#fluorescence-volume.viewer-live .volume-poster{{display:none}}
@media print{{#fluorescence-volume iframe,#fluorescence-volume .volume-links{{display:none!important}}
#fluorescence-volume .volume-poster{{display:block!important;break-inside:avoid}}}}
</style>
<h2 id="volume-heading">Graffiti yellow in four fluorescence channels</h2>
<p>Drag to rotate the original 13-plane stack. Select any combination of channels or choose <b>Solo</b> to isolate one. The Z slider shows a single recorded plane.</p>
<script>
window.addEventListener('message',event=>{{
  const section=document.getElementById('fluorescence-volume');
  const frame=section.querySelector('iframe');
  if(!frame||event.source!==frame.contentWindow||event.data?.type!=='p3-fluorescence-height')return;
  const height=event.data.height;
  if(!Number.isFinite(height)||height<100||height>5000)return;
  frame.style.height=height+'px';
  section.classList.add('viewer-live');
}});
</script>
<iframe loading="eager" title="Rotatable four-channel fluorescence at Graffiti yellow" srcdoc="{escape(embedded,quote=True)}"></iframe>
<figure class="volume-poster"><img src="{poster}" alt="The 10× NSPARC fluorescence volume at point 3, combined and shown separately at 405, 488, 561 and 640 nm."></figure>
<p class="volume-links"><a href="Raw-fluorescence.html">Open the full-page fluorescence viewer</a></p></section>'''
html=html.replace('<!-- FOUR_CHANNEL_VIEWER -->',report_viewer)
html=html.replace('<!-- AXIAL_DROPOFF -->',dropoff_section())
(root/'Run-record.html').write_text(html,encoding='utf-8')
