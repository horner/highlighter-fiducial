"""Offline calibration, landmark, axial-profile and endpoint checks for a fresh P3 488 nm Z-stack."""
from pathlib import Path
import argparse
import csv
import json
import re

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import nd2
import numpy as np


ARCHIVE = Path(__file__).resolve().parents[2] / "outputs" / "Surface-series" / "Runs"
REF = {
    "AX": ARCHIVE / "20261212_192213_249714_10x_ax" / "10x_ax.nd2",
    "NSPARC": ARCHIVE / "20261212_191602_762289_10x_nsparc" / "10x_nsparc.nd2",
}
TARGET_XY = [5468.9, 5014.4]
BAND = (slice(128, 384), slice(208, 304))
OFF = (slice(128, 384), slice(32, 128))
REQUIRED_CONSECUTIVE = 3


def require(ok, message):
    if not ok:
        raise ValueError(message)


def image_for(frame, channel, n_channels):
    if frame.ndim == 2 and n_channels == 1:
        return frame
    if frame.ndim == 3 and frame.shape[0] == n_channels:
        return frame[channel]
    raise ValueError(f"Unexpected ND2 frame shape {frame.shape} for {n_channels} channels")


def load_stack(path, select_archived_p3=False):
    with nd2.ND2File(path) as f:
        channels = f.metadata.channels
        hits = [i for i,c in enumerate(channels) if c.channel.excitationLambdaNm == 488
                and "transmitDetector" not in c.microscope.modalityFlags]
        require(len(hits) == 1, "Exactly one fluorescence 488 excitation channel is required.")
        ci = hits[0]
        channel = channels[ci]
        require(abs(channel.microscope.objectiveMagnification - 10) < .05, "Wrong objective.")
        require(f.sizes["Y"] == 512 and f.sizes["X"] == 512, "Wrong image size.")
        require(abs(f.voxel_size().x-3.4363226353) < .002 and abs(f.voxel_size().y-3.4363226353) < .002,
                "Wrong physical XY sampling or zoom.")
        require(channel.volume.bitsPerComponentSignificant == 12, "Expected 12 significant bits.")
        mode = set(re.findall(r"Detector mode:\s*([^\r\n]+)", f.text_info.get("capturing","")))
        if mode == {"NSPARC"}:
            detector = "NSPARC"
        elif mode == {"Multi-Channel"} or ("gaasp" in channel.microscope.modalityFlags and "NSPARC" not in mode):
            detector = "AX"
        else:
            raise ValueError(f"Cannot identify detector mode in metadata: {mode}")
        rows, images, powers, gains = [], [], set(), set()
        events = {int(e["Index"]):e for e in f.events() if "Index" in e}
        require(select_archived_p3 or f.sizes.get("P",1)==1,"Unexpected multipoint acquisition.")
        require(f.sizes.get("T",1)==1, "Unexpected time series.")
        for i,coords in enumerate(f.loop_indices):
            if select_archived_p3 and coords.get("P") != 2:
                continue
            ev = events[i]
            xy = [float(ev[k+" Coord [µm]"]) for k in "XY"]
            require(np.max(np.abs(np.array(xy)-TARGET_XY)) <= 1, f"Wrong stage XY in frame {i}: {xy}")
            im = image_for(f.read_frame(i),ci,len(channels))
            require(im.shape==(512,512) and im.dtype==np.uint16 and im.max()<=4095, "Invalid stored pixels.")
            require(np.any(im), f"All-zero raw frame {i}; detector status is ambiguous.")
            z = float(ev["Z Coord [µm]"])
            require(np.isfinite([*xy,z]).all(), f"Missing stage-readback coordinates in frame {i}")
            images.append(im.copy())
            rows.append(dict(native_frame_index=i, acquisition_plane=len(rows)+1, ti2_z_um=round(z,2),
                             stage_x_um=round(xy[0],2),stage_y_um=round(xy[1],2)))
            for suffix,observed in [(" - Laser Power [%]",powers),(" - Gain [%]",gains)]:
                val = ev.get(channel.channel.name + suffix)
                if val is not None:
                    observed.add(float(val))
        require(len(rows)==f.sizes.get("Z",1), "Inconsistent number of Z planes vs. native dimension.")
        require(len(rows)>=3, "At least three measured planes required.")
        z = np.array([r["ti2_z_um"] for r in rows])
        dz = np.diff(z)
        require(np.all(dz>0) or np.all(dz<0), "Nonmonotonic/duplicate measured Z.")
        capture = "\n".join(f.text_info.get("capturing","").splitlines())
        powered = re.findall(r"Laser ([0-9]+) nm:?\s*(?:Laser Port:[^\n]+\s*)?Enabled\s*Power:\s*([\d.]+)",capture)
        enabled = sorted({(int(w),float(p)) for w,p in powered if float(p)>0})
        component = re.search(r"Component "+re.escape(channel.channel.name)+r":(.*?)(?=\n\s*(?:Component [^:\n]+:|Scan Area:|TD:)|\Z)",
                              capture,flags=re.S)
        target_text=component.group(1) if component else ""
        emission=re.search(r"Emission Range:\s*(\d+) nm\s*-\s*(\d+) nm",target_text)
        gain=re.search(r"\bGain:\s*([\d.]+)",target_text)
        settings = dict(detector=detector, native_channels=[c.channel.name for c in channels],
                        fluorescence_channels=[c.channel.name for c in channels if "transmitDetector" not in c.microscope.modalityFlags],
                        target_channel=channel.channel.name, detector_modes=sorted(mode), pixel_um=f.voxel_size().x,
                        numerical_aperture=channel.microscope.objectiveNumericalAperture,
                        event_power_percent=sorted(powers), event_gain_percent=sorted(gains),
                        enabled_lasers_nm_power_pct=enabled,
                        dwell_time_usec=sorted(set(float(v) for v in re.findall(r"Dwell Time:\s*([\d.]+)\s*usec",capture))),
                        emission_nm=[int(v) for v in emission.groups()] if emission else None,
                        target_gain_percent=float(gain.group(1)) if gain else None)
    if dz[0]<0:
        rows.reverse();images.reverse()
    return rows,np.stack(images),settings


