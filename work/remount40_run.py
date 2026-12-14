from pathlib import Path
from datetime import datetime
from sys import argv
import subprocess, time, re
import xml.etree.ElementTree as ET

base=Path(__file__).resolve().parent
out=base.parent/"outputs"/"Surface-series"/"Runs"
pointer=base/"remount-40"/"current.txt"
pointer.parent.mkdir(exist_ok=True)
if argv[1]=="reference":
    run=out/(datetime.now().strftime("%Y%m%d_%H%M%S_%f")+"_remounted_40x")
    run.mkdir(exist_ok=False);pointer.write_text(str(run))
else:
    run=Path(pointer.read_text())
def path(name):return (run/name).as_posix()
def send(label,body):
    dest=run/(label+".mac")
    marker=run/(label+"-status.txt")
    assert not dest.exists() and not marker.exists()
    data=body.replace("$RESULT",marker.as_posix())
    dest.write_text(data,encoding="ascii")
    check=subprocess.run(["powershell.exe","-NoProfile","-Command","$p=@(Get-Process nis_ar -ErrorAction SilentlyContinue | Where-Object {$_.MainWindowTitle -like 'NIS-Elements AR*' -and $_.MainWindowTitle -notlike '*Setup and Configuration*'}); if($p.Count -ne 1){exit 1}"])
    if check.returncode:raise RuntimeError("One open NIS microscope session is required")
    proc=subprocess.Popen(["C:/Program Files/NIS-Elements/nis_ar.exe","-mw",str(dest)])
    for i in range(3600):
        if marker.exists() and marker.stat().st_size:
            result=marker.read_bytes().decode("utf-16-le").strip("\x00\ufeff");print(result,flush=True)
            if not result.startswith("OK"): raise RuntimeError(result)
            return
        if proc.poll() is not None:raise RuntimeError("No checkpoint after native macro exit")
        time.sleep(.25)
    raise RuntimeError("Inspect acquisition status before any further submissions")
decl="""
char msg[1024];char route[256];char camera[256];char camoc[256];char micoc[256];char objoc[256];char lens[256];
double x;double y;double z;double zz;double low;double high;double home;double top;double bottom;double step;
char device[512];char before[1024];char after[1024];int typ;int count;int defined;int shutter;int pfs;int ol;int live;
"""
done='\ndone:\nWriteFile("$RESULT",msg,2*strlen(msg));\n'
def guard(condition):
    desc=condition.replace('"',"'").replace("&","")[:160]
    return f'strcpy(msg,"Stopped at {desc}");\nif({condition}) goto done;\n'
def common(route="Fi3",idle=True):
    body=guard("ND_IsInExperimentCapture()!=0")+guard("GetCurrentObjMagnification()!=40")
    body+='ol=Stg_GetNosepiecePosition();Stg_GetNosepieceObjectiveName(ol,lens,256);\n'
    body+=guard("StgGetPos(&x,&y,&z)!=1")+guard("StgGetPosZ(&zz,0)!=1")+guard("abs(z-zz)>0.20")+guard("abs(x-6137.8)>0.5")+guard("abs(y-4845)>0.5")
    body+='GetCurrentLightPathName(route,256);GetCurrentCameraName(camera);\n'
    body+=guard(f'strcmp(route,"{route}")!=0')
    body+=guard('strcmp(camera,"DS-Fi3_Camera_Color_SN_111177")!=0' if route=="Fi3" else 'strcmp(camera,"Nikon_Confocal_Ax")!=0')
    if idle:body+=guard("Get_Info(INFO_LIVESTATUS)!=0")
    return body
