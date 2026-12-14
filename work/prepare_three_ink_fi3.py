"""Prepare a 10x Fi3 P1/P2/P5 survey on disk; this generator never contacts NIS."""
import json
from pathlib import Path

import nd2
from brightfield_scout import DEFAULT_POINTS, ROOT, create_folder, load_points


def prepare():
    _,_,points=load_points(DEFAULT_POINTS)
    chosen=[points[i] for i in (0,1,4)]
    previous=ROOT/"outputs/Surface-series/Runs/20261212_183551_808329_10x_light/10x_light.nd2"
    with nd2.ND2File(previous) as f:
        saved=next(e for e in f.experiment if e.type=="XYPosLoop").parameters.points
        assert f.metadata.channels[0].microscope.objectiveMagnification==10
        for idx,(name,x,y,_) in zip((0,1,4),chosen):
            prior=saved[idx]
            assert prior.name==name and abs(prior.stagePositionUm.x-x)<.1 and abs(prior.stagePositionUm.y-y)<.1
            assert prior.stagePositionUm.z>4364
    folder=create_folder(ROOT/"outputs/Surface-series/Focus-surveys","10x-Fi3-P1-P2-P5-4356-4364")
    def path(name):
        return (folder/name).as_posix()
    def log(name):
        return f'WriteFile("{path(name)}",msg,2*strlen(msg));'
    def guard():
        return ['strcpy(msg,"Expected 10x objective, idle scanner and Live off.");',
                "mag=GetCurrentObjMagnification();","if(mag!=10) goto done;",
                "rc=ND_IsInExperimentCapture();","if(rc!=0) goto done;",
                "rc=Get_Info(INFO_LIVESTATUS);","if(rc!=0) goto done;",
                'strcpy(msg,"Expected Fi3 DS-Fi3 color light path.");',
                "GetCurrentLightPathName(route,256);",'if(strcmp(route,"Fi3")!=0) goto done;',
                "GetCurrentCameraName(cam);",'if(strcmp(cam,"DS-Fi3_Camera_Color_SN_111177")!=0) goto done;',
                'strcpy(msg,"Expected calibrated readback at point 3.");',
                "rc=StgGetPos(&x,&y,&z);","if(rc!=1) goto done;",
                "if(x<5467.9) goto done;","if(x>5469.9) goto done;",
                "if(y<5013.4) goto done;","if(y>5015.4) goto done;",
                'sprintf(msg,"Start Z %f; expected 4293 or 4315 um.","z");',
                "ok=0;","delta=abs(z-4293);","if(delta<=0.6) ok=1;",
                "delta=abs(z-4315);","if(delta<=0.35) ok=1;","if(ok!=1) goto done;",
                "pfs=Stg_GetPFSStatus();",'sprintf(msg,"PFS %i; expected 3.","pfs");',
                "if(pfs!=3) goto done;"]
    target="10x-Fi3-P1-P2-P5-4356-4364.nd2"
    lines=['char msg[512];','char cam[256];','char route[256];','char name[256];',
           'double x;','double y;','double z;','double mag;','double delta;',
           'int pfs;','int rc;','int ok;',
           'strcpy(msg,"Destination already exists or macro already submitted.");',
           f'if(ExistFile("{path(target)}")) goto done;',f'if(ExistFile("{path("entered.txt")}")) goto done;',
           'strcpy(msg,"Entered three-ink survey.");',log("entered.txt")]
    lines+=guard()+['sprintf(msg,"Setup at XYZ %f %f %f; PFS %i","x,y,z,pfs");',
                    log("before-setup.txt"),"ND_ResetMultipointExp();",
                    'ND_SetMultipointExp(1,1,"","",0,0,0);']
    for name,x,y,_ in chosen:
        lines.append(f'ND_AppendMultipointPoint({x:.6f},{y:.6f},4360.0000,"{name}");')
    lines+=['strcpy(msg,"Expected three checked marks.");',"rc=ND_MP_GetCount();","if(rc!=3) goto done;"]
    for i,(name,*_) in enumerate(chosen):
        lines += [f"ND_GetMultipointName(0,{i},name);",f'if(strcmp(name,"{name}")!=0) goto done;']
    lines+=['ND_SetZSeriesExp(2,4,0,4,1,9,0,1,"","","");',
            f'ND_DefineExperiment(0,1,1,0,1,"{path(target)}","",-1,0,0,0);',
            'strcpy(msg,"Three positions with 4356-4364 um relative surface scan configured.");',log("settings.txt")]
    lines+=guard()+['sprintf(msg,"Capture starts at XYZ %f %f %f; PFS %i","x,y,z,pfs");',
                    log("before-capture.txt"),"ND_RunExperiment(0);",
                    'strcpy(msg,"Returned from 10x Fi3 three-ink survey.");',log("after-capture.txt"),
                    "done:",log("nis-status.txt")]
    out=folder/"Fi3-P1-P2-P5-nine-planes.mac";out.write_text("\n".join(lines)+"\n",encoding="ascii")
    (folder/"survey.json").write_text(json.dumps({"indices":[1,2,5],"names":[p[0] for p in chosen],
        "xy_um":[p[1:3] for p in chosen],"z_um":list(range(4356,4365)),"nd2":target},indent=2)+"\n")
    print(out)


if __name__=="__main__":
    prepare()