def patch_means(roi):
    return roi.reshape(8,32,3,32).mean((1,3)).ravel()


def intensity_rows(rows,images):
    for rank,(row,image) in enumerate(zip(rows,images),1):
        fg,bg = image[BAND],image[OFF]
        fi,bi = patch_means(fg),patch_means(bg)
        threshold = np.percentile(bi,95)
        n_high = int((fi>threshold).sum())
        row.update(plane_in_increasing_z=rank,ink_counts=fg.mean(),reference_counts=bg.mean(),
                   net_counts=fg.mean()-bg.mean(),reference_patch_sd_counts=bi.std(ddof=1),
                   reference_patch_p95_counts=threshold,reference_patch_max_counts=bi.max(),
                   stripe_patches_above_reference_p95=n_high,
                   compatible_with_reference=bool(fg.mean()<=threshold and n_high<=3),
                   ink_saturated_fraction=(fg==4095).mean(), image_saturated_fraction=(image==4095).mean())


def corr(a,b):
    a=a.ravel().astype(float);b=b.ravel().astype(float)
    return float(np.corrcoef(a,b)[0,1]) if a.std()>0 and b.std()>0 else 0.


def texture_plane(im):
    a=np.log1p(im.astype(np.float32))
    return cv2.GaussianBlur(a,(0,0),1)-cv2.GaussianBlur(a,(0,0),7)


