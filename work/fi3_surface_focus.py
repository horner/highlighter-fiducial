"""Offline focus/relocation check for a completed, single-channel Fi3 Z survey."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

import cv2
import nd2
import numpy as np
from PIL import Image, ImageDraw


def gray(frame):
    if frame.ndim == 2:
        return frame
    if frame.ndim == 3 and frame.shape[-1] in (3,4):
        return cv2.cvtColor(frame[:,:,:3], cv2.COLOR_BGR2GRAY)
    if frame.ndim == 3 and frame.shape[0] == 1:
        return frame[0]
    raise ValueError(f"Expected a grayscale or RGB Fi3 frame; found {frame.shape}")


def geometry(ch, event, width, height):
    vol = ch.volume
    if not all(vol.axesCalibrated[:2]) or vol.cameraTransformationMatrix is None:
        raise ValueError("No calibrated pixel-to-stage transformation on this frame.")
    # Nikon stage-axis convention for this Fi3, also used by fi3_local_contrast.py.
    mat = np.diag([1.,-1.]) @ np.array(vol.cameraTransformationMatrix).reshape(2,2) @ np.diag(vol.axesCalibration[:2])
    xy = np.array([event.get("X Coord [µm]", ch.position.stagePositionUm.x),
                   event.get("Y Coord [µm]", ch.position.stagePositionUm.y)])
    midpoint = np.array([width/2.,height/2.])
    return xy,mat,midpoint


def patch_at(gray_image,geometry_,target,roi_um):
    xy,mat,mid = geometry_
    h,w = gray_image.shape
    center = np.rint(mid + np.linalg.solve(mat,target-xy)).astype(int)
    cal = np.linalg.norm(mat,axis=0)
    halves = np.maximum(8,np.minimum(np.rint(.5*roi_um/cal), np.asarray([w,h])*.35)).astype(int)
    has_ink_reference = np.all(center-halves >= 0) and np.all(center+halves <= [w,h])
    if not has_ink_reference:
        center = np.rint(mid).astype(int)
    x,y = center
    hx,hy = halves
    return gray_image[y-hy:y+hy,x-hx:x+hx], center, bool(has_ink_reference)


def score(image):
    # Average gradients of the smoothed intensity divided by the average brightness.
    # Use common illumination settings within one stack. Avoid using exposure-to-
    # exposure changes or raw fluorescence for focus on a strongly colored disk.
    im = image.astype(np.float32)
    brightness = max(float(np.mean(im)),1.)
    smooth = cv2.GaussianBlur(im / brightness,(0,0),1.25)
    dx = cv2.Sobel(smooth,cv2.CV_32F,1,0,ksize=3)
    dy = cv2.Sobel(smooth,cv2.CV_32F,0,1,ksize=3)
    energy = (dx*dx + dy*dy)[3:-3,3:-3]
    hh,ww=energy.shape
    regions=[energy[:hh//2,:ww//2],energy[:hh//2,ww//2:],
             energy[hh//2:,:ww//2],energy[hh//2:,ww//2:]]
    return float(energy.mean()), [float(part.mean()) for part in regions]


def reference_comparison(prior,prior_index,img,geom,center):
    """Compare measured and reference crops on the old pixel grid in stage space."""
    ref_seq = next(i for i,idx in enumerate(prior.loop_indices) if idx.get("P",0)==prior_index)
    ref = gray(prior.read_frame(ref_seq))
    yx = ref.shape
    prevxy,prevmat,prevmid = geometry(prior.frame_metadata(ref_seq).channels[0],{},yx[1],yx[0])
    xy,mat,mid=geom
    target_xy = xy+mat@(center-mid)
    ref_center=np.rint(prevmid+np.linalg.solve(prevmat,target_xy-prevxy)).astype(int)
    relative=np.linalg.solve(mat,prevmat)
    # The current crop is centered at 'center' in raw survey pixel coordinates.
    scale=max(np.linalg.svd(relative,compute_uv=False))
    half = min(100,int(min(img.shape[:2])/(2*np.sqrt(2)*scale))-2)
    rx,ry=ref_center
    margin=110
    if half < 16 or min(rx,ry,yx[1]-1-rx,yx[0]-1-ry)<half+margin:
        return {"prior_comparison":"insufficient shared image area"}
    # For current images finer than the old pixel, smooth before sampling them.
    image=img.astype(np.float32)
    if scale>1.3:
        image=cv2.GaussianBlur(image,(0,0),.5*scale)
    gy,gx=np.mgrid[-half:half,-half:half]
    ref_stage_offset=prevxy+prevmat@(ref_center-prevmid)-target_xy
    delta=np.linalg.solve(mat,ref_stage_offset)+[img.shape[1]/2,img.shape[0]/2]
    map_x=(relative[0,0]*gx+relative[0,1]*gy+delta[0]).astype(np.float32)
    map_y=(relative[1,0]*gx+relative[1,1]*gy+delta[1]).astype(np.float32)
    sampled=cv2.remap(image,map_x,map_y,cv2.INTER_LINEAR)
    space=ref[ry-half-margin:ry+half+margin,rx-half-margin:rx+half+margin].astype(np.float32)
    def bandpass(a):
        return cv2.GaussianBlur(a,(0,0),3.5)-cv2.GaussianBlur(a,(0,0),16.)
    if np.std(bandpass(sampled))<1e-6 or np.std(bandpass(space))<1e-6:
        return {"prior_comparison":"no texture in common patch"}
    corr=cv2.matchTemplate(bandpass(space),bandpass(sampled),cv2.TM_CCOEFF_NORMED)
    iy,ix=np.unravel_index(np.argmax(corr),corr.shape)
    shifted=np.hypot(*np.ogrid[-margin:margin+1,-margin:margin+1])
    remote=np.quantile(corr[shifted>=65],.95)
    interior=(0<ix<2*margin and 0<iy<2*margin)
    peak=float(corr[iy,ix])
    fits=interior and peak>=.45 and peak>remote+.10
    return dict(prior_comparison="prior texture match" if fits else "visual comparison needed",
                prior_peak_r=round(peak,3),prior_nominal_r=round(float(corr[margin,margin]),3),
                prior_far_offset_95pct=round(float(remote),3),prior_image_side_px=2*half,
                offset_in_prior_image_x_px=int(ix-margin),offset_in_prior_image_y_px=int(iy-margin))


def write_csv(path,rows):
    keys=list(dict.fromkeys(k for row in rows for k in row))
    with path.open("w",newline="",encoding="utf-8-sig") as file:
        w=csv.DictWriter(file,fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("survey",type=Path)
    ap.add_argument("--point",type=int,choices=range(1,6),help="Original point ID for an unlabeled single-position survey")
    ap.add_argument("--reference",type=Path,default=Path("outputs/Optical_Fi3.nd2"))
    ap.add_argument("--regions",type=Path,default=Path("outputs/Fi3-reference-regions.csv"))
    ap.add_argument("--out",type=Path,required=True)
    ap.add_argument("--roi-um",type=float,default=215)
    a=ap.parse_args()
    a.out.mkdir(parents=True,exist_ok=True)
    with a.regions.open(encoding="utf-8-sig") as stream:
        refs={int(r["point"]):r for r in csv.DictReader(stream) if r["region"]=="visible ink"}
    labels={p:np.array([float(r["stage_x_mm"]),float(r["stage_y_mm"])])*1000 for p,r in refs.items()}
    profiles=[]; groups=defaultdict(list); summary=[]; thumbnails=[]
    with nd2.ND2File(a.survey) as f, nd2.ND2File(a.reference) as prior:
        sizes=f.sizes
        if sizes.get("T",1)>1 or sizes.get("C",1)>1 or (a.point and sizes.get("P",1)>1):
            raise ValueError(f"Expected single-channel survey with one timepoint; --point is for one position. Found {sizes}")
        events={e["Index"]:e for e in f.events() if "Index" in e}
        prior_pos={idx.get("P",0)+1:np.array(prior.frame_metadata(i).channels[0].position.stagePositionUm[:2]) for i,idx in enumerate(prior.loop_indices)}
        for seq, idx in enumerate(f.loop_indices):
            im=gray(f.read_frame(seq))
            ch=f.frame_metadata(seq).channels[0]; e=events.get(seq,{})
            geom=geometry(ch,e,im.shape[1],im.shape[0])
            distances={p:min(np.linalg.norm(geom[0]-labels[p]),np.linalg.norm(geom[0]-prior_pos[p])) for p in refs}
            p=a.point or min(distances,key=distances.get)
            if not a.point and distances[p]>650:
                raise ValueError(f"Unrecognized position {geom[0]} beyond old reference coordinates. Supply --point for a single-position stack.")
            crop,center,at_ref=patch_at(im,geom,labels[p],a.roi_um)
            total,sub=score(crop)
            z=e.get("Z Coord [µm]",ch.position.stagePositionUm.z)
            row=dict(point=p,label=refs[p]["ink_label"],nd_point=idx.get("P",0)+1,z_index=idx.get("Z",0)+1,
               z_um=z,focus_energy=total,q1=sub[0],q2=sub[1],q3=sub[2],q4=sub[3],center_x_px=int(center[0]),
               center_y_px=int(center[1]),roi_width_px=crop.shape[1],roi_height_px=crop.shape[0],
               center_source="prior ink patch" if at_ref else "field center; reference ink patch outside",
               objective_x=ch.microscope.objectiveMagnification,stage_x_um=geom[0][0],stage_y_um=geom[0][1],sequence=seq)
            profiles.append(row);groups[(p,row["nd_point"])].append(row)
        for (p,npidx),rows in groups.items():
            rows.sort(key=lambda row:row["z_index"])
            if [row["z_index"] for row in rows] != list(range(1, sizes.get("Z",1)+1)):
                raise ValueError(f"Missing or repeated plane in P{p}")
            energies=np.array([r["focus_energy"] for r in rows]); peak=int(np.argmax(energies))
            r=rows[peak]; n=len(rows); agreement=sum(abs(np.argmax([b[k] for b in rows])-peak)<=1 for k in ("q1","q2","q3","q4"))
            ratio=max(energies[0],energies[-1])/max(energies[peak],1e-12)
            if n<3: flag="insufficient Z planes"
            elif 0 in (peak,n-1-peak): flag="edge peak; surface not bracketed"
            elif ratio>.90: flag="shallow peak; inspect through-focus images"
            elif agreement<3: flag="inconsistent subregions; inspect surface tilt or detail"
            else: flag="interior candidate"
            im=gray(f.read_frame(r["sequence"]))
            ch=f.frame_metadata(r["sequence"]).channels[0]
            geom=geometry(ch,events.get(r["sequence"],{}),im.shape[1],im.shape[0])
            crop,center,_=patch_at(im,geom,labels[p],a.roi_um)
            match=reference_comparison(prior,p-1,crop,geom,center)
            summary.append(dict(point=p,label=r["label"],nd_point=npidx,objective_x=r["objective_x"],
                peak_z_um=r["z_um"],focus_status=flag,z_count=n,peak_index_1based=peak+1,
                bracketed_candidate_z_um=r["z_um"] if flag=="interior candidate" else None,
                start_z_um=rows[0]["z_um"],end_z_um=rows[-1]["z_um"],quadrants_within_one_step=int(agreement),
                strongest_end_over_peak=round(ratio,3),center_source=r["center_source"],**match))
            group=[]
            limits=np.percentile(crop,[1,99]); span=max(limits[1]-limits[0],1)
            for i in [0,peak,n-1]:
                meta=rows[i]
                view=gray(f.read_frame(meta["sequence"]))
                view,_,_=patch_at(view,geom,labels[p],a.roi_um)
                display=np.uint8(np.clip((view.astype(np.float32)-limits[0])/span,0,1)*255)
                thumb=Image.fromarray(display).resize((180,180))
                group.append((thumb,f"P{p}  plane {i+1}  {meta['z_um']:.2f} um"))
            thumbnails.append(group)
    write_csv(a.out/(a.survey.stem+"-surface-centers.csv"),summary)
    write_csv(a.out/(a.survey.stem+"-fi3-profiles.csv"),profiles)
    overview=Image.new("RGB",(3*188,len(thumbnails)*210),"white"); draw=ImageDraw.Draw(overview)
    for i,group in enumerate(thumbnails):
        for j,(thumb,title) in enumerate(group):
            x=j*188; y=i*210
            draw.text((x+2,y+2),title,fill="black")
            overview.paste(thumb,(x+2,y+22))
    overview.save(a.out/(a.survey.stem+"-start-peak-end.png"))
    for s in summary:
        print(f"P{s['point']} {s['objective_x']}x peak {s['peak_z_um']:.2f} um; {s['focus_status']}; {s['center_source']}; {s['prior_comparison']}")


if __name__=="__main__":
    main()
