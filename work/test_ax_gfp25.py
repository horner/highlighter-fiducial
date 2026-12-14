from pathlib import Path
from recovery_cmd import send

out=Path("outputs/Surface-series").resolve()
target=(out/"Recovery-10x/P3-AX-gain25.nd2").as_posix()
preset=(out/"Configuration/AX-10x-GFP-gain25.xml").as_posix()
macro=f'''
char msg[256];
char route[256];
double x;
double y;
double z;
int rc;
strcpy(msg,"Stopped before capture");
if(ExistFile("{target}")) goto done;
if(GetCurrentObjMagnification()!=10) goto done;
if(ND_IsInExperimentCapture()) goto done;
if(Get_Info(INFO_LIVESTATUS)) goto done;
if(Stg_GetPFSStatus()!=3) goto done;
if(StgGetPos(&x,&y,&z)!=1) goto done;
if(abs(x-4723.69)>1) goto done;
if(abs(y-10823.65)>1) goto done;
if(abs(z-4315)>0.5) goto done;
ND_MP_MoveToIndex(2,1);
if(StgGetPos(&x,&y,&z)!=1) goto done;
if(abs(x-5468.9)>1) goto done;
if(abs(y-5014.4)>1) goto done;
if(abs(z-4315)>0.5) goto done;
StgMoveMainZ(4293,0);
RestoreOptConfEx("{preset}",2);
SelectOptConf("Nikon AX:Ink_20261212_AX_10x_GFP25");
Wait(0.5);
if(GetCurrentObjMagnification()!=10) goto done;
GetCurrentLightPathName(route,256);
if(strcmp(route,"AX")!=0) goto done;
if(StgGetPos(&x,&y,&z)!=1) goto done;
if(abs(x-5468.9)>1) goto done;
if(abs(y-5014.4)>1) goto done;
if(abs(z-4293)>0.5) goto done;
Capture();
ImageSaveAsEx(0,"{target}",14,0);
if(!ExistFile("{target}")) goto done;
sprintf(msg,"AX test saved at measured Z %f","z");
done:
WriteFile("$RESULT",msg,2*strlen(msg));
'''
send("test_new_ax_gain",macro)
