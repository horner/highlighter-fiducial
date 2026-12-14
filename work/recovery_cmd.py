from pathlib import Path
from datetime import datetime
import sys,subprocess,time

root=Path(__file__).resolve().parent
dest=root/"recovery-macros"
dest.mkdir(exist_ok=True)
nis="C:/Program Files/NIS-Elements/nis_ar.exe"
def send(name,code):
    result=subprocess.run(["powershell.exe","-NoProfile","-Command",
        "$p=@(Get-Process nis_ar -ErrorAction SilentlyContinue | Where-Object {$_.MainWindowTitle -like 'NIS-Elements AR*' -and $_.MainWindowTitle -notlike '*Setup and Configuration*'}); if($p.Count -ne 1){exit 1}"],
        capture_output=True)
    if result.returncode: raise RuntimeError("Expected running Nikon workspace")
    key=datetime.now().strftime("%H%M%S_%f")+"_"+name
    marker=dest/(key+".txt")
    path=dest/(key+".mac")
    path.write_text(code.replace("$RESULT",marker.as_posix())+"\n",encoding="ascii")
    proc=subprocess.Popen([nis,"-mw",str(path)])
    deadline=time.monotonic()+180
    while time.monotonic()<deadline:
        if marker.exists() and marker.stat().st_size:
            print(marker.name,marker.read_bytes().decode("utf-16-le").encode("ascii","replace").decode(),flush=True)
            return
        if proc.poll() is not None:
            raise RuntimeError(f"No Nikon checkpoint for {path.name}, exit {proc.returncode}")
        time.sleep(.3)
    raise RuntimeError("No checkpoint yet; inspect NIS before any repeat")

status='''
double xx;
double yy;
double zz;
char scope[256];
char cam[256];
char route[256];
char message[1024];
int socket;
int acq;
int live;
int n;
socket=Stg_GetNosepiecePosition();
Stg_GetNosepieceObjectiveName(socket,scope,256);
GetCurrentCameraName(cam);
GetCurrentLightPathName(route,256);
StgGetPos(&xx,&yy,&zz);
acq=ND_IsInExperimentCapture();
live=Get_Info(INFO_LIVESTATUS);
n=ND_MP_GetCount();
sprintf(message,"XYZ %f %f %f; objective %s; camera %s; route %s; capturing %i; live %i; points %i","xx,yy,zz,scope,cam,route,acq,live,n");
WriteFile("$RESULT",message,2*strlen(message));
'''
if __name__=="__main__":send("readback",status)
