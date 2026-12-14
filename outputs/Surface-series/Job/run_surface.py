"""Supervised five-point surface acquisition with the Nikon NIS-Elements macro engine."""
from argparse import ArgumentParser
from datetime import datetime
from pathlib import Path
from shutil import copyfile
import json
import csv
import math
import subprocess
import sys
import xml.etree.ElementTree as ET

HERE = Path(__file__).resolve().parent
NIS = Path("C:/Program Files/NIS-Elements/nis_ar.exe")
LIGHT_PATHS = {"light": "Fi3", "nsparc": "AX NSPARC", "ax": "AX"}
MAGNIFICATIONS = (10, 20, 40)


def literal(value):
    value = str(value)
    if any(c in value for c in ('"', '\n', '\r', '\\')) or not value.isascii():
        raise ValueError("Choose an ASCII pathname or point name without quotation marks or backslashes.")
    return '"' + value + '"'


def checkpoint_declarations():
    return ["double chkX;","double chkY;","double chkZ;","double chkMag;",
            "int chkSlot;","int chkPosRC;","int chkLensRC;",
            "char chkLens[256];","char chkRoute[256];","char chkLine[1024];"]


def checkpoint(path, phase, objective=None, route=None):
    """Read fitted lens, active path and calibrated XYZ without requesting any motion."""
    lines = ["chkPosRC=StgGetPos(&chkX,&chkY,&chkZ);",
             "chkSlot=Stg_GetNosepiecePosition();",
             'strcpy(chkLens,"");','strcpy(chkRoute,"");',
             "chkLensRC=Stg_GetNosepieceObjectiveName(chkSlot,chkLens,256);",
             "chkMag=GetCurrentObjMagnification();","GetCurrentLightPathName(chkRoute,256);",
             f'sprintf(chkLine,"phase={phase} | x_um=%.5f | y_um=%.5f | z_um=%.5f | objective_x=%.3f | '
             'slot=%i | lens=%s | path=%s | xyz_status=%i | lens_status=%i",'
             '"chkX,chkY,chkZ,chkMag,chkSlot,chkLens,chkRoute,chkPosRC,chkLensRC");',
             f"if(!WriteFile({path},chkLine,2*strlen(chkLine))) goto halted;"]
    if objective is not None:
        lines.extend(["if(chkPosRC != 1) goto halted;","if(chkLensRC != 1) goto halted;",
                      f"if(chkMag != {objective}) goto halted;",
                      f"if(strcmp(chkRoute,{literal(route)}) != 0) goto halted;"])
    return lines


def prepare_readback(folder):
    folder=folder.resolve()/datetime.now().strftime("Readback_%Y%m%d_%H%M%S_%f")
    folder.mkdir(parents=True,exist_ok=False)
    result=literal((folder/"instrument.txt").as_posix())
    lines=checkpoint_declarations()+[f"if(ExistFile({result})) goto halted;"]
    lines+=checkpoint(result,"read-only")
    lines+=["halted:",";"]
    macro=folder/"Read-instrument.mac"
    macro.write_text("\n".join(lines)+"\n",encoding="ascii")
    print(macro)


def require_open_nis():
    command = ("$main = @(Get-Process -Name nis_ar -ErrorAction SilentlyContinue | "
               "Where-Object { $_.Responding -and $_.MainWindowHandle -ne 0 -and "
               "$_.MainWindowTitle -like 'NIS-Elements AR*' -and "
               "$_.MainWindowTitle -notlike '*Setup and Configuration*' -and "
               "$_.Path -eq 'C:\\Program Files\\NIS-Elements\\nis_ar.exe' }); "
               "if ($main.Count -eq 1) {exit 0}; exit 1")
    check = subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",command],
                           capture_output=True,check=False)
    if check.returncode:
        raise RuntimeError("A single responding NIS-Elements AR workspace was not found. "
                           "Open and check NIS on the workstation. No microscope command was sent.")


def load_points(path):
    root = ET.parse(path).getroot().find("no_name")
    if root is None or root.find("bIncludeZ").get("value") != "true":
        raise ValueError("The point-list XML must have Include Z enabled.")
    points = []
    for elem in root:
        if not elem.tag.startswith("Point"):
            continue
        def get(tag):
            return elem.find(tag).attrib["value"]
        if get("bChecked") != "true":
            raise ValueError("All five ink positions must be checked.")
        name = get("strName")
        literal(name)
        coords = tuple(float(get(tag)) for tag in ("dXPosition", "dYPosition", "dZPosition"))
        if not all(math.isfinite(value) for value in coords):
            raise ValueError(f"Invalid XYZ at {name}")
        points.append((name, *coords))
    if len(points) != 5 or len({p[0] for p in points}) != 5:
        raise ValueError("Expected five uniquely named, checked points.")
    return points


