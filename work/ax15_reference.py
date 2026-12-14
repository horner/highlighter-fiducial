"""Test the already imported AX preset at the verified P3 bright-ink focal plane."""
from pathlib import Path
from recovery_cmd import send

target=(Path('outputs/Surface-series/Recovery-10x/P3-AX-gain15.nd2').resolve()).as_posix()
send("P3_ax15_reference",f'''
char msg[256];
char route[256];
char mark[256];
double x;
double y;
double z;
strcpy(msg,"AX 15 test preflight");
if(ExistFile("{target}")) goto done;
if(GetCurrentObjMagnification()!=10) goto done;
if(ND_IsInExperimentCapture()) goto done;
if(Get_Info(INFO_LIVESTATUS)) goto done;
if(Stg_GetPFSStatus()!=3) goto done;
if(StgGetPos(&x,&y,&z)!=1) goto done;
if(abs(x-4723.69)>1) goto done;
if(abs(y-10823.65)>1) goto done;
if(z<4270) goto done;
if(z>4364.5) goto done;
if(ND_MP_GetCount()!=5) goto done;
ND_GetMultipointName(0,2,mark);
if(strcmp(mark,"grafitti yellow")!=0) goto done;
ND_MP_MoveToIndex(2,1);
if(StgGetPos(&x,&y,&z)!=1) goto done;
if(abs(x-5468.9)>1) goto done;
if(abs(y-5014.4)>1) goto done;
if(abs(z-4294)>0.5) goto done;
StgMoveMainZ(4293,0);
SelectOptConf("Nikon AX:Ink_20261212_AX_10x_GFP15");
Wait(0.5);
if(GetCurrentObjMagnification()!=10) goto done;
GetCurrentLightPathName(route,256);
if(strcmp(route,"AX")!=0) goto done;
if(StgGetPos(&x,&y,&z)!=1) goto done;
if(abs(z-4293)>0.5) goto done;
Capture();
ImageSaveAsEx(0,"{target}",14,0);
if(!ExistFile("{target}")) goto done;
sprintf(msg,"Captured AX gain test at %f %f %f","x,y,z");
done:
WriteFile("$RESULT",msg,2*strlen(msg));
''')
