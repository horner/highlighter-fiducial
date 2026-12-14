from pathlib import Path
import os
import subprocess
import sys
import time

WORK = Path(__file__).resolve().parent
OUT = WORK.parent / "outputs"
NIS = Path("C:/Program Files/NIS-Elements/nis_ar.exe")

def run(code):
    subprocess.run([str(NIS), "-cw", code], check=False)

def status():
    dest = WORK / f"state-{time.time_ns()}.txt"
    run('char cam[256], fmt[1024], pt[256], obj[256], oc[256], mic[256], result[4096];'
        'GetCurrentCameraName(cam); CameraFormatGet(2,fmt); GetSelectedOptConf(obj,oc,mic,256);'
        'ND_GetMultipointName(0,0,pt);'
        'sprintf(result,"camera=%s format=%s objOC=%s cameraOC=%s microscopeOC=%s points=%d first=%s acquiring=%d",'
        'cam,fmt,obj,oc,mic,ND_MP_GetCount(),pt,ND_IsInExperimentCapture());'
        f'WriteFile("{dest.as_posix()}",result,strlen(result));')
    if dest.exists():
        print(dest.read_bytes().replace(b'\x00',b'').decode(errors='replace'))
    else:
        raise RuntimeError("NIS did not write its state readback")

if __name__ == "__main__":
    if sys.argv[1:] == ["status"]:
        status()
    else:
        run(sys.argv[1])
