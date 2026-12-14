"""Repeat the registered AX stack on the same P3 slide at the dry 10x objective.
Start with the five saved points loaded, point 3 at Ti2 Z 4294, AX gain15 selected,
and the microscope idle. A successful run restores the original preset and Z.
The archived 488-only preset must still be installed in this NIS profile.
"""
from datetime import datetime
from pathlib import Path
import json
import subprocess
import time
import cv2
import nd2
import numpy as np

OUT = Path(__file__).resolve().parents[1]
TEMPLATE = OUT/"Runs"/"20261212_225926_101108_10x_P3_extended488"
HOME_Z = 4294
NIS = "C:/Program Files/NIS-Elements/nis_ar.exe"

class NativeGuardStop(RuntimeError):
    pass

def verify_probe(path):
    with nd2.ND2File(path) as f:
        channels=f.metadata.channels
        assert len(channels)==1 and channels[0].channel.excitationLambdaNm==488 and channels[0].channel.name=="GFP"
        assert f.sizes["Y"]==f.sizes["X"]==512 and channels[0].microscope.objectiveMagnification==10
        assert abs(f.voxel_size().x-3.4363226353)<1e-4
        event=next(e for e in f.events() if "Index" in e)
        assert abs(event["Z Coord [µm]"]-HOME_Z)<.5
        assert abs(event["GFP - Laser Power [%]"]-.2)<.01 and abs(event["GFP - Gain [%]"]-15)<.11
        image=f.read_frame(0).reshape(512,512).astype("float32")
        cap=f.text_info.get("capturing","")
        assert "Detector mode: Multi-Channel" in cap
    archive=OUT/"Runs/20261212_192213_249714_10x_ax/10x_ax.nd2"
    with nd2.ND2File(archive) as f:
        ci=next(i for i,c in enumerate(f.metadata.channels) if c.channel.name=="GFP")
        seq=next(i for i,ix in enumerate(f.loop_indices) if ix["P"]==2 and ix["Z"]==6)
        ref=f.read_frame(seq)[ci].astype("float32")
    def texture(frame):
        smooth=cv2.GaussianBlur(np.sqrt(frame),(0,0),1.3)
        return smooth-cv2.GaussianBlur(smooth,(0,0),7)
    a,b=texture(ref),texture(image)
    r=float(np.corrcoef(a.ravel(),b.ravel())[0,1])
    offset,_=cv2.phaseCorrelate(a.copy(),b.copy())
    print(f"Probe texture correlation {r:.4f}, shift {offset}",flush=True)
    if r<.6 or max(map(abs,offset))>4:raise RuntimeError("Fresh P3 texture no longer matches archived field.")
    (path.parent/"probe-verified.json").write_text(json.dumps({"singleChannel":"GFP 488","xyShiftPixels":list(offset),
        "correlation":r,"meanInk":float(image[128:384,208:304].mean()),"meanBackground":float(image[128:384,32:128].mean())},indent=2))


def run_macro(template, destination, name, skip_import=False):
    source = template.read_text(encoding="ascii")
    source = source.replace(TEMPLATE.as_posix(),destination.as_posix())
    if skip_import:
        source = "\n".join(line for line in source.splitlines() if not line.startswith("RestoreOptConfEx("))
    macro = destination/(name+".mac")
    checkpoint = destination/(name+"-status.txt")
    assert checkpoint.as_posix() in source
    macro.write_text(source,encoding="ascii")
    process = subprocess.Popen([NIS, "-mw", str(macro)])
    deadline = time.monotonic()+900
    while time.monotonic()<deadline:
        if checkpoint.is_file() and checkpoint.stat().st_size:
            status=checkpoint.read_bytes().decode("utf-16-le").strip("\x00\ufeff")
            print(status,flush=True)
            if not status.startswith("OK"):
                raise NativeGuardStop(status+"; inspect Nikon and this run folder.")
            return
        if process.poll() is not None:
            raise RuntimeError("No native completion checkpoint; inspect Nikon before repeating.")
        time.sleep(.5)
    raise RuntimeError("No native completion checkpoint; inspect Nikon before repeating.")


def main():
    process_check = "$p=@(Get-Process nis_ar -ErrorAction SilentlyContinue | Where-Object {$_.MainWindowTitle -like 'NIS-Elements AR*' -and $_.MainWindowTitle -notlike '*Setup and Configuration*'}); if($p.Count -ne 1){exit 1}"
    subprocess.run(["powershell.exe","-NoProfile","-Command",process_check],check=True)
    restore_files=list(TEMPLATE.glob("restore-*.mac"))
    assert len(restore_files)==1 and (TEMPLATE/"probe-verified.json").is_file()
    dest=OUT/"Runs"/(datetime.now().strftime("%Y%m%d_%H%M%S_%f")+"_10x_P3_repeat488")
    dest.mkdir(exist_ok=False)
    print("Saving new data in", dest, flush=True)
    run_macro(TEMPLATE/"01-stationary-probe.mac",dest,"01-stationary-probe",skip_import=True)
    try:
        verify_probe(dest/"P3-registration-488.nd2")
    except Exception:
        run_macro(restore_files[0],dest,restore_files[0].stem)
        raise
    try:
        for label in ['P3-488-Z4052-4372-step2', 'P3-488-Z2052-4052-step25', 'P3-488-Z2162-2262-step2']:
            run_macro(TEMPLATE/(label+".mac"),dest,label)
    except NativeGuardStop:
        run_macro(restore_files[0],dest,restore_files[0].stem)
        raise
    run_macro(restore_files[0],dest,restore_files[0].stem)
    print("Completed. Raw ND2 files are in", dest)

if __name__ == "__main__":
    main()
