"""Generate a Nikon Fi3 through-focus macro offline, or derive five checked centers."""
import argparse
import csv
import json
import math
import shutil
import sys
import uuid
import xml.etree.ElementTree as ET
from collections import Counter
from datetime import datetime
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_POINTS = ROOT / "outputs/Surface-series/Job/10x-marks-initial-Z.xml"
OBJECTIVES = {10: "MRD70170", 20: "MRD70270", 40: "MRD70470", 60: "MRD71670"}
FI3_CAMERA = "DS-Fi3_Camera_Color_SN_111177"


def literal(value):
    if not value.isascii() or any(c in value for c in '"\r\n\\'):
        raise ValueError(f"Unsupported NIS macro string {value!r}")
    return '"' + value + '"'


def load_points(file):
    doc = ET.parse(file)
    root = doc.getroot().find("no_name")
    if root is None or root.find("bIncludeZ").get("value") != "true":
        raise ValueError("Provide a Nikon multipoint list with saved Z values.")
    nodes = [el for el in root if el.tag.startswith("Point")]
    if len(nodes) != 5 or [e.tag for e in nodes] != [f"Point{i:05d}" for i in range(5)]:
        raise ValueError("Expected the five numbered Nikon points in original order.")
    rows = []
    for node in nodes:
        def value(tag):
            return node.find(tag).attrib["value"]
        if value("bChecked") != "true":
            raise ValueError("All five input marks must be checked.")
        name = value("strName")
        literal(name)
        xyz = tuple(float(value(tag)) for tag in ("dXPosition","dYPosition","dZPosition"))
        if not name or not all(math.isfinite(n) for n in xyz):
            raise ValueError("A point name or saved XYZ is invalid.")
        rows.append((name,*xyz))
    if len(set(r[0] for r in rows)) != 5:
        raise ValueError("Some input marks have the same name.")
    return doc, nodes, rows


def create_folder(parent, suffix):
    folder = parent.resolve() / f"{datetime.now():%Y%m%d-%H%M%S}-{uuid.uuid4().hex[:8]}-{suffix}"
    folder.mkdir(parents=True,exist_ok=False)
    return folder


def guard(objective, status_label):
    # Nikon documents DR_OK = 1 for an initialized, calibrated XYZ readback.
    return [
        f'strcpy(message,"{status_label}: capture or live stream is active.");',
        "if(ND_IsInExperimentCapture() || Get_Info(INFO_LIVESTATUS)) goto report;",
        f'strcpy(message,"{status_label}: invalid or uninitialized stage readback.");',
        "if(StgGetPos(&curX,&curY,&curZ) != 1) goto report;",
        "slot=Stg_GetNosepiecePosition();",
        f'strcpy(message,"{status_label}: objective identification failed.");',
        "if(slot < 0) goto report;",
        'strcpy(lens,"");',
        "Stg_GetNosepieceObjectiveCode(slot,lens,256);",
        f'strcpy(message,"{status_label}: wrong objective.");',
        f"if(strcmp(lens,{literal(OBJECTIVES[objective])}) != 0 || GetCurrentObjMagnification() != {objective}) goto report;",
        "GetCurrentLightPathName(route,256);",
        "GetCurrentCameraName(camera);",
        f'strcpy(message,"{status_label}: select Fi3 light path and the mounted DS-Fi3 color camera.");',
        f'if(strcmp(route,"Fi3") != 0 || strcmp(camera,{literal(FI3_CAMERA)}) != 0) goto report;'
    ]


