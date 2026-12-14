"""Run and record a stationary, single-field Nikon 488 nm experiment on this mount."""
import argparse
from datetime import datetime
import json
import re
from pathlib import Path
import subprocess
import time
import xml.etree.ElementTree as ET

import cv2
import nd2
import numpy as np

WORK=Path(__file__).resolve().parent
OUT=WORK.parent/"outputs"/"Surface-series"
ACTIVE=WORK/"extended-488"/"this-run.txt"
NIS="C:/Program Files/NIS-Elements/nis_ar.exe"
ORIGINAL="Nikon AX:Ink_20261212_AX_10x_GFP15"
HOME_Z=4294.0
HIGH=4372.0  # one micron inside this field's highest prior measured plane


def new_run():
    ts=datetime.now().strftime("%Y%m%d_%H%M%S_%f")
    folder=OUT/"Runs"/(ts+"_10x_P3_extended488")
    folder.mkdir(exist_ok=False)
    original=ET.parse(OUT/"Job/bundle/AX-10x-GFP-gain15.xml")
    opt=original.find(".//Opt0")
    name="Nikon AX:P3_488only_"+ts
    assert opt.find("Name").get("value")==ORIGINAL
    assert all(opt.find(k).get("value")=="false" for k in ("UseObjective","UseZ"))
    opt.find("Name").set("value",name)
    item=opt.find(".//PropertiesQuality/Configuration")
    cfg=json.loads(item.get("value"));d=cfg["sDetector"]
    assert d["sName"]==["GFP","RFP","DAPI","Cy5"] and d["dGain"][0]==15 and d["dLaserPower"][0]==0.2
    d["bEnabled"]=[1,0,0,0];d["bLaserEnabled"]=[1,0,0,0];cfg["TDDetector"]["bEnabled"]=False
    item.set("value",json.dumps(cfg,separators=(",",":")))
    for registry in [opt.find(".//CameraSettingList/Nikon_Confocal_Ax/Metadata"),opt.find("CameraLiteMetadata0"),opt.find("Camera0LiteMetadata0")]:
        registry.find("Key").set("value","MV=0,TA=0,CH=1")
        registry.find("ChannelCount").set("value","1")
        ch=registry.find("Channels")
        assert ch[0].find("Name").get("value")=="GFP"
        for child in list(ch)[1:]:ch.remove(child)
    original.write(folder/"AX-488-only.xml",encoding="utf-16",xml_declaration=True)
    (folder/"plan.json").write_text(json.dumps({"preset":name,"originalPreset":ORIGINAL,
            "originalZ":4293.96,"point":3,"stageXY":[5468.9,5014.4],"objective":"10x dry",
            "upperBoundUm":HIGH,"wavelengthNm":488,"gainPct":15,"laserPct":0.2},indent=2))
    ACTIVE.parent.mkdir(exist_ok=True)
    ACTIVE.write_text(str(folder),encoding="utf8")
    return folder


def invoke(folder,label,lines):
    macro=folder/(label+".mac");result=folder/(label+"-status.txt")
    if result.exists() or macro.exists():raise FileExistsError(macro)
    numbered=[]
    raw=[]
    for line in lines.splitlines():
        match=re.fullmatch(r"if\((.+)\) goto done;",line)
        if match and " || " in match[1]:
            raw.extend("if("+cond+") goto done;" for cond in match[1].split(" || "))
        else:
            raw.append(line)
    for i,line in enumerate(raw,1):
        if line.startswith("if(") and "goto done;" in line:
            numbered.append(f'strcpy(msg,"Stopped at guard {i} in {label}");')
        numbered.append(line)
    script="\n".join(numbered).replace("$RESULT",result.as_posix())
    macro.write_text(script,encoding="ascii")
    # -mw submits the macro to the already-open NIS-Elements instance.
    status=subprocess.run(["powershell.exe","-NoProfile","-Command",
        "$p=@(Get-Process nis_ar -ErrorAction SilentlyContinue | Where-Object {$_.MainWindowTitle -like 'NIS-Elements AR*' -and $_.MainWindowTitle -notlike '*Setup and Configuration*'}); if($p.Count -ne 1){exit 1}"])
    if status.returncode:raise RuntimeError("A single open NIS microscope session is required.")
    proc=subprocess.Popen([NIS,"-mw",str(macro)])
    deadline=time.monotonic()+600
    while time.monotonic()<deadline:
        if result.is_file() and result.stat().st_size:
            message=result.read_bytes().decode("utf-16-le").strip("\x00\ufeff")
            print(message,flush=True)
            if not message.startswith("OK"):raise RuntimeError(message)
            return
        if proc.poll() is not None:raise RuntimeError(f"NIS returned without checkpoint: {macro.name}")
        time.sleep(.35)
    raise RuntimeError("Acquisition has not reached a saved checkpoint; inspect current NIS state before further commands.")


