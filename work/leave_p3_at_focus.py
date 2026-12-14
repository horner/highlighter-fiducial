"""Leave the already verified 10x AX field on point 3 after the completed paired run."""
from pathlib import Path
from recovery_cmd import send

out=Path("outputs/Surface-series").resolve()
ax=sorted((out/"Runs").glob("*_10x_ax"))[-1]
if not (ax/"recorded-points.xml").is_file() or not (ax/"after-acquire.txt").is_file():
    raise RuntimeError("Full AX acquisition has not passed verification.")
send("return_to_verified_p3",'''
char msg[256];
char path[256];
char name[256];
double x;
double y;
double z;
strcpy(msg,"Post-run stage precheck failed");
if(GetCurrentObjMagnification()!=10) goto done;
GetCurrentLightPathName(path,256);
if(strcmp(path,"AX")!=0) goto done;
if(ND_IsInExperimentCapture()) goto done;
if(Get_Info(INFO_LIVESTATUS)) goto done;
if(StgGetPos(&x,&y,&z)!=1) goto done;
if(abs(x-4723.69)>1) goto done;
if(abs(y-10823.65)>1) goto done;
if(z<4269) goto done;
if(z>4364.5) goto done;
if(ND_MP_GetCount()!=5) goto done;
ND_GetMultipointName(0,2,name);
if(strcmp(name,"grafitti yellow")!=0) goto done;
ND_MP_MoveToIndex(2,1);
if(StgGetPos(&x,&y,&z)!=1) goto done;
if(abs(x-5468.9)>1) goto done;
if(abs(y-5014.4)>1) goto done;
if(abs(z-4294)>0.5) goto done;
sprintf(msg,"10x P3 final measured XYZ %f %f %f","x,y,z");
done:
WriteFile("$RESULT",msg,2*strlen(msg));
''')
