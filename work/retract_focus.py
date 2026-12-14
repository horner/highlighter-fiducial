"""One fixed-field 10x survey on the Fi3, in the verified Ti2 retraction direction."""
from pathlib import Path
from datetime import datetime
import subprocess
import sys

from recovery_cmd import send

out = Path(__file__).resolve().parents[1] / "outputs/Surface-series/Recovery-10x"
def capture():
    folder=out/("P3-Fi3-withdraw-"+datetime.now().strftime("%H%M%S"))
    folder.mkdir(exist_ok=False)
    lines=['char msg[512];','char route[256];','double x;','double y;','double z;',
           'double start;','double target;','int j;',
           'strcpy(msg,"Readback, route, idle or P3 check failed.");',
           'GetCurrentLightPathName(route,256);',
           'if(strcmp(route,"Fi3")!=0 || GetCurrentObjMagnification()!=10) goto done;',
           'if(ND_IsInExperimentCapture() || Get_Info(INFO_LIVESTATUS)) goto done;',
           'if(StgGetPos(&x,&y,&z)!=1 || StgGetPosZ(&start,0)!=1) goto done;',
           'if(abs(x-5468.90)>1 || abs(y-5014.40)>1 || abs(start-4365.14)>1) goto done;',
           'if(abs(z-start)>0.5) goto done;']
    # Start is read from the main focus sensor. There is no XY, nosepiece, autofocus or return command.
    for index in range(1,25):
        target_file=(folder/f"Fi3-{index:02d}.nd2").as_posix()
        record=(folder/f"Fi3-{index:02d}-readback.txt").as_posix()
        lines += [f'target=start-{index*4};',
                  'if(StgGetPosZ(&z,0)!=1 || target>=z-1) goto done;',
                  'if(GetCurrentObjMagnification()!=10) goto done;',
                  'StgMoveMainZ(target,0);',
                  'Wait(0.15);',
                  'if(StgGetPos(&x,&y,&z)!=1) goto done;',
                  'if(abs(z-target)>0.5 || abs(x-5468.90)>1 || abs(y-5014.40)>1) goto done;',
                  f'if(ExistFile("{target_file}")) goto done;',
                  'sprintf(msg,"measured XYZ %f %f %f","x,y,z");',
                  f'if(!WriteFile("{record}",msg,2*strlen(msg))) goto done;',
                  'Capture();',f'ImageSaveAsEx(0,"{target_file}",14,0);',
                  f'if(!ExistFile("{target_file}")) goto done;']
    lines += ['strcpy(msg,"Completed 24 withdrawal-only planes at fixed XY.");',
              'done:', 'WriteFile("$RESULT",msg,2*strlen(msg));']
    print(folder,flush=True)
    send("fixed_Fi3_withdraw","\n".join(lines))

if __name__=="__main__":capture()