DECL="""
char msg[600];
char name[256];
char route[256];
char obj[256];
char oc[256];
char mic[256];
char device[1024];
char before[1024];
char after[1024];
double x;double y;double z;double mainZ;double lo;double hi;
double top;double bottom;double home;double step;
int type;int count;int defined;int shutter;
"""
CHECK="""
strcpy(msg,"Stopped: P3 instrument preflight");
if(ND_IsInExperimentCapture() || Get_Info(INFO_LIVESTATUS)) goto done;
if(GetCurrentObjMagnification()!=10 || Stg_GetPFSStatus()!=3) goto done;
GetCurrentLightPathName(route,256);
if(strcmp(route,"AX")!=0) goto done;
if(ND_MP_GetCount()!=5) goto done;
ND_GetMultipointName(0,2,name);
if(strcmp(name,"grafitti yellow")!=0) goto done;
if(StgGetPos(&x,&y,&z)!=1 || StgGetPosZ(&mainZ,0)!=1) goto done;
if(abs(x-5468.90)>1 || abs(y-5014.40)>1 || abs(z-mainZ)>0.5) goto done;
"""
DONE='\ndone:\nWriteFile("$RESULT",msg,2*strlen(msg));\n'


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


def main():
    p=argparse.ArgumentParser()
    p.add_argument("action",choices=["probe","stack","restore"])
    p.add_argument("--low",type=int);p.add_argument("--high",type=int);p.add_argument("--step",type=int,default=2)
    a=p.parse_args()
    f=new_run() if a.action=="probe" else Path(ACTIVE.read_text(encoding="utf8"))
    print(f,flush=True)
    name=json.loads((f/"plan.json").read_text())["preset"]
    if a.action=="probe":
        target=(f/"P3-registration-488.nd2")
        invoke(f,"01-stationary-probe",DECL+CHECK+f"""
if(abs(z-{HOME_Z})>0.5) goto done;
GetSelectedOptConf(obj,oc,mic,256);
if(strcmp(oc,"{ORIGINAL}")!=0) goto done;
if(ExistFile("{target.as_posix()}")) goto done;
RestoreOptConfEx("{(f/'AX-488-only.xml').as_posix()}",2);
SelectOptConf("{name}");
Wait(0.4);
"""+CHECK+f"""
GetSelectedOptConf(obj,oc,mic,256);
if(strcmp(oc,"{name}")!=0 || abs(z-{HOME_Z})>0.5) goto done;
Capture();
ImageSaveAsEx(0,"{target.as_posix()}",14,0);
if(!ExistFile("{target.as_posix()}")) goto done;
strcpy(msg,"OK stationary capture saved");
"""+DONE)
        verify_probe(target)
    elif a.action=="stack":
        assert (f/"probe-verified.json").is_file()
        assert a.low is not None and a.high is not None and 0<a.low<a.high<=HIGH
        assert 1<=a.step<=50 and (a.high-a.low)%a.step==0
        label=f"P3-488-Z{a.low}-{a.high}-step{a.step}"
        target=f/(label+".nd2"); check=f/(label+"-configured.txt")
        invoke(f,label,DECL+CHECK+f"""
GetSelectedOptConf(obj,oc,mic,256);
if(strcmp(oc,"{name}")!=0) goto done;
if(z<0 || z>{HIGH+0.5}) goto done;
StgZ_GetLimits(&lo,&hi);
if(lo>{a.low} || hi<{a.high}) goto done;
if(ExistFile("{target.as_posix()}")) goto done;
ND_SetZSeriesExp(0,{a.high},0,{a.low},{a.step},0,0,1,"Ti2 ZDrive","","");
ND_DefineExperiment(0,0,1,0,1,"{target.as_posix()}","",-1,0,0,0);
ND_GetZSeriesExp(&type,&top,&home,&bottom,&step,&count,&defined,&shutter,device,before,after);
sprintf(msg,"configured mode=%i top=%f bottom=%f step=%f device=%s","type,top,bottom,step,device");
WriteFile("{check.as_posix()}",msg,2*strlen(msg));
if(type!=0 || abs(top-{a.high})>0.25 || abs(bottom-{a.low})>0.25 || abs(step-{a.step})>0.01) goto done;
if(strcmp(device,"Ti2 ZDrive")!=0) goto done;
"""+CHECK+f"""
ND_RunExperiment(0);
if(!ExistFile("{target.as_posix()}")) goto done;
if(StgGetPos(&x,&y,&z)!=1) goto done;
sprintf(msg,"OK saved; final XYZ %f %f %f","x,y,z");
"""+DONE)
    else:
        invoke(f,"restore-"+datetime.now().strftime("%H%M%S"),DECL+CHECK+f"""
GetSelectedOptConf(obj,oc,mic,256);
if(strcmp(oc,"{name}")!=0)
{{
if(strcmp(oc,"{ORIGINAL}")!=0) goto done;
}}
if(z<0 || z>{HIGH+0.5}) goto done;
if(abs(z-{HOME_Z})>0.25) StgMoveMainZ({HOME_Z},0);
SelectOptConf("{ORIGINAL}");
Wait(0.3);
"""+CHECK+f"""
GetSelectedOptConf(obj,oc,mic,256);
if(strcmp(oc,"{ORIGINAL}")!=0 || abs(z-{HOME_Z})>0.5) goto done;
sprintf(msg,"OK P3 idle; original AX preset; XYZ %f %f %f","x,y,z");
"""+DONE)

if __name__=="__main__":main()
