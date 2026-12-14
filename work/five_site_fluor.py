"""Summarize paired 488-nm texture, focus and digital saturation in five native fields."""
import argparse,csv,re
from pathlib import Path
import nd2
import numpy as np

from highmag_stack_qc import sharpness
from p3_fluor_compare import region_agreement,preprocess

NAMES=["BIC green","BIC yellow","Graffiti yellow","Graffiti green","Sharpie green"]
OLD_XY=np.array([[1756.737,6324.098],[3339.398,7008.705],[5609.762,5471.814],[8915.776,6562.452],[4723.692,10823.647]])


def read_series(files,mode,regions,expected_mag,excitation=488):
    result={}
    for path in files:
        with nd2.ND2File(path) as f:
            actual={v.strip() for v in re.findall(r"Detector mode:\s*([^\r\n]+)",f.text_info.get("capturing",""),re.I)}
            if actual!={("NSPARC" if mode=="NSPARC" else "Multi-Channel")}: raise ValueError(f"Unexpected detector {actual}: {path}")
            channels=f.metadata.channels
            wave={int(c.channel.excitationLambdaNm):j for j,c in enumerate(channels) if c.channel.excitationLambdaNm and "transmitDetector" not in c.microscope.modalityFlags}
            if {405,488,561,640}-wave.keys(): raise ValueError(f"Missing fluorescence lines: {path}")
            ci=wave[excitation]
            events={e["Index"]:e for e in f.events() if "Index" in e}
            if f.sizes.get("T",1)!=1:raise ValueError(f"Unexpected time series {path}")
            for seq,idx in enumerate(f.loop_indices):
                ch=f.frame_metadata(seq).channels[ci]; ev=events.get(seq,{})
                if ch.microscope.objectiveMagnification!=expected_mag:raise ValueError(f"Wrong objective {ch.microscope.objectiveMagnification}: {path}")
                xy=np.array([ev.get("X Coord [µm]",ch.position.stagePositionUm.x),ev.get("Y Coord [µm]",ch.position.stagePositionUm.y)])
                distance=np.minimum(np.linalg.norm(regions-xy,axis=1),np.linalg.norm(OLD_XY-xy,axis=1))
                point=int(distance.argmin())+1
                if distance.min()>450: raise ValueError(f"Uncertain field identity {xy}")
                raw=f.read_frame(seq)[ci].copy(); bits=ch.volume.bitsPerComponentSignificant
                cap=(1<<bits)-1
                p95,p99=np.percentile(raw,[95,99])
                entry=dict(raw=raw,z=ev.get("Z Coord [µm]",ch.position.stagePositionUm.z),xy=xy,
                    score=sharpness(raw),p95=p95,p99=p99,clip=100*(raw==cap).mean() if raw.max()<=cap else None,
                    channel=ch.channel.name,source=path.name,um_px=f.voxel_size().x,
                    gain_pct=ev.get(ch.channel.name+" - Gain [%]"),power_pct=ev.get(ch.channel.name+" - Laser Power [%]"))
                result.setdefault(point,[]).append(entry)
    for p,rr in result.items():
        rr.sort(key=lambda s:s["z"])
        zs=np.array([s["z"] for s in rr])
        if len(rr)<3 or zs.size!=np.unique(zs).size:
            raise ValueError(f"Duplicate or insufficient Z planes P{p}: {zs}")
    return result


