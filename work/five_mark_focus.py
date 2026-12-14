"""Review a saved multipoint Fi3 stack. No microscope interface."""
import argparse
import csv
from pathlib import Path

import cv2
import nd2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from brightfield_scout import DEFAULT_POINTS, load_points
from fixed_focus import NAMES, OFFSETS, REFERENCE, coarse, compare, energy


def write_table(path,rows):
    with path.open("x",newline="",encoding="utf-8-sig") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def analyze(path, points_xml, point_ids=(1,2,3,4,5)):
    doc,nodes,points=load_points(points_xml)
    with nd2.ND2File(REFERENCE) as ref:
        refs={idx["P"]+1:coarse(ref.read_frame(i)) for i,idx in enumerate(ref.loop_indices)}
    profiles={i:[] for i in point_ids}
    summaries=[]
    thumbs=[]
    with nd2.ND2File(path) as f:
        sizes=f.sizes
        if sizes.get("P",0)!=len(point_ids) or sizes.get("Z",1)<3 or sizes.get("S")!=3 or sizes.get("T",1)!=1 or sizes.get("C",1)!=1:
            raise ValueError(f"Expected {len(point_ids)} Fi3 RGB Z stacks; found {sizes}")
        ch=f.metadata.channels[0]
        zoom=ch.microscope.objectiveMagnification
        px=f.voxel_size().x
        if zoom!=10 or "ds-fi3" not in f.text_info.get("capturing","").lower() or not np.isclose(px,.4335,rtol=.025):
            raise ValueError("The detector, objective, or camera scaling differs from the five reference fields.")
        events={int(row["Index"]):row for row in f.events() if "Index" in row}
        for seq,idx in enumerate(f.loop_indices):
            pt=point_ids[idx["P"]]
            e=events[seq]
            x,y,z=[float(e[k]) for k in ["X Coord [µm]","Y Coord [µm]","Ti2 ZDrive [µm]"]]
            if not np.all(np.isfinite([x,y,z])):
                raise ValueError("Stage event lacks calibrated coordinates.")
            frame=f.read_frame(seq)
            small=coarse(frame)
            matches={k:compare(refimg,small) for k,refimg in refs.items()}
            r,shift,within=matches[pt]
            other=max(v[0] for k,v in matches.items() if k!=pt)
            mids=np.array(frame.shape[:2][::-1])/2
            g=cv2.cvtColor(frame,cv2.COLOR_BGR2GRAY)
            half=round(65/px)
            energies=[]
            for u,v in OFFSETS:
                cx,cy=np.rint(mids+np.array([u,v])/px).astype(int)
                patch=g[cy-half:cy+half,cx-half:cx+half]
                energies.append(energy(patch))
            row=dict(point=pt,mark=NAMES[pt-1],plane_index=idx["Z"]+1,sequence_index=seq,
                     x_um=x,y_um=y,z_um=z,reference_match_r=round(r,4),best_other_mark_r=round(other,4),
                     field_match=bool(r>.40 and r-other>.15 and within),match_dx_px=shift[0],match_dy_px=shift[1],
                     **{f"patch_{i+1}_energy":value for i,value in enumerate(energies)})
            profiles[pt].append(row)
        for pt, rows in profiles.items():
            rows.sort(key=lambda r:r["plane_index"])
            z=np.array([r["z_um"] for r in rows])
            if [r["plane_index"] for r in rows]!=list(range(1,sizes["Z"]+1)) or not (np.all(np.diff(z)>0) or np.all(np.diff(z)<0)):
                raise ValueError(f"P{pt} lacks a complete monotonic stack of measured Z positions.")
            if z[-1]<z[0]:
                rows.reverse()
                z=z[::-1]
            raw=np.array([[r[f"patch_{i}_energy"] for i in range(1,6)] for r in rows])
            norm=raw/np.maximum(raw.max(axis=0),1e-14)
            profile=np.median(norm,axis=1)
            peak=int(np.argmax(profile))
            for ix,row in enumerate(rows):
                row["median_normalized_focus"]=round(profile[ix],5)
            best=rows[peak]
            xs=np.array([r["x_um"] for r in rows]); ys=np.array([r["y_um"] for r in rows])
            offset=float(np.max(np.hypot(xs-points[pt-1][1],ys-points[pt-1][2])))
            position_ok=offset<=1.0
            step=float(np.median(np.diff(z)))
            id_ok=best["field_match"] and position_ok
            tile_peaks=np.argmax(norm,axis=0)
            agreement=int(np.count_nonzero(np.abs(z[tile_peaks]-z[peak])<=step*1.12))
            endratio=float(max(profile[0],profile[-1])/max(profile[peak],1e-14))
            reasons=[]
            if not position_ok:reasons.append("XY differs from saved mark")
            if not best["field_match"]:reasons.append("peak-field identity uncertain")
            if peak==0 or peak==len(z)-1:reasons.append("peak at stack boundary")
            elif endratio>.90:reasons.append("shallow or incompletely bracketed peak")
            if agreement<3:reasons.append("focus varies across the field")
            if abs(z[tile_peaks[0]]-z[peak])>step*1.12 and norm[peak,0]<.90:
                reasons.append("central ink patch focuses at a different Z")
            if np.ptp(np.diff(z))>max(.5,.25*step):reasons.append("irregular Z steps")
            valid=not reasons
            summary=dict(point=pt,mark=NAMES[pt-1],sharpest_measured_z_um=round(z[peak],2),
                         validated_z_um=round(z[peak],2) if valid else "",verified=bool(valid),
                         status="interior focus verified" if valid else " / ".join(reasons),
                         field_identity_verified=bool(id_ok),reference_match_r=best["reference_match_r"],
                         best_other_mark_r=best["best_other_mark_r"],reference_match_planes=sum(r["field_match"] for r in rows),
                         n_planes=len(z),start_z_um=round(z[0],2),end_z_um=round(z[-1],2),
                         median_step_um=round(step,2),peak_plane_index=best["plane_index"],
                         patches_within_one_step=agreement,highest_end_to_peak=round(endratio,3),
                         x_um=round(xs[peak],2),y_um=round(ys[peak],2),max_xy_center_error_um=round(offset,3),
                         **{f"patch_{i+1}_peak_z_um":round(z[tile_peaks[i]],2) for i in range(5)})
            summaries.append(summary)
            if valid:nodes[pt-1].find("dZPosition").set("value",f"{z[peak]:.8f}")
            frame=f.read_frame(best["sequence_index"])
            small=cv2.resize(frame,(435,309),interpolation=cv2.INTER_AREA)
            thumbs.append(Image.fromarray(cv2.cvtColor(small,cv2.COLOR_BGR2RGB)))
    return summaries,profiles,thumbs,doc,px