def generate(args):
    _, _, points = load_points(args.points)
    half,step = args.half_range,args.step
    if not all(math.isfinite(n) and n>0 for n in [half,step]):
        raise ValueError("Half-range and spacing must both be finite, positive micrometres.")
    ratio=half/step
    if not math.isfinite(ratio) or not math.isclose(ratio,round(ratio),rel_tol=0,abs_tol=1e-7) or round(ratio)<1:
        raise ValueError("Half-range must contain a whole number of steps on each side.")
    count=2*round(ratio)+1
    folder=create_folder(args.out,f"{args.objective}x-fi3-scout")
    target=folder/f"{args.objective}x-Fi3-through-focus.nd2"
    dst=literal(target.as_posix())
    status=literal((folder/"nis-status.txt").as_posix())
    lock=literal((folder/"started.txt").as_posix())
    lines=[
        "// Focus survey; generation never launches NIS or moves hardware.",
        "char message[512],route[256],camera[256],lens[256],name[256];",
        "int slot;",
        "double curX,curY,curZ;",
        f"if(ExistFile({dst}) || ExistFile({lock}) || ExistFile({status})) goto end;"
    ]+guard(args.objective,"Before setup")+[
        'strcpy(message,"Starting five-point Fi3 focus setup.");',
        f"if(!WriteFile({lock},message,2*strlen(message))) goto end;",
        "ND_ResetMultipointExp();", 'ND_SetMultipointExp(1,1,"","",0,0,0);'
    ]
    for name,x,y,z in points:
        lines.append(f"ND_AppendMultipointPoint({x:.8f},{y:.8f},{z:.8f},{literal(name)});")
    lines+=['strcpy(message,"Five-point setup could not be verified.");',
            "if(ND_MP_GetCount() != 5) goto report;"]
    for i,(name,*_) in enumerate(points):
        lines+= [f"ND_GetMultipointName(0,{i},name);",f"if(strcmp(name,{literal(name)}) != 0) goto report;"]
    # Both bounds of the Nikon symmetric-range cube are positive distances.
    lines+=[f'ND_SetZSeriesExp(2,{half:.8f},0,{half:.8f},{step:.8f},{count},0,1,"","","");',
            f'ND_DefineExperiment(0,1,1,0,1,{dst},"",-1,0,0,0);']
    lines+=guard(args.objective,"Before capture")+[
        f"if(ExistFile({dst})) goto end;",
        "ND_RunExperiment(0);",
        'strcpy(message,"NIS returned from the Fi3 survey. Inspect the complete ND2 and recorded Z coordinates.");',
        "report:",f"WriteFile({status},message,2*strlen(message));","SetCommandText(message);","end:",";"
    ]
    (folder/"Fi3-through-focus.mac").write_text("\n".join(lines)+"\n",encoding="ascii")
    shutil.copyfile(args.points,folder/"source-points.xml")
    (folder/"survey.json").write_text(json.dumps(dict(objective=args.objective,
        half_range_um=half,step_um=step,planes_per_point=count,number_of_points=5,
        camera=FI3_CAMERA,nd2=target.name),indent=2)+"\n",encoding="utf8")
    print(folder/"Fi3-through-focus.mac")
    return 0


def read_csv(path):
    with path.open(encoding="utf-8-sig",newline="") as stream:
        return list(csv.DictReader(stream))


def check_focus(row, profile, objective, xy):
    reasons=[]
    if float(row["objective_x"]) != objective:
        reasons.append("objective mismatch")
    if row["focus_status"] != "interior candidate" or not row["bracketed_candidate_z_um"]:
        reasons.append(row["focus_status"] or "missing bracketed focus result")
    if row["center_source"] != "prior ink patch" or row["prior_comparison"] != "prior texture match":
        reasons.append("original ink texture/location not verified")
    if reasons:
        return None, "; ".join(reasons)
    z=float(row["bracketed_candidate_z_um"])
    peak=int(row["peak_index_1based"])
    n=int(row["z_count"])
    ordered=sorted(profile,key=lambda r:int(r["z_index"]))
    if not math.isfinite(z) or n<3 or not 1<peak<n or len(ordered)!=n or [int(r["z_index"]) for r in ordered]!=list(range(1,n+1)):
        return None,"incomplete focus profile or missing interior index"
    if any(float(r["objective_x"])!=objective or r["center_source"]!="prior ink patch" for r in ordered):
        return None,"profile objective or region mismatch"
    zs=[float(r["z_um"]) for r in ordered]
    if not all(math.isfinite(v) for v in zs) or not (all(a<b for a,b in zip(zs,zs[1:])) or all(a>b for a,b in zip(zs,zs[1:]))):
        return None,"distinct monotonic measured Z positions not confirmed"
    if abs(z-zs[peak-1])>.011 or abs(z-float(row["peak_z_um"]))>.011:
        return None,"peak does not match the recorded Z plane"
    # Position lists are rounded by the Ti2 encoder (0.1 µm). Refuse using a
    # profile from a different physical field even if the label is the same.
    offsets=[math.hypot(float(r["stage_x_um"])-xy[0],float(r["stage_y_um"])-xy[1]) for r in ordered]
    if not all(math.isfinite(v) and v<=1.0 for v in offsets):
        return None,"survey stage XY differs from the input point by over 1 µm"
    return z,"validated interior plane"