def analyze(nsp,ax):
    if nsp.keys()!=ax.keys(): raise ValueError("AX/NSPARC point coverage differs")
    rows=[]
    for p in sorted(nsp):
        sets=[nsp[p],ax[p]]
        if not np.allclose(sets[0][0]["um_px"],sets[1][0]["um_px"],rtol=.025) or sets[0][0]["raw"].shape!=sets[1][0]["raw"].shape:
            raise ValueError("Use a calibrated resampling step to compare these grids")
        stage_delta=float(np.linalg.norm(sets[0][0]["xy"]-sets[1][0]["xy"]))
        if stage_delta>12: raise ValueError(f"P{p} stage difference exceeds local patch search: {stage_delta}")
        zs=[np.array([r["z"] for r in rr]) for rr in sets]
        scores=[np.array([r["score"] for r in rr]) for rr in sets]
        normalized=[s/max(1e-12,s.max()) for s in scores]
        tol=.60*max(np.median(np.diff(zs[0])),np.median(np.diff(zs[1])))
        pairs=[]
        for i,z in enumerate(zs[0]):
            j=int(np.argmin(np.abs(zs[1]-z)))
            if abs(zs[1][j]-z)<=tol:
                pairs.append((min(normalized[0][i],normalized[1][j]),-abs(zs[1][j]-z),i,j))
        if not pairs:raise ValueError(f"No matched Z planes for point {p}")
        _,_,i,j=max(pairs)
        reg=region_agreement(ax[p][j]["raw"],nsp[p][i]["raw"])
        row=dict(point=p,ink=NAMES[p-1],stage_xy_difference_um=round(stage_delta,3),um_per_px=sets[0][0]["um_px"],**reg)
        for k,(prefix,idx) in enumerate([("NSPARC",i),("AX",j)]):
            rr=sets[k];best=int(np.argmax(scores[k]));z=zs[k];rel=normalized[k];q=rr[idx]
            def add(name,value):row[prefix+"_"+name]=value
            add("file",q["source"]);add("planes",len(rr));add("first_z_um",z[0]);add("last_z_um",z[-1]);add("peak_z_um",z[best]);add("paired_z_um",z[idx])
            add("peak_at_end",best in (0,len(rr)-1));add("stronger_edge_to_peak",round(float(max(rel[0],rel[-1])),3))
            add("paired_p99",q["p99"]);add("gain_pct",q["gain_pct"]);add("power_pct",q["power_pct"]);add("paired_clip_pct",q["clip"])
            add("native_channel",q["channel"])
            base=preprocess(q["raw"])
            h,w=base.shape
            crop=(slice(h//6,5*h//6),slice(w//6,5*w//6))
            mid=base[crop].ravel()
            neighbors=[]
            for neighbor in (idx-1,idx+1):
                if not (0<=neighbor<len(rr)):continue
                other=preprocess(rr[neighbor]["raw"])[crop].ravel()
                if mid.std()>0 and other.std()>0:neighbors.append(float(np.corrcoef(mid,other)[0,1]))
            add("adjacent_z_min_texture_r",round(min(neighbors),3) if neighbors else None)
            clips=[d["clip"] for d in rr]
            add("stack_max_clip_pct",max(clips) if all(c is not None for c in clips) else None)
        repeat=min(row["NSPARC_adjacent_z_min_texture_r"] or 0,row["AX_adjacent_z_min_texture_r"] or 0)
        if reg["coherent_count"]>=5 and (reg["ncc_median"] or 0)>=.55 and repeat>=.45:
            interpretation="repeatable local match"
        elif reg["coherent_count"]>=3 and (reg["ncc_median"] or 0)>=.45:
            interpretation="limited local support"
        else:
            interpretation="weak or absent local match"
        row["field_texture_interpretation"]=interpretation
        rows.append(row)
    return rows


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--ax",type=Path,nargs="+",required=True);ap.add_argument("--nsparc",type=Path,nargs="+",required=True)
    ap.add_argument("--csv",type=Path,required=True);ap.add_argument("--mag",type=float,default=10)
    ap.add_argument("--all-channels",action="store_true",help="Evaluate native 405, 488, 561 and 640 nm bands independently.")
    ap.add_argument("--light-summary",type=Path,help="Attach the reviewed Fi3 plane and its per-point focus interpretation.")
    a=ap.parse_args()
    with Path("outputs/Fi3-reference-regions.csv").open(encoding="utf-8-sig") as f:
        refs=sorted([r for r in csv.DictReader(f) if r["region"]=="visible ink"],key=lambda r:int(r["point"]))
    regions=np.array([[float(r["stage_x_mm"]),float(r["stage_y_mm"])] for r in refs])*1000
    rows=[]
    for wave in ([405,488,561,640] if a.all_channels else [488]):
        band=analyze(read_series(a.nsparc,"NSPARC",regions,a.mag,wave),read_series(a.ax,"AX",regions,a.mag,wave))
        rows.extend(dict(excitation_nm=wave,**r) for r in band)
    rows.sort(key=lambda r:(r["point"],r["excitation_nm"]))
    if a.light_summary:
        with a.light_summary.open(encoding="utf-8-sig") as f:
            optical={int(r["point"]):r for r in csv.DictReader(f)}
        for r in rows:
            source=optical[r["point"]]
            r.update(Fi3_selected_scan=source["shown_scan"],Fi3_selected_z_um=source["shown_z_um"],
                     Fi3_validated_surface_z_um=source["validated_surface_z_um"],Fi3_interpretation=source["interpretation"])
    a.csv.parent.mkdir(exist_ok=True,parents=True)
    with a.csv.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    for s in rows:
        print(f"P{s['point']} {s['ink']} {s['excitation_nm']} nm: {s['coherent_count']}/9, median NCC {s['ncc_median']}; "
               f"peak Z NSPARC/AX {s['NSPARC_peak_z_um']:.2f}/{s['AX_peak_z_um']:.2f}; "
               f"worst ceiling clipping NSPARC/AX {s['NSPARC_stack_max_clip_pct']:.4f}%/{s['AX_stack_max_clip_pct']:.4f}%")


if __name__=="__main__":main()
