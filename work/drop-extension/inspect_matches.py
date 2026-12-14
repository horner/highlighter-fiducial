"""Inventory point-3 fluorescence and compare same-field ink/background strips on all available acquisitions."""
from pathlib import Path
import csv, re, json
import nd2
import numpy as np

ROOT=Path(__file__).resolve().parents[2]
OUT=ROOT/"outputs"
dest=Path(__file__).parent
native_paths=[p for p in OUT.rglob("*.nd2") if "Fi3" not in p.name and "light" not in p.name]
native_paths.extend([ROOT/"work/NSPARC_survey.nd2", ROOT/"work/ax_pilot.nd2"])
alias=lambda x:x.parent.name+"/"+x.name
table=[]
fits=[]
for p in sorted(native_paths):
    with nd2.ND2File(p) as f:
        meta=f.metadata.channels
        idx=next((i for i,c in enumerate(meta) if c.channel.excitationLambdaNm==488 and "transmitDetector" not in c.microscope.modalityFlags),None)
        if idx is None:continue
        c=meta[idx]
        evs={r["Index"]:r for r in f.events() if "Index" in r}
        mag=c.microscope.objectiveMagnification
        selected=[]
        for seq,ix in enumerate(f.loop_indices):
            cm=f.frame_metadata(seq).channels[idx]
            ev=evs.get(seq,{})
            xy=cm.position.stagePositionUm
            x,y=(ev.get("X Coord [µm]",xy.x),ev.get("Y Coord [µm]",xy.y))
            z=ev.get("Z Coord [µm]",ev.get("Ti2 ZDrive [µm]",xy.z))
            if not (abs(x-5468.9)<3 and abs(y-5014.4)<3):continue
            name=c.channel.name
            gain=ev.get(name+" - Gain [%]",None);laser=ev.get(name+" - Laser Power [%]",None)
            selected.append((seq,ix,x,y,z,gain,laser))
        if not selected:continue
        cap=f.text_info.get("capturing","")
        detector=set(re.findall(r"Detector mode:\s*([^\r\n]+)",cap))
        dwell=set(re.findall(r"Dwell Time:\s*([^\r\n]+)",cap))
        pinhole=set(re.findall(r"Pinhole Size:\s*([^\r\n]+)",cap))
        dt=f.frame_metadata(selected[0][0]).channels[idx].time.absoluteJulianDayNumber
        fits.append(dict(file=str(p.relative_to(ROOT)),magnification=mag,z=[round(float(r[4]),2) for r in selected], detector=sorted(detector),dwell=sorted(dwell),pinhole=sorted(pinhole),fshape=f.sizes, gain=str(selected[0][5]),power=str(selected[0][6]),day=dt, channel=name,grid=f.voxel_size().x,xy=list(selected[0][2:4]), chan_meta=[str(c.channel),str(c.microscope)]))
        if mag!=10:continue
        maskfile=next((ROOT/"work/drop-independent").glob("nsparc-masks.npz"),None)
        masks=np.load(maskfile) if maskfile else None
        for seq,ix,x,y,z,gain,laser in selected:
            vol=f.read_frame(seq)
            im=vol[idx] if vol.ndim==3 else vol
            if im.shape!=(512,512):continue
            vals={}
            # Coordinates 0-based, upper bounds exclusive, y=128:384. Independent of Z.
            roi=im[128:384,208:304]
            ref=im[128:384,32:128]
            for title,v in (("mark",roi),("left",ref),("global",im)):
                vals[title+"_mean"]=float(v.mean())
                vals[title+"_median"]=float(np.median(v))
                vals[title+"_p95"]=float(np.percentile(v,95))
            vals["excess"]=vals["mark_mean"]-vals["left_mean"]
            # Independent spatial replication estimates, matching the y positions of both strips.
            row_block=roi.reshape(16,16,96).mean(axis=(1,2))-ref.reshape(16,16,96).mean(axis=(1,2))
            vals["positive_y_blocks_of_16"]=int((row_block>0).sum())
            if masks is not None:
                tiled=im.reshape(32,16,32,16).mean(axis=(1,3))
                src=tiled[masks["ink"]]; bg=tiled[masks["reference"]]
                vals["mask_ink"]=float(np.median(src));vals["mask_ref"]=float(np.median(bg))
                vals["mask_excess"]=vals["mask_ink"]-vals["mask_ref"]
                vals["mask_bg95"]=float(np.percentile(bg,95))
                vals["mask_ink_gt_bg95_pct"]=float(100*np.mean(src>vals["mask_bg95"]))
            table.append(dict(file=alias(p),Z=z,mode="/".join(detector),gain=gain,power=laser,**vals))
(dest/"inventory.json").write_text(json.dumps(fits,indent=2,default=lambda o:dict(o)),encoding="utf8")
with (dest/"native-strips.csv").open("w",newline="",encoding="utf8") as ff:
    w=csv.DictWriter(ff,fieldnames=table[0]);w.writeheader();w.writerows(table)
for key in sorted(set(q["file"] for q in table)):
    rows=[q for q in table if q["file"]==key]
    print(key,rows[0]["mode"],rows[0]["gain"],rows[0]["power"],[(round(q["Z"],2),round(q["mask_ink"],2),round(q["mask_ref"],2),round(q["mask_excess"],2),round(q["mask_ink_gt_bg95_pct"])) for q in rows])