def landmark(rows,images,detector):
    old,archive,_=load_stack(REF[detector],True)
    z=np.array([r["ti2_z_um"] for r in rows]);rz=np.array([r["ti2_z_um"] for r in old])
    # Use only near-focus planes, paired by physical stage Z. Correlation uses unshifted field texture.
    candidates=[]
    for i,zz in enumerate(z):
        j=int(np.argmin(abs(rz-zz)))
        if abs(zz-4294)>8.1 or abs(rz[j]-zz)>2.2:
            continue
        a=texture_plane(images[i])[8:-8,8:-8];b=texture_plane(archive[j])[8:-8,8:-8]
        candidates.append(dict(new_plane=i+1,archive_plane=j+1,new_z=zz,archive_z=rz[j],
                               raw_full_field_r=corr(images[i],archive[j]),unshifted_texture_r=corr(a,b)))
    if not candidates:
        return {"status":"No near-focus overlap for image registration","candidate_pairs":[]}
    best=max(candidates,key=lambda r:r["unshifted_texture_r"])
    return {"status":"matched" if best["unshifted_texture_r"]>=.70 else "inconclusive",
            "best":best,"candidate_pairs":candidates}


def cutoff(direction,idx,rows,peak,half):
    # Stop if there is an unsampled gap. Keep the first outward crossing only.
    z=np.array([r["ti2_z_um"] for r in rows])
    spacing=float(np.median(np.diff(z)))
    prev=peak; consecutive=[peak] if rows[peak]["compatible_with_reference"] else []
    run_start=peak if consecutive else None
    cross=None;qualifying=None
    for k in idx:
        if abs(z[k]-z[prev]) > 1.5*spacing+.1:
            break
        a,b=rows[prev]["net_counts"],rows[k]["net_counts"]
        if cross is None and a>=half and b<=half and a!=b:
            cross=float(z[prev]+(z[k]-z[prev])*(half-a)/(b-a))
        if rows[k]["compatible_with_reference"]:
            if not consecutive:run_start=k
            consecutive.append(k)
            if len(consecutive)==REQUIRED_CONSECUTIVE and qualifying is None:
                nearer=run_start-direction
                qualifying=dict(first_compatible_z_um=z[run_start],
                                nearer_noncompatible_z_um=z[nearer] if 0<=nearer<len(z) and not rows[nearer]["compatible_with_reference"] else None,
                                three_plane_indices=[i+1 for i in consecutive],
                                three_z_um=[z[i] for i in consecutive])
        else:
            consecutive=[]
        prev=k
    if qualifying:
        start=qualifying["three_plane_indices"][0]-1
        remaining=list(range(start, len(rows) if direction==1 else -1,direction))
        qualifying["any_farther_plane_above_rule"]=any(not rows[k]["compatible_with_reference"] for k in remaining)
    return {"half_maximum_z_um":cross,"background_run":qualifying}


