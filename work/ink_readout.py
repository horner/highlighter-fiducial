from pathlib import Path
import pandas as pd
root=Path('outputs')
d=pd.read_csv(root/'Fluorescence_measurements.csv').query("type == 'fluorescence'").copy()
d['band']=d['excitation_nm'].astype(int).astype(str)+' nm'
modes=d['mode'].unique()
def val(mode,p,nm):return d.query('mode == @mode and point_id == @p and excitation_nm == @nm').iloc[0]['ink_minus_blank_median']
def fmt(v):return str(int(v)) if v==int(v) else str(v)
def report():
 tabs=[]
 for mode in modes:
  a=d.loc[d['mode']==mode].pivot(index=['point_id','ink'],columns='band',values='ink_minus_blank_median')
  a.index=[f'P{i} · {n}' for i,n in a.index];a.index.name='Ink';a.columns.name=None
  tabs.append(f'<section><h2>{mode}</h2>'+a.to_html(float_format=fmt,border=0)+'</section>')
 obs=[f"BIC green gave the largest far-red response in both modes. Its ink patch measured {fmt(val('AX',1,640))} units above the local reference on AX and {fmt(val('NSPARC',1,640))} on NSPARC.",
      f"Both yellow highlighters responded in the green channel. Under 488 nm excitation, the AX measurement was {fmt(val('AX',2,488))} units for BIC yellow and {fmt(val('AX',3,488))} for Graffiti yellow. The Graffiti yellow field contained bright, uneven deposits.",
      f"Graffiti green gave {fmt(val('AX',4,488))} units on the AX green channel. Sharpie green formed a prominent band in the color image but had the weakest AX green response ({fmt(val('AX',5,488))} units)."]
 coverage=''
 cvpath=root/'Fi3-visible-color-coverage.csv'
 if cvpath.exists():
  cv=pd.read_csv(cvpath)
  entries=', '.join(f"P{int(row.point)} {row.contour_pct_of_eligible_disk:.1f}%" for row in cv.itertuples())
  coverage=f'<h2>Visible color coverage</h2><p>The marked-color contour covered the following fractions of the assessable disk in each brightfield field: {entries}. Overlapping fields may include neighboring marks of a similar color. The Sharpie field excludes the holder and its edge. The <a href="Fi3-visible-color-coverage.csv">coverage table</a> includes pixel counts and sensitivity to the color threshold.</p>'
 repeat=''
 rpt=root/'AX_repeat_check.csv'
 if rpt.exists():
  t=pd.read_csv(rpt).query("nis_channel == 'GFP'").set_index('ink')
  t=t[['ink_minus_blank_before_AU','ink_minus_blank_after_AU','change_AU']]
  t.columns=['Initial AX','Repeat AX','Change'];t.index.name='Ink'
  repeat='<h2>AX repeat after NSPARC</h2><p>The same green-channel ink and reference patches were remeasured using the AX settings. The repeat was 11.5–11.7 minutes later. Across all bands, the six point/channel pairs with a clear initial signal fell by 7.5–15.8% in the <a href="AX_repeat_check.csv">repeat measurements</a>. The criterion was an initial ink-minus-reference median of at least 20 AU and an ink 10th percentile above the reference 90th percentile. Changes can reflect fading, focus, registration or instrumental drift.</p>'+t.to_html(float_format=fmt,border=0)
 html="""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Ink fluorescence on hydroxyapatite</title>
<style>*{box-sizing:border-box}body{max-width:1140px;margin:auto;padding:40px 32px;background:#faf9f5;color:#172a32;font:16px/1.5 'Segoe UI',sans-serif}h1{font-size:40px;line-height:1.15;margin:0 0 12px}h2{font-size:22px;margin:22px 0 7px}p{margin:6px 0 14px}li{margin:5px 0}.grid{display:grid;grid-template-columns:1fr 1fr;gap:25px}th,td{border-bottom:1px solid #c7d1d0;padding:7px;text-align:right}th:first-child{text-align:left}thead{background:#e8eeeb}table{width:100%;border-collapse:collapse;font-variant-numeric:tabular-nums;font-size:14px}img{max-width:100%;height:auto}figure{margin:24px 0}a{color:#176177}footer{margin-top:26px;border-top:1px solid #a7bdba;padding-top:14px}@media(max-width:800px){.grid{grid-template-columns:1fr}body{padding:18px}}</style>
<main><h1>Ink fluorescence on hydroxyapatite</h1><p>Five labeled ink patches, measured at the middle plane of the AX and NSPARC stacks with the 4× objective.</p><h2>Patterns on this disk</h2><ul>"""+''.join(f'<li>{x}</li>' for x in obs)+"""</ul><h2>Fluorescence profiles</h2><p>Each value is the median intensity in an ink patch minus the median in a local, visually unmarked disk patch, in detector units. The columns identify the excitation wavelength. Compare inks within each column. Detector scales, passbands and acquisition settings differ between modes.</p><div class="grid">"""+''.join(tabs)+"""</div><figure><a href="Fluorescence_five_fields.png"><img src="Fluorescence_five_fields.png" alt="Five ink fields captured with AX and NSPARC at four matched excitation wavelengths"></a><figcaption>Magenta boxes enclose the measured ink. Cyan boxes enclose the local disk reference. Neighboring marks also appear in some fields.</figcaption></figure><h2>Sampling and interpretation</h2><p>Each region was selected in a color brightfield image and mapped into the confocal image from its recorded stage coordinates, axis directions, camera rotation and pixel size. Both regions measure approximately 219 × 219 µm (25 × 25 confocal pixels). An apparently unmarked region can include faint ink, substrate fluorescence or scattered light. The detailed table gives the middle 80% of each region’s intensity distribution.</p><p>AX recorded four fluorescence channels in two excitation groups plus transmitted light. NSPARC recorded four fluorescence channels in confocal-sum (CF) mode with four line integrations and 2 µs dwell. The final AX and NSPARC runs used 0.2% indicated laser power at 488 nm and 1.0% at 405, 561 and 640 nm. All measured ink patches were free of digital upper clipping at the middle plane. The NSPARC TRITC patch medians matched their respective references in all five fields. Both final stacks span three planes 8 µm apart at 512 × 512 pixels (8.676 µm/pixel). These observations describe one marked location per ink on this disk. Identifying unknown samples would require independently marked test samples.</p>"""+coverage+repeat+"""<footer><a href="Ink_fluorescence_profiles.csv">Profile table</a> · <a href="Fluorescence_measurements.csv">Detailed measurements</a> · <a href="Fi3-visible-ink-regions.png">Brightfield region locations</a> · <a href="fluorescence_acquisition_metadata.json">Acquisition metadata</a></footer></main></html>"""
 (root/'Ink_readout.html').write_text(html,encoding='utf8')
report()
