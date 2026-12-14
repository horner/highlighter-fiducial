"""File-only generator and post-acquisition check for the bounded 10x Fi3 focus survey."""
from argparse import ArgumentParser
import csv
from pathlib import Path
import nd2

from brightfield_scout import DEFAULT_POINTS, ROOT, create_folder, guard, literal, load_points

CENTER, HALF, STEP = 4315, 44, 4
LEVELS = list(range(CENTER-HALF,CENTER+HALF+1,STEP))
REFERENCE = ROOT/"outputs/Surface-series/Runs/20261212_183551_808329_10x_light/10x_light.nd2"


def generate(out):
    doc,nodes,points=load_points(DEFAULT_POINTS)
    with nd2.ND2File(REFERENCE) as prior:
        if prior.metadata.channels[0].microscope.objectiveMagnification != 10:
            raise ValueError("The reference ND2 does not record the 10x objective.")
        prior_points=next(e for e in prior.experiment if e.type=="XYPosLoop").parameters.points
        if len(prior_points)!=len(points):
            raise ValueError("The camera reference has a different number of points.")
        for row,old in zip(points,prior_points):
            name,x,y,_=row
            if old.name!=name or abs(old.stagePositionUm.x-x)>.1 or abs(old.stagePositionUm.y-y)>.1:
                raise ValueError(f"Working XY not confirmed by prior Fi3 dataset at {name}.")
            if old.stagePositionUm.z<=max(LEVELS):
                raise ValueError(f"Requested upper Z exceeds the previously visited height at {name}.")
    folder=create_folder(out,"10x-Fi3-five-inks-4271-4359")
    for node in nodes:
        node.find("dZPosition").set("value",str(CENTER))
    doc.write(folder/"survey-points-at-4315.xml",encoding="utf-16",xml_declaration=True)
    target=folder/"10x-Fi3-five-inks-4271-4359.nd2"
    def quoted(name):
        return literal((folder/name).as_posix())
    def state(phase):
        return ['strcpy(message,"Calibrated position readback failed.");',
                'if(StgGetPos(&curX,&curY,&curZ)!=1) goto report;',
                f'sprintf(message,"{phase} | x_um=%.3f | y_um=%.3f | z_um=%.3f","curX,curY,curZ");',
                f'if(!WriteFile({quoted(phase+".txt")},message,2*strlen(message))) goto report;']
    def center_guard(phase):
        checks=['strcpy(message,"Start at a verified marked XY and Z=4315 um.");',
                "if(curZ<4314.75) goto report;","if(curZ>4315.25) goto report;"]
        for i,(_,x,y,_) in enumerate(points,1):
            miss=f"{phase}miss{i}"
            for condition in (f"curX<{x-1:.6f}",f"curX>{x+1:.6f}",
                              f"curY<{y-1:.6f}",f"curY>{y+1:.6f}"):
                checks.append(f"if({condition}) goto {miss};")
            checks.extend([f"goto {phase}xyok;",f"{miss}:"])
        checks.extend(["goto report;",f"{phase}xyok:","pfs=Stg_GetPFSStatus();",
                       'sprintf(message,"PFS returned %i; expected OFF (0,3,4,7).","pfs");'])
        checks.extend(f"if(pfs=={v}) goto {phase}pfsok;" for v in (0,3,4,7))
        checks.extend(["goto report;",f"{phase}pfsok:",";"])
        return checks
    dst=literal(target.as_posix())
    status=quoted("nis-status.txt")
    marker=quoted("started.txt")
    lines=["// 10x Fi3 only. Preparation and all preflight checks are non-moving.",
           "char message[1024];","char route[256];","char camera[256];","char lens[256];",
           "char name[256];","int slot;","int pfs;","double curX;","double curY;","double curZ;",
           f"if(ExistFile({dst}) || ExistFile({marker}) || ExistFile({status})) goto end;"]
    lines+=guard(10,"Before setup")+center_guard("setup")+state("before-setup")
    lines += [f'if(!WriteFile({marker},message,2*strlen(message))) goto end;',
              "ND_ResetMultipointExp();",'ND_SetMultipointExp(1,1,"","",0,0,0);']
    for name,x,y,_ in points:
        lines.append(f"ND_AppendMultipointPoint({x:.8f},{y:.8f},4315,{literal(name)});")
    lines+=['strcpy(message,"Five-point setup failed.");',"if(ND_MP_GetCount()!=5) goto report;"]
    for i,(name,*_) in enumerate(points):
        lines+= [f'ND_GetMultipointName(0,{i},name);',f'if(strcmp(name,{literal(name)})!=0) goto report;']
    lines += ['ND_SetZSeriesExp(2,44,0,44,4,23,0,1,"","","");',
              f'ND_DefineExperiment(0,1,1,0,1,{dst},"",-1,0,0,0);']
    lines += guard(10,"Before capture")+center_guard("capture")+state("before-capture")
    lines += ["ND_RunExperiment(0);"]+state("after-capture")+[
        'strcpy(message,"Returned from five-ink Fi3 Z survey. Verify every plane using the ND2 events.");',
        "report:",f"WriteFile({status},message,2*strlen(message));","SetCommandText(message);","end:",";"]
    filename=folder/"Fi3-five-ink-survey.mac"
    filename.write_text("\n".join(lines)+"\n",encoding="ascii")
    print(filename)
    return folder


def verify(folder):
    path=folder/"10x-Fi3-five-inks-4271-4359.nd2"
    _,_,points=load_points(folder/"survey-points-at-4315.xml")
    seen=set()
    evidence=[]
    with nd2.ND2File(path) as f:
        if (f.sizes.get("P"),f.sizes.get("Z"),f.sizes.get("S"))!=(5,23,3):
            raise ValueError(f"Unexpected dimensions {f.sizes}")
        if f.metadata.channels[0].microscope.objectiveMagnification!=10 or "ds-fi3" not in f.text_info.get("capturing","").lower():
            raise ValueError("Expected the 10x objective and Fi3 detector.")
        events={int(r["Index"]):r for r in f.events(orient="records") if str(r.get("Index","")).isdigit()}
        for i,index in enumerate(f.loop_indices):
            frame=f.read_frame(i)
            p,k=index["P"],index["Z"]
            if frame.ndim!=3 or frame.shape[-1]!=3 or (p,k) in seen: raise ValueError("Unexpected raw frame or duplicate index.")
            seen.add((p,k))
            row=events[i]; xyz=[float(row[f"{axis} Coord [µm]"]) for axis in "XYZ"]
            name,x,y,_=points[p]
            if max(abs(xyz[0]-x),abs(xyz[1]-y))>1 or abs(xyz[2]-LEVELS[k])>.35:
                raise ValueError(f"Stage coordinates outside tolerance for P{p+1}, Z{k+1}: {xyz}")
            evidence.append([p+1,name,k+1,LEVELS[k],*xyz])
    if len(seen)!=115: raise ValueError("Incomplete five-point focus survey.")
    with (folder/"verified-camera-positions.csv").open("w",newline="",encoding="utf-8") as stream:
        export=csv.writer(stream);export.writerow(["point","ink","z_index","target_z_um","x_um","y_um","measured_z_um"]);export.writerows(evidence)
    print("Verified 115 RGB frames and stage XYZ for each plane.")


if __name__=="__main__":
    cli=ArgumentParser(description=__doc__)
    cli.add_argument("--out",type=Path,default=ROOT/"outputs/Surface-series/Focus-surveys")
    cli.add_argument("--verify",type=Path)
    args=cli.parse_args()
    if args.verify:
        verify(args.verify)
    else:
        generate(args.out)