def make_acquisition_macro(args, folder, target, points):
    mode = args.mode
    stack = mode != "light"
    use_xy = not args.pilot
    result = literal((folder / "nis-status.txt").as_posix())
    prefix = checkpoint_declarations()+["// The launcher supplies a unique destination for every invocation.",
              "char route[256];", "char point[256];", "char message[512];",
              "double mag;", "int count;",
              f"if(ExistFile({result})) goto end;",
              'strcpy(message,"NIS has a running acquisition or live stream.");',
              "if(ND_IsInExperimentCapture()) goto report;",
              "if(Get_Info(INFO_LIVESTATUS)) goto report;",
              "mag = GetCurrentObjMagnification();",
              'sprintf(message,"Objective mismatch. NIS reports %f x.","mag");',
              f"if(mag != {args.objective}) goto report;",
              "GetCurrentLightPathName(route,256);",
              'sprintf(message,"Light-path mismatch. NIS reports %s.","route");',
              f"if(strcmp(route,{literal(LIGHT_PATHS[mode])}) != 0) goto report;",
              'strcpy(message,"Target ND2 file already exists.");',
              f"if(ExistFile({literal(target.as_posix())})) goto report;"]
    def log(phase):
        return checkpoint(literal((folder/f"{phase}.txt").as_posix()),phase,args.objective,LIGHT_PATHS[mode])
    prefix += log("before-config")
    if args.pilot:
        name,x,y,z=points[2]
        tol_z=max(2.0,args.half_range or 0)
        prefix+=['strcpy(message,"Pilot is not centered on the verified point 3 XYZ.");',
                 f"if(chkX<{x-1:.6f} || chkX>{x+1:.6f}) goto report;",
                 f"if(chkY<{y-1:.6f} || chkY>{y+1:.6f}) goto report;",
                 f"if(chkZ<{z-tol_z:.6f} || chkZ>{z+tol_z:.6f}) goto report;"]
    if use_xy:
        if args.points:
            prefix += ["ND_ResetMultipointExp();", 'ND_SetMultipointExp(1,1,"","",0,0,0);']
            prefix += [f"ND_AppendMultipointPoint({x:.6f},{y:.6f},{z:.6f},{literal(name)});"
                       for name, x, y, z in points]
        prefix += ["count = ND_MP_GetCount();",
                   'sprintf(message,"Expected five live points. NIS reports %i.","count");',
                   "if(count != 5) goto report;"]
        for i, (name, *_xyz) in enumerate(points):
            prefix += [f"ND_GetMultipointName(0,{i},point);",
                       f'sprintf(message,"Point {i+1} mismatch. NIS reports %s.","point");',
                       f"if(strcmp(point,{literal(name)}) != 0) goto report;"]
    if stack:
        planes=round(2*args.half_range/args.step)+1
        prefix += log("before-z-setup")
        prefix += [f'ND_SetZSeriesExp(2,{args.half_range:.8f},0,{args.half_range:.8f},'
                   f'{args.step:.8f},{planes},0,1,"","","");']
        prefix += log("after-z-setup")
    prefix += log("before-define")
    prefix.extend([f"ND_DefineExperiment(0,{int(use_xy)},{int(stack)},0,1,{literal(target.as_posix())},"
                   '"",-1,0,0,0);'])
    prefix += log("after-config")
    if args.action in ("write","run"):
        prefix += log("before-acquire")+["ND_RunExperiment(0);"]+log("after-acquire")
        prefix.append('strcpy(message,"NIS returned from acquisition. Check the saved ND2.");')
    else:
        prefix.append('strcpy(message,"Configured. Inspect ND Acquisition before running.");')
    prefix.extend(["goto report;","halted:",'strcpy(message,"Instrument readback or durable checkpoint failed.");',
                   "report:", f"WriteFile({result},message,2*strlen(message));",
                   "SetCommandText(message);", "end:", ";"])
    return "\n".join(prefix) + "\n"


