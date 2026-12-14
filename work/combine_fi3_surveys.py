"""Merge reviewed Fi3 wide and narrow displacements without pooling independent scans."""
import csv
import sys
from pathlib import Path

import cv2
import nd2
import numpy as np
from PIL import Image

from five_mark_focus import DEFAULT_POINTS, analyze, montage, write_table


def read(path):
    with path.open(encoding="utf-8-sig",newline="") as f:return list(csv.DictReader(f))


def run(broad,narrow):
    ids=(1,2,5)
    review=broad/"Focus-review"
    previous={int(r["point"]):r for r in read(review/"Five-mark-surface-focus.csv")}
    broad_profiles=read(review/"Five-mark-focus-profiles.csv")
    fine_file=next(narrow.glob("*.nd2"))
    coarse_file=next(broad.glob("*.nd2"))
    fine,profiles,thumbs,_,px=analyze(fine_file,DEFAULT_POINTS,ids)
    fine={r["point"]:r for r in fine}
    fine_thumbs=dict(zip(ids,thumbs))
    notes={1:"Broad peak around 4360–4362 µm",2:"Peak near 4356–4359 µm; varies by patch",
           3:"Interior focus verified",4:"Interior focus verified",5:"Still rising at the upper boundary"}
    output=narrow/"Combined-focus-review"
    output.mkdir(exist_ok=False)
    sums=[];plots=[];images=[];all_profiles=[]
    for row in broad_profiles:
        all_profiles.append(dict(scan="broad",source=coarse_file.name,**row))
    for rows in profiles.values():
        for row in rows:
            all_profiles.append(dict(scan="narrow",source=fine_file.name,**row))
    with nd2.ND2File(coarse_file) as original:
        for pt in range(1,6):
            base=previous[pt]
            if pt in fine:
                src="narrow";choose=fine[pt].copy()
                image=fine_thumbs[pt]
                before=next(r for r in reversed(broad_profiles) if int(r["point"])==pt)
                nearest=min(profiles[pt],key=lambda r:abs(float(r["z_um"])-float(before["z_um"])))
                ratios=[nearest[f"patch_{i}_energy"]/float(before[f"patch_{i}_energy"]) for i in range(1,6)]
                over=dict(broad_overlap_z_um=round(float(before["z_um"]),2),
                          narrow_overlap_z_um=round(float(nearest["z_um"]),2),
                          narrow_to_broad_median_sharpness_at_overlap=round(float(np.median(ratios)),3))
                choose["figure_source"]="9-plane survey · 1 µm nominal step"
            else:
                src="broad";choose=base.copy();over={}
                seq=next(i for i,idx in enumerate(original.loop_indices) if idx["P"]==pt-1 and idx["Z"]==int(base["peak_plane_index"])-1)
                rgb=cv2.cvtColor(cv2.resize(original.read_frame(seq),(435,309),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2RGB)
                image=Image.fromarray(rgb)
                choose["figure_source"]="23-plane survey · 4 µm nominal step"
            verified=pt in (3,4) and base["verified"]=="True"
            summarized=dict(point=pt,mark=base["mark"],shown_scan=src,shown_z_um=float(choose["sharpest_measured_z_um"]),
                    validated_surface_z_um=choose["sharpest_measured_z_um"] if verified else "",
                    interpretation=notes[pt],field_reference_match_r=float(choose["reference_match_r"]),
                    competing_field_r=float(choose["best_other_mark_r"]),XY_within_um=choose["max_xy_center_error_um"],
                    broad_n=base["n_planes"],broad_low_um=base["start_z_um"],broad_high_um=base["end_z_um"],
                    broad_best_um=base["sharpest_measured_z_um"],broad_status=base["status"],
                    broad_endpoint_to_peak=base["highest_end_to_peak"],)
            if src=="narrow":
                s=fine[pt]
                summarized.update(narrow_n=s["n_planes"],narrow_low_um=s["start_z_um"],narrow_high_um=s["end_z_um"],
                    narrow_best_um=s["sharpest_measured_z_um"],narrow_status=s["status"],
                    narrow_agree_one_step=s["patches_within_one_step"],narrow_endpoint_to_peak=s["highest_end_to_peak"],
                    **{f"narrow_patch_{k}_peak_um":s[f"patch_{k}_peak_z_um"] for k in range(1,6)},**over,
                    independent_stationary_z_um=base["independent_stationary_z_um"],
                    independent_to_broad_edge_sharpness=base["independent_stationary_to_edge_sharpness_ratio"])
            sums.append(summarized)
            choose["verified"]=verified;choose["status"]=notes[pt]
            choose["sharpest_measured_z_um"]=float(choose["sharpest_measured_z_um"])
            plots.append(choose);images.append(image)
    fields=list(dict.fromkeys(k for d in sums for k in d))
    write_table(output/"Five-mark-focus-summary.csv",[{k:s.get(k,"") for k in fields} for s in sums])
    write_table(output/"Wide-and-narrow-focus-profiles.csv",all_profiles)
    montage(output/"Five-mark-brightfield-through-focus.png",plots,images,px)
    print(output)
    for s in sums:print(s["mark"],s["shown_z_um"],s.get("narrow_to_broad_median_sharpness_at_overlap"))


if __name__=="__main__":run(Path(sys.argv[1]),Path(sys.argv[2]))