print(run,flush=True)
if argv[1]=="reference":
    label="01-brightfield-reference"
    capture=path(label+".nd2")
    code=decl+common(idle=False)+guard("abs(z-2079.04)>0.20")
    code+='''
pfs=Stg_GetPFSStatus();live=Get_Info(INFO_LIVESTATUS);StgZ_GetLimits(&low,&high);GetSelectedOptConf(objoc,camoc,micoc,256);
sprintf(msg,"XYZ %f %f %f; live=%i PFS=%i; drive limits %f %f; optical camera=[%s] microscope=[%s] lens=[%s]","x,y,z,live,pfs,low,high,camoc,micoc,lens");
''' + f'WriteFile("{path("initial-state.txt")}",msg,2*strlen(msg));\n'
    code+=f'''ND_GetZSeriesExp(&typ,&top,&home,&bottom,&step,&count,&defined,&shutter,device,before,after);
sprintf(msg,"type %i top %f home %f bottom %f step %f count %i defined %i device %s","typ,top,home,bottom,step,count,defined,device");WriteFile("{path("original-z-setup.txt")}",msg,2*strlen(msg));
'''
    code+=guard(f'ExistFile("{capture}")')+"if(live) Freeze();\n"+common()+guard("abs(z-2079.04)>0.20")
    code+=f'Capture();\nImageSaveAsEx(0,"{capture}",14,0);\n'+guard(f'!ExistFile("{capture}")')
    code+=common()+guard("abs(z-2079.04)>0.2")+'sprintf(msg,"OK fixed brightfield at %f %f %f","x,y,z");\n'
    send(label,code+done)
elif argv[1] in ("probe-NSPARC","probe-AX"):
    mode=argv[1].replace("probe-","")
    old,new={"NSPARC":("Fi3","AX NSPARC"),"AX":("AX NSPARC","AX")}[mode]
    scope=out.parent
    xml=(scope/"Job/bundle/ink_NSPARC_final488.xml" if mode=="NSPARC" else
         out/"20261212_225926_101108_10x_P3_extended488"/"AX-488-only.xml")
    opt=ET.parse(xml).find(".//Opt0")
    assert all(opt.find(k).get("value")=="false" for k in ("UseZ","UseObjective"))
    name=opt.find("Name").get("value")
    label=mode+"-stationary"; target=path(label+".nd2")
    present=(len(argv)>2 and argv[2]=="inpath")
    code=decl+common(new if present else old)+guard("Stg_GetPFSStatus()!=3")+guard("abs(z-2079.04)>0.22")+guard(f'ExistFile("{target}")')
    code+='Stg_SetShutterStateEx("DIA LED",0);\n'+guard('Stg_GetShutterStateEx("DIA LED")!=0')
    if not present:code+=f'SelectLightPath("{new}");\nWait(1);\n'+common(new)+guard("abs(z-2079.04)>0.22")
    code+=f'SelectOptConf("{name}");\nWait(0.3);\n'+common(new)+guard("abs(z-2079.04)>0.22")
    code+='GetSelectedOptConf(objoc,camoc,micoc,256);\n'+guard(f'strcmp(camoc,"{name}")!=0')
    code+=f'Capture();\nImageSaveAsEx(0,"{target}",14,0);\n'+guard(f'!ExistFile("{target}")')+common(new)
    code+='sprintf(msg,"OK stationary native check at XYZ %f %f %f","x,y,z");\n'
    send(label+("-inpath" if present else ""),code+done)
elif argv[1]=="light":
    label="02-transmitted-light-reference"; capture=path(label+".nd2")
    code=decl+common()+guard("abs(z-2079.04)>0.2")+guard("Stg_GetPFSStatus()!=3")+guard(f'ExistFile("{capture}")')
    code+='Stg_SetShutterStateEx("DIA LED",1);\n'+guard('Stg_GetShutterStateEx("DIA LED")!=1')+'LiveNoMsgLoop();\nWait(2.5);\nFreeze();\n'
    code+=common()+guard("abs(z-2079.04)>0.2")+'Stg_SetShutterStateEx("DIA LED",1);\n'+guard('Stg_GetShutterStateEx("DIA LED")!=1')
    code+=f'Capture();\nImageSaveAsEx(0,"{capture}",14,0);\n'+guard(f'!ExistFile("{capture}")')+'strcpy(msg,"OK stationary transmitted-light capture");\n'
    send(label,code+done)
