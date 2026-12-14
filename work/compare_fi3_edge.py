"""Compare boundary planes with independent 10x stationary Fi3 fields."""
import csv
import os
import sys
from pathlib import Path

import cv2
import nd2
import numpy as np

from fixed_focus import OFFSETS, REFERENCE, coarse, compare, energy


def run(folder):
    review=folder/"Focus-review"
    summary=review/"Five-mark-surface-focus.csv"
    stack=next(folder.glob("*.nd2"))
    with summary.open(encoding="utf-8-sig",newline="") as file:
        rows=list(csv.DictReader(file))
    field_out=[]
    with nd2.ND2File(REFERENCE) as old,nd2.ND2File(stack) as survey:
        if not all(old.sizes[k]==survey.sizes[k] for k in ["X","Y","S"]):
            raise ValueError("different Fi3 geometry")
        def calib(f):
            return [f.voxel_size().x,f.voxel_size().y,f.metadata.channels[0].microscope.objectiveMagnification]
        if not np.allclose(calib(old),calib(survey)):
            raise ValueError("different geometry")
        def camera(f):
            return [s.strip() for s in f.text_info["capturing"].splitlines() if any(x in s for x in ["Exposure:","Binning:", "Gain:", "Sharpness:", "Scene Mode:","WB Red:","WB Blue:"])]
        if camera(old)!=camera(survey):raise ValueError("different camera settings")
        old_events=old.events(); new_events=survey.events()
        for row in rows:
            pt=int(row["point"])
            if pt not in (1,2,5):continue
            i=next(i for i,ix in enumerate(old.loop_indices) if ix["P"]==pt-1)
            j=next(i for i,ix in enumerate(survey.loop_indices) if ix["P"]==pt-1 and ix["Z"]==int(row["peak_plane_index"])-1)
            a=old.read_frame(i);b=survey.read_frame(j)
            e0=old_events[i];e1=new_events[j]
            z0=e0["Ti2 ZDrive [µm]"]; z1=e1["Ti2 ZDrive [µm]"]
            exp=e0["Camera 2 Exposure Time [ms]"]
            if e1["Camera 2 Exposure Time [ms]"]!=exp: raise ValueError("Exposure mismatch")
            delta=np.hypot(e0["X Coord [µm]"]-e1["X Coord [µm]"],e0["Y Coord [µm]"]-e1["Y Coord [µm]"])
            r,shift,interior=compare(coarse(a),coarse(b))
            if delta>1 or not interior or r<.7 or np.hypot(*shift)>8:
                raise ValueError(f"Field correspondence uncertain at {pt}: {delta}, {r}, {shift}")
            pix=old.voxel_size().x; half=round(65/pix)
            oldg=cv2.cvtColor(a,cv2.COLOR_BGR2GRAY);g=cv2.cvtColor(b,cv2.COLOR_BGR2GRAY)
            ratios=[]
            for u,v in OFFSETS:
                cx,cy=np.rint(np.array(g.shape[:2][::-1])/2+np.array([u,v])/pix).astype(int)
                box=np.s_[cy-half:cy+half,cx-half:cx+half]
                ratios.append(energy(oldg[box])/energy(g[box]))
            interpretation={
              1:"Three patches weakened at 4365.66; two strengthened. Mixed field evidence places the center near the peak without a single verified Z for the whole field.",
              2:"Four patches weakened by 28% or more at 4365.40; the fifth changed by under 1%. A local peak near the 4359.04 plane is supported across the separate runs.",
              5:"All five patches strengthened at 4365.34. A peak has not been bracketed; features are sharper at the higher measured Z."
            }[pt]
            row.update(independent_stationary_z_um=round(z0,2),independent_stationary_to_edge_sharpness_ratio=round(np.median(ratios),4),
                       independent_field_match_r=round(r,4),independent_assessment=interpretation)
            field_out.append(dict(point=pt,mark=row["mark"],survey_edge_z_um=round(z1,2),
                independent_frame_z_um=round(z0,2),exposure_ms=exp,
                xy_displacement_um=round(delta,3),pair_match_r=round(r,4),
                pair_match_dx_px=shift[0],pair_match_dy_px=shift[1],
                **{f"patch_{n+1}_ratio":round(val,4) for n,val in enumerate(ratios)},
                median_ratio=round(np.median(ratios),4),interpretation=interpretation))
    def write(path,values):
        fields=list(dict.fromkeys(k for r in values for k in r))
        with path.open("w",newline="",encoding="utf-8-sig") as file:
            wr=csv.DictWriter(file,fieldnames=fields);wr.writeheader();wr.writerows(values)
    write(review/"Independent-4365um-Fi3-comparison.csv",field_out)
    tmp=summary.with_suffix(".tmp");write(tmp,rows);os.replace(tmp,summary)
    lines=["Independent 10× brightfield comparison at the three stack boundaries","",
       "The 23-plane survey ended near Z 4359 µm. An earlier, independent stationary",
       "10× Fi3 run recorded the same centered XY fields around 4365 µm. Both used",
       "2880 × 2048 RGB, 220 ms exposure, 2× gain, the same calibrated pixel size,",
       "white balance, binning and camera sharpness. The same central and four",
       "surrounding 130 µm patches were used for both measurements. Each ratio is",
       "sharpness in the older frame divided by sharpness at the newer stack edge.",""]
    for x in field_out:
        lines.extend([f"P{x['point']}  {x['mark']}. Survey edge {x['survey_edge_z_um']:.2f} µm; independent frame {x['independent_frame_z_um']:.2f} µm.",
             f"  Median ratio {x['median_ratio']:.2f}. {x['interpretation']}",""])
    lines+=["The stationary frames may locate a turnover between runs. They are single",
            "observations with no sample on their far side, and the survey alone has no",
            "upper-side bracket for these marks. P3 and P4 retain their survey-verified",
            "interior centers. The original focus acceptance and XML decision are unchanged.","",
            "Stationary source: Runs/20261212_183551_808329_10x_light/10x_light.nd2",
            f"Survey source: {stack.name}",""]
    (review/"Independent-4365um-Fi3-comparison.txt").write_text("\n".join(lines),encoding="utf8")
    for pair in field_out: print(pair)


if __name__=="__main__":run(Path(sys.argv[1]))