def plot(rows,images,peak,summary,out):
    z=np.array([r["ti2_z_um"] for r in rows]);net=np.array([r["net_counts"] for r in rows])
    fig=plt.figure(figsize=(10.6,7.3),layout="constrained")
    grid=fig.add_gridspec(2,3,height_ratios=[1.4,1])
    ax=fig.add_subplot(grid[0,:])
    ax.plot(z,net,".-",color="#087971",lw=1.5,ms=5,label="Ink mean minus same-plane reference")
    threshold=[r["reference_patch_p95_counts"]-r["reference_counts"] for r in rows]
    ax.plot(z,threshold,"--",color="#697786",lw=1.25,label="Reference patch 95th percentile above mean")
    if "peak_reference" not in summary:
        ax.axhline(net[peak]/2,color="#a37035",ls=":",label="Half peak")
    for side in ("lower","upper"):
        result=summary[side]
        if result["half_maximum_z_um"] is not None:
            ax.plot(result["half_maximum_z_um"],net[peak]/2,"+",ms=11,color="#744e2d")
        if result["background_run"] is not None:
            ax.axvline(result["background_run"]["first_compatible_z_um"],color="#617eac",ls="--",lw=1)
    ax.set(title=f"Graffiti yellow at 488 nm · {summary['detector']} · {len(rows)} planes",
           xlabel="Measured Ti2 Z (µm)",ylabel="Mean detector counts above reference")
    ax.legend(frameon=False,fontsize=8);ax.spines[["right","top"]].set_visible(False);ax.ticklabel_format(useOffset=False,axis="x")
    black=0 if summary["detector"]=="NSPARC" else 50
    white=912 if summary["detector"]=="NSPARC" else 1825
    center=(peak,"Peak") if "peak_reference" not in summary else (len(rows)//2,"Middle of scout")
    for col,(k,label) in enumerate(((0,"Lowest Z"),center,(len(rows)-1,"Highest Z"))):
        panel=fig.add_subplot(grid[1,col]);im=np.clip((images[k].astype(float)-black)/(white-black),0,1)**(1/1.4)
        panel.imshow(im,cmap="gray",vmin=0,vmax=1,interpolation="nearest");panel.axis("off")
        for x,color,style in [(208,"#ffaf48","solid"),(32,"#55d9df","dashed")]:
            panel.add_patch(Rectangle((x-.5,127.5),96,256,lw=1.1,ls=style,fill=False,edgecolor=color))
        panel.set_title(f"{label} · {z[k]:.2f} µm\nPlane {k+1} · net {net[k]:.1f}",fontsize=9)
    fig.savefig(out,dpi=165,facecolor="white");plt.close(fig)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("nd2",type=Path);ap.add_argument("--out",type=Path,required=True)
    for cmd in ("step","low","high"):
        ap.add_argument("--expect-"+cmd,type=float)
    ap.add_argument("--expect-count",type=int)
    ap.add_argument("--expect-detector",choices=["AX","NSPARC"])
    ap.add_argument("--require-only-488",action="store_true")
    ap.add_argument("--peak-reference",type=Path,help="Earlier matched in-focus summary for a tail-only scout")
    args=ap.parse_args()
    rows,images,meta=load_stack(args.nd2)
    z=np.array([r["ti2_z_um"] for r in rows]);spacing=np.diff(z)
    require(args.expect_count is None or len(z)==args.expect_count,"Unexpected plane count")
    for val,actual in [(args.expect_low,z[0]),(args.expect_high,z[-1]),(args.expect_step,spacing)]:
        if val is not None:require(np.max(abs(actual-val))<=.3,f"Measured sampling disagrees with {val}")
    require(args.expect_detector is None or meta["detector"]==args.expect_detector,"Unexpected detector")
    if args.require_only_488:
        require(meta["fluorescence_channels"]==[meta["target_channel"]] and
                {w for w,_ in meta["enabled_lasers_nm_power_pct"]}=={488},
                "File does not verify 488-only fluorescence excitation or storage.")
    require(np.max(abs(spacing-np.median(spacing))) <= max(.3,.1*np.median(spacing)),
            "Irregular measured Z spacing or missing planes.")
    intensity_rows(rows,images)
    net=np.array([r["net_counts"] for r in rows]);peak=int(np.argmax(net))
    for row in rows:
        row["percent_of_measured_peak"]=float(row["net_counts"]/net[peak]*100) if net[peak]>0 else None
    match=landmark(rows,images,meta["detector"])
    summary=dict(**meta,source=str(args.nd2.resolve()),plane_count=len(rows),z_low_um=z[0],z_high_um=z[-1],
                 median_step_um=np.median(spacing),actual_step_range_um=[spacing.min(),spacing.max()],
                 reference_file=str(REF[meta["detector"]].resolve()),landmark=match,
                 ink_roi_zero_based_inclusive="x 208–303; y 128–383",reference_roi_zero_based_inclusive="x 32–127; y 128–383",
                 threshold="Ink mean <= 95th percentile of 24 same-plane 32x32 reference patch means, and at most 3 of 24 ink patch means above that cutoff; three consecutive planes required.",
                 peak_plane=peak+1,peak_z_um=z[peak],peak_net_counts=net[peak])
    summary["lower"]=cutoff(-1,range(peak-1,-1,-1),rows,peak,net[peak]/2)
    summary["upper"]=cutoff(1,range(peak+1,len(rows)),rows,peak,net[peak]/2)
    lo=summary["lower"]["half_maximum_z_um"];hi=summary["upper"]["half_maximum_z_um"]
    summary["apparent_fwhm_um"]=None if lo is None or hi is None else hi-lo
    for side,k in [("lowest",0),("highest",-1)]:
        summary[side+"_plane"]={col:rows[k][col] for col in ("ti2_z_um","ink_counts","reference_counts","net_counts","percent_of_measured_peak","compatible_with_reference","stripe_patches_above_reference_p95")}
    summary["peak_at_scan_edge"]=peak in (0,len(rows)-1)
    if args.peak_reference:
        ref=json.loads(args.peak_reference.read_text(encoding="utf8"))
        for key in ("detector","target_channel","pixel_um","numerical_aperture","enabled_lasers_nm_power_pct",
                    "dwell_time_usec","emission_nm","target_gain_percent"):
            require(json.dumps(ref[key])==json.dumps(meta[key]),f"Tail scout settings differ for {key}")
        require(ref["landmark"]["status"]=="matched" and not ref["peak_at_scan_edge"],"Unconfirmed reference peak.")
        require(z[-1] < ref["peak_z_um"] or z[0] > ref["peak_z_um"], "Tail-only scout overlaps reference focus.")
        side="lower" if z[-1]<ref["peak_z_um"] else "upper"
        direction=-1 if side=="lower" else 1
        start=len(rows)-1 if side=="lower" else 0
        other="upper" if side=="lower" else "lower"
        summary[side]=cutoff(direction,range(start+direction,-1 if side=="lower" else len(rows),direction),
                             rows,start,ref["peak_net_counts"]/2)
        summary[other]={"half_maximum_z_um":None,"background_run":None}
        summary["apparent_fwhm_um"]=None
        for r in rows:
            r["percent_of_reference_peak"]=100*r["net_counts"]/ref["peak_net_counts"]
        for label,i in [("lowest",-len(rows)),("highest",-1)]:
            summary[label+"_plane"]["percent_of_reference_peak"]=rows[i]["percent_of_reference_peak"]
        summary["peak_reference"]={"file":str(args.peak_reference.resolve()),"peak_z_um":ref["peak_z_um"],
                                   "peak_net_counts":ref["peak_net_counts"],"measured_side":side}
        with (args.peak_reference.parent/"extended-488-planes.csv").open(encoding="utf8") as fh:
            old=list(csv.DictReader(fh))
        refz=np.array([float(r["ti2_z_um"]) for r in old]);overlap=[]
        for row in rows:
            j=int(np.argmin(np.abs(refz-row["ti2_z_um"])))
            if abs(refz[j]-row["ti2_z_um"])<=.3:
                overlap.append({"scout_z_um":row["ti2_z_um"],"scout_net_counts":row["net_counts"],
                                "reference_z_um":refz[j],"reference_net_counts":float(old[j]["net_counts"])})
        summary["peak_reference"]["overlapping_planes"]=overlap
    args.out.mkdir(parents=True,exist_ok=True)
    with (args.out/"extended-488-planes.csv").open("w",newline="",encoding="utf8") as fh:
        w=csv.DictWriter(fh,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    (args.out/"extended-488-summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf8")
    plot(rows,images,peak,summary,args.out/"extended-488-profile.png")
    print(json.dumps({k:summary[k] for k in ("detector","plane_count","z_low_um","z_high_um","peak_plane","peak_z_um","apparent_fwhm_um","lowest_plane","highest_plane","lower","upper")},ensure_ascii=True,indent=2))
    print("Field registration:",match["status"])


if __name__=="__main__":
    main()
