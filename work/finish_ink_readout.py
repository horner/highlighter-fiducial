from pathlib import Path
p=Path('work/ink_readout.py');s=p.read_text(encoding='utf8')
s=s.replace('NSPARC recorded four fluorescence channels in confocal-sum (CF) mode.', 'NSPARC recorded four fluorescence channels in confocal-sum (CF) mode with four line integrations and 2 µs dwell. The final AX and NSPARC runs used 0.2% indicated laser power at 488 nm and 1.0% at 405, 561 and 640 nm. All measured ink patches were free of digital upper clipping at the middle plane. The NSPARC TRITC patch medians matched their respective references in all five fields.')
p.write_text(s,encoding='utf8')