def inspect_file(path, args, points):
    import nd2
    with nd2.ND2File(path) as f:
        errors = []
        sizes = f.sizes
        count = 1 if args.pilot else 5
        stack = args.mode != "light"
        z = round(2 * args.half_range / args.step) + 1 if stack else 1
        for key, expected in (("P", count), ("Z", z), ("T", 1)):
            if sizes.get(key, 1) != expected:
                errors.append(f"{key} expected {expected}, found {sizes.get(key, 1)}")
        if stack and abs(f.voxel_size().z - args.step) > max(.011, args.step * .02):
            errors.append(f"Z spacing {f.voxel_size().z:g} differs from requested {args.step:g} um")
        channels = f.metadata.channels
        if abs(channels[0].microscope.objectiveMagnification - args.objective) > .05:
            errors.append("Objective in ND2 differs from request")
        if stack:
            wavelengths = {round(c.channel.excitationLambdaNm or 0) for c in channels}
            if not {405, 488, 561, 640}.issubset(wavelengths):
                errors.append(f"Excitation lines recorded: {sorted(wavelengths)}")
        capture = f.text_info.get("capturing", "").lower()
        signature = {"light": "ds-fi3", "nsparc": "nsparc mode: cf", "ax": "detector mode: multi-channel"}[args.mode]
        if signature not in capture:
            errors.append(f"Missing hardware mode in ND2: {signature}")
        recorded=[]
        if not args.pilot:
            xy = next((e for e in f.experiment if e.type == "XYPosLoop"), None)
            if xy is None or not xy.parameters.isSettingZ:
                errors.append("Five-position acquisition did not record per-point Z.")
            else:
                for p, desired in zip(xy.parameters.points, points):
                    recorded.append((p.name,*p.stagePositionUm))
                    if p.name != desired[0]:
                        errors.append(f"Unexpected point name {p.name}")
                    if args.points:
                        actual = p.stagePositionUm
                        if max(abs(v - w) for v,w in zip((actual.x,actual.y,actual.z),desired[1:])) > .11:
                            errors.append(f"Stored XYZ differs from working list for {p.name}")
        # NIS can repeat the nominal first-plane Z in FrameMetadata for an
        # entire position. Per-frame stage readings are in the ND2 event table.
        indices=list(f.loop_indices)
        records={int(event["Index"]):event for event in f.events(orient="records")
                 if isinstance(event.get("Index"),(int,float)) or str(event.get("Index","")).isdigit()}
        measured_z={}
        with (path.parent/"frame-positions.csv").open("w",encoding="utf-8",newline="") as stream:
            rows=csv.writer(stream)
            rows.writerow(["frame","point","z_index","x_um","y_um","z_um","relative_z_um"])
            for i,index in enumerate(indices):
                f.read_frame(i)
                event=records.get(i,{})
                point=index.get("P",0)
                z_index=index.get("Z",0)
                coords=[event.get(f"{axis} Coord [µm]") for axis in "XYZ"]
                rows.writerow([i,3 if args.pilot else point+1,z_index,*coords,event.get("Z-Series")])
                if coords[2] is not None and math.isfinite(float(coords[2])):
                    measured_z.setdefault(point,[]).append((z_index,float(coords[2])))
                if args.pilot and all(v is not None for v in coords[:2]):
                    _,px,py,_=points[2]
                    if max(abs(float(coords[0])-px),abs(float(coords[1])-py))>1.0:
                        errors.append("Pilot recorded a field outside the point-3 XY tolerance.")
        if stack:
            for point in range(count):
                trace=sorted(measured_z.get(point,[]))
                if len(trace)!=z:
                    errors.append(f"Missing measured per-frame Z events for position {point+1}.")
                    continue
                if any(abs(abs(right[1]-left[1])-args.step)>max(.3,.15*args.step)
                       for left,right in zip(trace,trace[1:])):
                    errors.append(f"Measured Z steps differ from requested spacing at position {point+1}.")
        summary = [f"{path.name}   {dict(sizes)}", ", ".join(c.channel.name for c in channels)]
        (path.parent / "file-check.txt").write_text("\n".join(summary+errors)+"\n", encoding="utf-8")
        optics = str(channels[0].microscope)
        settings = f.text_info.get("capturing", "") or f.text_info.get("description", "")
        (path.parent / "acquisition-settings.txt").write_text(
            f"{path.name}\n{optics}\nPixel and Z spacing (um): {f.voxel_size()}\n\n"
            + settings.replace("\r\n","\n") + "\n", encoding="utf-8")
        print("\n".join(summary))
        if errors:
            raise RuntimeError("; ".join(errors))
        if recorded:
            template=ET.parse(HERE/"Original-five-points.xml")
            elements=[elem for elem in template.getroot().find("no_name") if elem.tag.startswith("Point")]
            for elem,(name,x,y,zval) in zip(elements,recorded):
                for tag,value in (("strName",name),("dXPosition",x),("dYPosition",y),("dZPosition",zval)):
                    elem.find(tag).set("value",str(value))
            template.write(path.parent/"recorded-points.xml",encoding="utf-16",xml_declaration=True)


