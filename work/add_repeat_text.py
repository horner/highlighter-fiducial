from pathlib import Path
p=Path('work/ink_readout.py');s=p.read_text(encoding='utf8')
s=s.replace('Changes can reflect fading, focus, registration or instrumental drift.','The repeat was 11.5–11.7 minutes later. Across all bands, the six point/channel pairs with a clear initial signal fell by 7.5–15.8% in the <a href="AX_repeat_check.csv">repeat measurements</a>. The criterion was an initial ink-minus-reference median of at least 20 AU and an ink 10th percentile above the reference 90th percentile. Changes can reflect fading, focus, registration or instrumental drift.')
p.write_text(s,encoding='utf8')