elif argv[1]=="stack":
    mode=argv[2];low,high,spacing=map(float,argv[3:6])
    if not (1900<=low<high<=2078.60 and 0.25<=spacing<=4 and abs((high-low)/spacing-round((high-low)/spacing))<1e-6):
        raise ValueError("Range outside remounted field limits or uneven step")
    route={"Fi3":"Fi3","NSPARC":"AX NSPARC","AX":"AX"}[mode]
    label=f"{mode}-Z{low:g}-{high:g}-by{spacing:g}"+("-fixed" if len(argv)>6 and argv[6]=="fixed" else "")
    target=path(label+".nd2")
    if mode=="Fi3":
        assert (run/"02-transmitted-light-reference-status.txt").read_text(encoding="utf-16-le").startswith("OK")
    else:
        assert (run/(mode+"-probe-verified.txt")).exists()
    initial_readback_limit=2079.4 if mode=="AX" else 2079.18
    code=decl+common(route)+guard("Stg_GetPFSStatus()!=3")+guard(f"z>{initial_readback_limit}")+guard("z<1900")+guard(f'ExistFile("{target}")')
    code+='StgZ_GetLimits(&low,&high);\n'+guard(f"low>{low}")+guard(f"high<{high}")
    if mode=="AX":
        code+=guard("z<2062.3")+'StgMoveMainZ(2062.5,0);\n'+common(route)+guard("abs(z-2062.5)>0.2")
    if mode=="Fi3": code+='Stg_SetShutterStateEx("DIA LED",1);\n'+guard('Stg_GetShutterStateEx("DIA LED")!=1')
    code+=f'ND_SetZSeriesExp(0,{high},0,{low},{spacing},0,0,0,"Ti2 ZDrive","","");\nND_DefineExperiment(0,0,1,0,1,"{target}","",-1,0,0,0);\n'
    code+='ND_GetZSeriesExp(&typ,&top,&home,&bottom,&step,&count,&defined,&shutter,device,before,after);\n'
    code+=guard("typ!=0")+guard(f"abs(top-{high})>0.04")+guard(f"abs(bottom-{low})>0.04")+guard(f"abs(step-{spacing})>0.01")+guard('strcmp(device,"Ti2 ZDrive")!=0')
    code+=common(route)+guard("Stg_GetPFSStatus()!=3")+guard("z>2079.18")
    code+=f'sprintf(msg,"Single fixed field; configured %f to %f step %f at XY %f %f","bottom,top,step,x,y");\nWriteFile("{path(label+"-settings.txt")}",msg,2*strlen(msg));\n'
    code+='ND_RunExperiment(0);\n'+guard(f'!ExistFile("{target}")')+common(route)+'sprintf(msg,"OK saved; final XYZ %f %f %f","x,y,z");\n'
    send(label,code+done)
elif argv[1]=="finish":
    focus=float(argv[2])
    if not 2018.45<=focus<=2078.5:raise ValueError("Focus must lie inside the observed range")
    code=decl+common("Fi3")+guard("Stg_GetPFSStatus()!=3")+guard("z>2079.40")+guard("z<2062.25")
    code+=f'StgMoveMainZ({focus},0);\n'+common("Fi3")+guard(f"abs(z-{focus})>0.20")
    code+='Stg_SetShutterStateEx("DIA LED",1);\n'+guard('Stg_GetShutterStateEx("DIA LED")!=1')+'LiveNoMsgLoop();\n'
    code+=common("Fi3",idle=False)+guard("Get_Info(INFO_LIVESTATUS)!=1")+guard(f"abs(z-{focus})>0.2")
    code+='sprintf(msg,"OK 40x Fi3 live brightfield; final XYZ %f %f %f","x,y,z");\n'
    send("finish-field",code+done)