def verify_stage(folder):
    from argparse import Namespace
    manifest=json.loads((folder/"stage.json").read_text(encoding="utf-8"))
    if manifest["objective"] not in MAGNIFICATIONS or manifest["mode"] not in LIGHT_PATHS:
        raise ValueError("Unexpected objective or detector in stage manifest.")
    target=folder/manifest["target"]
    if target.resolve().parent != folder.resolve() or target.suffix.lower()!=".nd2":
        raise ValueError("Unexpected ND2 filename in the stage manifest.")
    args=Namespace(**manifest,points=manifest["working_points"])
    points=load_points(folder/"working-points.xml" if args.points else HERE/"Original-five-points.xml")
    if not target.is_file():
        raise RuntimeError(f"The expected ND2 is absent: {target}")
    inspect_file(target,args,points)


def parser():
    p = ArgumentParser(description=__doc__)
    p.add_argument("--objective", type=int, choices=MAGNIFICATIONS, required=True)
    p.add_argument("--mode", choices=LIGHT_PATHS, required=True)
    p.add_argument("--action", choices=("write", "configure", "run"), default="write",
                   help="Prepare a stage, prepare settings for operator review, or guide native execution and verify the ND2.")
    p.add_argument("--pilot", action="store_true", help="Use current focused position without any XY loop.")
    p.add_argument("--step", type=float, help="Z step in micrometres")
    p.add_argument("--half-range", type=float, help="Distance above and below each local surface center, in micrometres")
    p.add_argument("--points", type=Path, help="Load this verified five-point NIS XML with per-objective XYZ.")
    p.add_argument("--output", type=Path, default=HERE.parent/"Runs")
    return p


def main(argv=None):
    p = parser()
    args = p.parse_args(argv)
    if args.pilot and not args.points:
        p.error("For a point-3 pilot, give --points the verified objective-specific five-position XML. The pilot checks its XYZ without moving XY.")
    if args.mode != "light":
        if not args.step or not args.half_range or not all(math.isfinite(n) and n>0 for n in (args.step,args.half_range)):
            p.error("Specify a positive finite --step and --half-range for stacks.")
        side = args.half_range / args.step
        if side < 1 or abs(side - round(side)) > 1e-6:
            p.error("Choose a half-range that is a whole positive multiple of the Z step.")
    elif args.step is not None or args.half_range is not None:
        p.error("The light reference is a single plane. Omit the Z options.")
    source = args.points or HERE / "Original-five-points.xml"
    points = load_points(source)
    label = f"{args.objective}x_{args.mode}" + ("_pilot" if args.pilot else "")
    folder = (args.output.expanduser().resolve() / (datetime.now().strftime("%Y%m%d_%H%M%S_%f_") + label))
    target = folder / (label + ".nd2")
    folder.mkdir(parents=True, exist_ok=False)
    macro = make_acquisition_macro(args, folder, target, points)
    if args.points:
        copyfile(source,folder / "working-points.xml")
    job = folder / (label + ".mac")
    job.write_text(macro, encoding="ascii")
    manifest = {"target":target.name,"mode":args.mode,"objective":args.objective,"pilot":args.pilot,
                "half_range":args.half_range,"step":args.step,"working_points":bool(args.points)}
    (folder/"stage.json").write_text(json.dumps(manifest,indent=2)+"\n",encoding="utf-8")
    print("Native macro:", job, flush=True)
    if args.action == "write":
        print("Ready to run once from NIS Macro > Run Macro. No NIS command was sent.")
        return
    if args.action == "run":
        import nd2  # Validate the offline verifier dependency before dispatch.
    require_open_nis()
    process=subprocess.run([str(NIS),"-mw",str(job)],check=False)
    (folder/"nis-launcher-return-code.txt").write_text(f"{process.returncode}\n",encoding="ascii")
    status = folder / "nis-status.txt"
    if not status.exists():
        raise RuntimeError(f"No native macro status received. Inspect NIS and the files in {folder} before considering another run.")
    message = status.read_bytes().decode("utf-16-le").lstrip("\ufeff").rstrip("\x00")
    print(message, flush=True)
    if args.action == "configure" and message.startswith("Configured."):
        return
    if not message.startswith("NIS returned") or not target.is_file():
        raise RuntimeError(f"Acquisition did not produce {target.name}.")
    inspect_file(target, args, points)
    return folder