def centers(args):
    doc,nodes,points=load_points(args.points)
    rows=read_csv(args.centers)
    profile_file=args.profiles
    if profile_file is None:
        suffix="-surface-centers.csv"
        if not args.centers.name.endswith(suffix):
            raise ValueError("Specify --profiles for a renamed focus summary.")
        profile_file=args.centers.with_name(args.centers.name[:-len(suffix)]+"-fi3-profiles.csv")
    profiles=read_csv(profile_file)
    grouped=Counter(int(r["point"]) for r in rows)
    if any(i not in range(1,6) for i in grouped):
        raise ValueError("Unexpected point ID in focus results.")
    folder=create_folder(args.out,f"{args.objective}x-focus-review")
    evidence=[]
    for idx,(node,(name,x,y,old_z)) in enumerate(zip(nodes,points),1):
        z=None
        if grouped[idx]!=1:
            reason=f"expected one summary, found {grouped[idx]}"
        else:
            row=next(r for r in rows if int(r["point"])==idx)
            lines=[r for r in profiles if int(r["point"])==idx and r["nd_point"]==row["nd_point"]]
            z,reason=check_focus(row,lines,args.objective,(x,y))
        if z is not None:
            node.find("dZPosition").set("value",f"{z:.8f}")
        evidence.append(dict(point=idx,mark=name,starting_z_um=old_z,validated_z_um=z,assessment=reason))
    with (folder/"focus-review.csv").open("w",encoding="utf-8-sig",newline="") as file:
        writer=csv.DictWriter(file,fieldnames=list(evidence[0]))
        writer.writeheader()
        writer.writerows(evidence)
    missing=[r for r in evidence if r["validated_z_um"] is None]
    print(folder/"focus-review.csv")
    for r in missing:
        print(f"P{r['point']} {r['mark']}: {r['assessment']}")
    if missing:
        return 2
    path=folder/"five-validated-surface-centers.xml"
    doc.write(path,encoding="utf-16",xml_declaration=True)
    print(path)
    return 0


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="command",required=True)
    prepare=sub.add_parser("generate",help="write a macro locally; run only after a live setup check")
    derive=sub.add_parser("centers",help="evaluate fi3_surface_focus output and write complete checked points")
    for parser in (prepare,derive):
        parser.add_argument("--objective",type=int,choices=tuple(OBJECTIVES),required=True)
        parser.add_argument("--points",type=Path,default=DEFAULT_POINTS,help="checked five-point Nikon XML for this objective")
        parser.add_argument("--out",type=Path,required=True,help="parent directory for a unique new run/review folder")
    prepare.add_argument("--half-range",type=float,required=True,help="confirmed travel on EACH side of each starting focus, µm")
    prepare.add_argument("--step",type=float,required=True,help="plane spacing in µm")
    derive.add_argument("--centers",type=Path,required=True,help="Fi3 surface-centers CSV")
    derive.add_argument("--profiles",type=Path,help="matching Fi3 profile CSV; inferred for standard names")
    args=p.parse_args()
    return generate(args) if args.command=="generate" else centers(args)


if __name__=="__main__":
    sys.exit(main())
