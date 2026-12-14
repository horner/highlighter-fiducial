"""Repeat one saved 40x acquisition at this field on the same physical mount.

In NIS select the original 40x light path and optical preset for the desired
stack, stop Live, and leave the same field selected. The Fi3 exposure used was
30 ms, manual. Use --run-on-same-mount only after confirming the recorded upper
Z is clear on this physical mount and objective. With no such flag, print
the acquisition settings only.
"""
import argparse
from datetime import datetime
from pathlib import Path
import re
import subprocess
import time


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode",choices=["Fi3","NSPARC","AX"])
    parser.add_argument("--run-on-same-mount",action="store_true")
    args=parser.parse_args()
    here=Path(__file__).resolve().parent
    candidates=[p for p in here.glob(args.mode+"-Z*.mac")
                if p.with_suffix(".nd2").is_file() and p.with_name(p.stem+"-status.txt").is_file()
                and p.with_name(p.stem+"-status.txt").read_bytes().decode("utf-16-le").startswith("OK")]
    if len(candidates)!=1:
        raise RuntimeError("Expected one completed acquisition for the selected mode.")
    template=candidates[0]; text=template.read_text(encoding="ascii")
    bounds=re.search(r'ND_SetZSeriesExp\(0,([^,]+),0,([^,]+),([^,]+),',text)
    if bounds is None or float(bounds[1])>2078.60: raise ValueError("Unexpected Z configuration.")
    print(f"{args.mode} at 40x, X 6137.8, Y 4845.0 µm. Z {bounds[2]}–{bounds[1]} µm in {bounds[3]} µm steps.")
    if not args.run_on_same_mount:
        print("Preview only. To acquire on this exact mount, add --run-on-same-mount.");return
    current="$p=@(Get-Process nis_ar -ErrorAction SilentlyContinue | Where-Object {$_.MainWindowTitle -like 'NIS-Elements AR*' -and $_.MainWindowTitle -notlike '*Setup and Configuration*'}); if($p.Count -ne 1){exit 1}"
    subprocess.run(["powershell.exe","-NoProfile","-Command",current],check=True)
    dest=here.parents[0]/(datetime.now().strftime("%Y%m%d_%H%M%S_%f")+f"_40x_repeat_{args.mode}")
    dest.mkdir(exist_ok=False)
    keys={'NSPARC':'Nikon AX NSPARC:Ink_20261212_NSPARC_Final488','AX':'Nikon AX:P3_488only_20261212_225926_101108'}
    if args.mode in keys:
        check='GetSelectedOptConf(objoc,camoc,micoc,256);\nstrcpy(msg,"Stopped: select the recorded optical preset");\n'
        check+=f'if(strcmp(camoc,"{keys[args.mode]}")!=0) goto done;\n'
        text=text.replace("StgZ_GetLimits",check+"StgZ_GetLimits",1)
    text=text.replace(here.as_posix(),dest.as_posix())
    macro=dest/template.name;macro.write_text(text,encoding="ascii")
    print("Saving in",dest,flush=True)
    marker=dest/(template.stem+"-status.txt")
    runner=subprocess.Popen(["C:/Program Files/NIS-Elements/nis_ar.exe","-mw",str(macro)])
    deadline=time.monotonic()+1200
    while time.monotonic()<deadline:
        if marker.exists() and marker.stat().st_size:
            msg=marker.read_bytes().decode("utf-16-le").strip("\ufeff\x00")
            if not msg.startswith("OK"):raise RuntimeError(msg)
            print(msg);return
        if runner.poll() is not None:break
        time.sleep(.5)
    raise RuntimeError("NIS has not confirmed a saved stack. Inspect its status before repeating.")

if __name__=="__main__":
    main()