def guided():
    print("Hydroxyapatite disk | five-point surface series")
    print("Press Ctrl+C between acquisitions to leave the workflow. Use NIS to stop an active acquisition.")
    require_open_nis()
    print("After restarting NIS or reseating the disk, compare fresh 10x brightfield with the saved 10x fields.")
    print("Confirm the same ink patch at every intended location before restoring XYZ points or acquiring fluorescence.")
    start = int(input("Starting objective on the scope (10, 20 or 40): ").strip())
    if start not in MAGNIFICATIONS:
        raise ValueError("Unknown objective")
    folder_name = input("Output directory [Enter for Surface-series/Runs]: ").strip().strip('"')
    root = Path(folder_name) if folder_name else HERE.parent/"Runs"
    session = root / datetime.now().strftime("Series_%Y%m%d_%H%M%S_%f")
    for mag in MAGNIFICATIONS[MAGNIFICATIONS.index(start):]:
        print(f"\n{mag}x: select the physical objective, verify clearance and focus in light.")
        print("Check disk seating, orientation, ink features and the surface Z at EACH named point.")
        print("Use the five checked, focused points currently in NIS or load an XML verified at this objective.")
        point_file = input("Optional working XML path [Enter to keep the current NIS five-point list]: ").strip().strip('"')
        if point_file:
            load_points(Path(point_file))
        base = ["--action","run","--objective",str(mag),"--output",str(session)]
        xy = ["--points",point_file] if point_file else []
        input("Select Fi3 brightfield, stop Live, then press Enter for the five reference images.")
        light=main(base+["--mode","light"]+xy)
        xy=["--points",str(light/"recorded-points.xml")]
        print("Select AX NSPARC CF and the four-channel camera experiment (405/488/561/640 nm).")
        print("Revisit Graffiti yellow at point 3. Use 488 nm to find the surface, return to the four channels, and stop Live.")
        while True:
            step = float(input("Z step for this objective (um): ").strip())
            span = float(input("Distance from the surface to either end (um; an integer multiple of the step): ").strip())
            params = ["--step",str(step),"--half-range",str(span)]
            input("With point 3 in focus, press Enter to run the current-field NSPARC pilot.")
            main(base+["--mode","nsparc","--pilot"]+params+xy)
            if input("Inspect the pilot in NIS. Is the surface between the end planes? [y/n]: ").strip().lower()=="y":
                break
            print("Recenter in NIS if needed, stop Live, and choose revised sampling.")
        print("Confirm that the working XYZ list brackets the surface at all five locations.")
        revised = input("Updated working XML if any [Enter to reuse]: ").strip().strip('"')
        if revised:
            load_points(Path(revised))
            xy=["--points",revised]
        input("With the four-channel NSPARC CF sequence active and Live off, press Enter to acquire all five stacks.")
        main(base+["--mode","nsparc"]+xy+params)
        input("Select the conventional AX four-color preset, confirm Live is off, then press Enter for the matched stacks.")
        main(base+["--mode","ax"]+xy+params)
        print(f"{mag}x stages saved. Inspect the images before the next objective.")
    print("Series directory:",session.resolve())


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["--guided"]:
            guided()
        elif len(sys.argv)==3 and sys.argv[1]=="--readback":
            prepare_readback(Path(sys.argv[2]))
        elif len(sys.argv)==3 and sys.argv[1]=="--verify-stage":
            verify_stage(Path(sys.argv[2]).resolve())
        else:
            main()
    except KeyboardInterrupt:
        sys.exit("Launcher interrupted. Check the active ND acquisition in NIS.")
    except (ValueError, OSError, RuntimeError, subprocess.CalledProcessError) as problem:
        sys.exit(str(problem))