def montage(path,summaries,thumbs,um):
    sheet=Image.new("RGB",(1480,1170),"white"); d=ImageDraw.Draw(sheet)
    ink="#17353c";muted="#436166";teal="#086859";orange="#8c4e16"
    def tx(x,y,t,sz=20,b=False,color=ink):
        fp=Path("C:/Windows/Fonts")/("segoeuib.ttf" if b else "segoeui.ttf")
        d.text((x,y),t,font=ImageFont.truetype(str(fp),sz),fill=color)
    tx(42,19,"Focus of the five ink marks in 10× brightfield",45,True)
    tx(43,91,"Nikon DS-Fi3  ·  Measured Ti2 Z at each position  ·  Hydroxyapatite disk",25,color=muted)
    d.line((42,147,1435,147),fill="#c4d2cf",width=2)
    for i,(s,im) in enumerate(zip(summaries,thumbs)):
        x=42+(i%3)*472; y=170+(i//3)*465
        tx(x,y,f"{i+1}   {s['mark']}",28,True);tx(x,y+42,f"Sharpest plane   {s['sharpest_measured_z_um']:,.2f} µm",22,color=muted)
        iy=y+85;sheet.paste(im,(x,iy)); L=round(250/(um*2880)*435)
        d.line((x+15,iy+290,x+15+L,iy+290),fill="#161616",width=8)
        d.line((x+15,iy+290,x+15+L,iy+290),fill="white",width=4)
        status=s["status"]
        if len(status)>51:status=status.split(" / ")[0]+" · see CSV"
        tx(x,y+400,status[:51],17,True,teal if s["verified"] else orange)
        tx(x,y+428,s.get("figure_source",f"{s['patches_within_one_step']}/5 patches agree within one Z step"),17,color=muted)
    x=42+2*472; y=635
    tx(x,y,"How to read these fields",26,True,teal)
    for j,t in enumerate(["Each image shows one acquired plane","in the original camera colors. Bars are","250 µm. Each field measures 1.25 × 0.89 mm.","","Focus is the median normalized sharpness","of five fixed texture patches. The chosen Z","must have a peak inside the scan, with","declining sharpness on both sides.","","The CSV lists measured limits, individual","patch peaks and mark-identity matches."]):
        tx(x,y+55+j*30,t,18,color=muted)
    d.line((42,1112,1435,1112),fill="#c4d2cf",width=2)
    tx(43,1123,"A surface Z is specific to its ink mark, objective and slide mounting. Absolute Z values are in the coordinate system of this microscope.",19,color=muted)
    sheet.save(path,dpi=(150,150))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("stack",type=Path);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--points",type=Path,default=DEFAULT_POINTS)
    a=p.parse_args()
    sums,profs,thumbs,doc,um=analyze(a.stack,a.points)
    a.out.mkdir(parents=True,exist_ok=False)
    write_table(a.out/"Five-mark-surface-focus.csv",sums)
    write_table(a.out/"Five-mark-focus-profiles.csv",[r for rows in profs.values() for r in rows])
    montage(a.out/"Five-mark-best-brightfield.png",sums,thumbs,um)
    if all(s["verified"] for s in sums):
        doc.write(a.out/"Five-verified-10x-surface-centers.xml",encoding="utf-16",xml_declaration=True)
    for s in sums:print(s["point"],s["sharpest_measured_z_um"],s["status"],s["reference_match_r"],s["patches_within_one_step"],s["highest_end_to_peak"])


if __name__=="__main__":main()
