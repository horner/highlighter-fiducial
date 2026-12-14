"""Prepare and run a dry 10x centered five-ink brightfield survey."""
from pathlib import Path
from datetime import datetime
import subprocess
from shutil import copyfile
from brightfield_scout import load_points

area=Path("outputs/Surface-series/Focus-surveys").resolve()
folder=area/("Fi3-"+datetime.now().strftime("%H%M%S%f"))
folder.mkdir()
template=area/"20261212-190754-3b879275-10x-Fi3-five-inks-4271-4359/survey-points-at-4315.xml"
copyfile(template,folder/"survey-points-at-4315.xml")
_,_,pts=load_points(template)
def path(name):return (folder/name).as_posix()
def log(name):return f'WriteFile("{path(name)}",msg,2*strlen(msg));'
def guard():
    return ['mag=GetCurrentObjMagnification();','if(mag!=10) goto done;',
            'rc=ND_IsInExperimentCapture();','if(rc!=0) goto done;',
            'rc=Get_Info(INFO_LIVESTATUS);','if(rc!=0) goto done;',
            'GetCurrentLightPathName(route,256);','if(strcmp(route,"Fi3")!=0) goto done;',
            'GetCurrentCameraName(cam);','if(strcmp(cam,"DS-Fi3_Camera_Color_SN_111177")!=0) goto done;',
            'rc=StgGetPos(&x,&y,&z);','if(rc!=1) goto done;',
            'if(x<5467.9) goto done;','if(x>5469.9) goto done;',
            'if(y<5013.4) goto done;','if(y>5015.4) goto done;',
            'if(z<4314.75) goto done;','if(z>4315.25) goto done;',
            'pfs=Stg_GetPFSStatus();','if(pfs!=3) goto done;']
lines=['char msg[256];','char cam[256];','char route[256];','char name[256];',
       'double x;','double y;','double z;','double mag;','int pfs;','int rc;',
       'strcpy(msg,"Preflight");',log("entered.txt")]+guard()+[
       'sprintf(msg,"Five ink setup at XYZ %f %f %f; PFS state %i","x,y,z,pfs");',log("before-setup.txt"),
       'ND_ResetMultipointExp();','ND_SetMultipointExp(1,1,"","",0,0,0);']
for name,x,y,z in pts:
    lines+=[f'ND_AppendMultipointPoint({x:.6f},{y:.6f},{z:.4f},"{name}");']
lines+=['strcpy(msg,"Checking loaded points");','rc=ND_MP_GetCount();','if(rc!=5) goto done;']
for i,(name,*_) in enumerate(pts):
    lines+=[f'ND_GetMultipointName(0,{i},name);',f'if(strcmp(name,"{name}")!=0) goto done;']
lines+=['ND_SetZSeriesExp(2,44,0,44,4,23,0,1,"","","");',
        f'ND_DefineExperiment(0,1,1,0,1,"{path("10x-Fi3-five-inks-4271-4359.nd2")}","",-1,0,0,0);',
        'strcpy(msg,"Ready for second preflight");',log("settings.txt")]+guard()+[
        'sprintf(msg,"Capture starts at XYZ %f %f %f; PFS state %i","x,y,z,pfs");',log("before-capture.txt"),
        'ND_RunExperiment(0);','strcpy(msg,"Returned from five-ink Fi3 acquisition");',log("after-capture.txt"),
        'done:',log("nis-status.txt")]
macro=folder/"five-ink-Fi3.mac"
macro.write_text("\n".join(lines)+"\n",encoding="ascii")
print(folder,flush=True)
subprocess.run(["C:/Program Files/NIS-Elements/nis_ar.exe","-mw",str(macro)])
print((folder/"nis-status.txt").read_text(encoding="utf-16-le") if (folder/"nis-status.txt").exists() else "No final checkpoint",flush=True)
