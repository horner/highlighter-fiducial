"""Compare the AX and NSPARC 488 nm profiles using the same fixed native tiles."""
import csv
import json
from pathlib import Path
import sys

import cv2
import nd2
import numpy as np

from raw_field_profiles import summarize_curve


def read_profile(folder, label, band, bright, dim):
    qc = folder/(label+"-QC")
    result=json.loads((qc/"field-and-patches.json").read_text(encoding="utf-8"))
    with (qc/"field-and-patches.csv").open(encoding="utf-8",newline="") as f:
        rows=[r for r in csv.DictReader(f) if r["band"]==band]
    z=np.array([float(r["stage_z_um"]) for r in rows])
    tiles=np.array([[float(r["raw_tile_"+str(i)]) for i in range(1,65)] for r in rows])
    dim_mean=tiles[:,dim].mean(axis=1)
    local=tiles[:,bright]-dim_mean[:,None]
    curve=local.mean(axis=1)
    maxima=z[np.argmax(local,axis=0)]
    desc=dict(**summarize_curve(z,curve),median_individual_peak_z_um=float(np.median(maxima)),
              individual_peak_z_range_um=[float(min(maxima)),float(max(maxima))],
              individual_peak_z_um=maxima.tolist(),stage_xy_um=result["stage_xy_um"])
    with nd2.ND2File(result["source"]) as f:
        cc=[c.channel.name for c in f.metadata.channels].index(band)
        ev=f.events()
        match=min(ev,key=lambda e:abs(float(e["Z Coord [µm]"])-2055.5))
        raw=np.squeeze(f.read_frame(int(match["Index"])))
        image=(raw[cc] if raw.ndim==3 else raw).astype(np.float32)
        desc["field_comparison_stage_z_um"]=float(match["Z Coord [µm]"])
        desc["pixel_um"]=f.voxel_size().x
    table=[dict(detector=label,stage_z_um=float(x),bright_mean_counts=float(b),
                dim_mean_counts=float(d),net_counts=float(v),net_percent_of_peak=float(100*v/curve.max()))
           for x,b,d,v in zip(z,tiles[:,bright].mean(axis=1),dim_mean,curve)]
    return desc,image,table


def compare(folder):
    source=json.loads((folder/"NSPARC-QC/field-and-patches.json").read_text(encoding="utf-8"))["bands"]["FITC"]
    bright=np.array(source["bright_tiles_one_based"])-1
    dim=np.array(source["dim_tiles_one_based"])-1
    summary,images,rows={},{},[]
    for label,band in (("NSPARC","FITC"),("AX","GFP")):
        summary[label],images[label],data=read_profile(folder,label,band,bright,dim)
        rows.extend(data)
    assert np.allclose(summary["AX"]["stage_xy_um"],summary["NSPARC"]["stage_xy_um"],atol=.2)
    assert abs(summary["AX"]["pixel_um"]-summary["NSPARC"]["pixel_um"])<.001
    a,b=[images[k] for k in ("NSPARC","AX")]
    # Band-pass texture gives a field landmark check less sensitive to gain and background.
    a,b=[cv2.GaussianBlur(im,(0,0),1.5)-cv2.GaussianBlur(im,(0,0),15) for im in (a,b)]
    r=float(np.corrcoef(a.ravel(),b.ravel())[0,1])
    window=cv2.createHanningWindow((a.shape[1],a.shape[0]),cv2.CV_32F)
    shift,quality=cv2.phaseCorrelate(a,b,window)
    report=dict(method="Identical 16 bright and 16 dim, 64 by 64 native-pixel tiles prespecified in the NSPARC FITC profile, applied without shifting on both detectors at the same recorded stage XY and pixel calibration. Width uses linear interpolation between samples about half of the measured peak contrast.",
                bright_tiles_one_based=(bright+1).tolist(),dim_tiles_one_based=(dim+1).tolist(),profiles=summary,
                field_registration=dict(unshifted_bandpass_pearson_r=r,nsparc_to_ax_shift_estimate_native_xy_pixels=shift,
                                        phase_correlation_response=quality,filter_gaussian_sigmas_pixels=[1.5,15]))
    dest=folder/"AX-QC"
    (dest/"matched-488-profiles.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    with (dest/"matched-488-profiles.csv").open("w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(json.dumps(report))


if __name__=="__main__":
    compare(Path(sys.argv[1]))
