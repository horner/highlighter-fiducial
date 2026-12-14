"""Package the measured, registered 488 nm acquisition for this microscope."""
from pathlib import Path
from inspect import getsource
from textwrap import dedent
from reacquire_p3_488 import verify_probe

work = Path(__file__).resolve().parent
folder = Path((work/"extended-488/this-run.txt").read_text(encoding="utf8"))
job = folder.parents[1]/"Job"

code = '''"""Repeat the registered AX stack on the same P3 slide at the dry 10x objective.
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
TEMPLATE = OUT/"Runs"/"__RUN__"
HOME_Z = 4294
NIS = "C:/Program Files/NIS-Elements/nis_ar.exe"

class NativeGuardStop(RuntimeError):
    pass

'''
code += getsource(verify_probe)
code += '''

def run_macro(template, destination, name, skip_import=False):
    source = template.read_text(encoding="ascii")
    source = source.replace(TEMPLATE.as_posix(),destination.as_posix())
    if skip_import:
        source = "\\n".join(line for line in source.splitlines() if not line.startswith("RestoreOptConfEx("))
    macro = destination/(name+".mac")
    checkpoint = destination/(name+"-status.txt")
    assert checkpoint.as_posix() in source
    macro.write_text(source,encoding="ascii")
    process = subprocess.Popen([NIS, "-mw", str(macro)])
    deadline = time.monotonic()+900
    while time.monotonic()<deadline:
        if checkpoint.is_file() and checkpoint.stat().st_size:
            status=checkpoint.read_bytes().decode("utf-16-le").strip("\\x00\\ufeff")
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
        for label in __STACKS__:
            run_macro(TEMPLATE/(label+".mac"),dest,label)
    except NativeGuardStop:
        run_macro(restore_files[0],dest,restore_files[0].stem)
        raise
    run_macro(restore_files[0],dest,restore_files[0].stem)
    print("Completed. Raw ND2 files are in", dest)

if __name__ == "__main__":
    main()
'''
stacks=[f.stem for f in sorted(folder.glob("P3-488-Z*.nd2"),key=lambda f:f.stat().st_mtime_ns)
        if (folder/(f.stem+"-status.txt")).is_file()]
assert stacks and list(folder.glob("restore-*.mac"))
script=job/"Repeat-P3-488.py"
code=code.replace("__RUN__",folder.name).replace("__STACKS__",repr(stacks))
compile(code,str(script),"exec")
script.write_text(code,encoding="utf8")
(job/"Repeat-P3-488.cmd").write_text('@echo off\npython -B "%~dp0Repeat-P3-488.py"\npause\n',encoding="ascii")
