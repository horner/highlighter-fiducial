"""Assess a fixed 10x Fi3 P3 focus sweep directly from standalone ND2 snapshots."""
import argparse,csv
from pathlib import Path

import cv2
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
import nd2
import numpy as np


ROOT=Path("outputs/Surface-series")
INITIAL=ROOT/"Recovery-10x/P3-Fi3-at-recovery-Z.nd2"
REFERENCE=ROOT/"Runs/20261212_183551_808329_10x_light/10x_light.nd2"
NAMES=["BIC green","BIC yellow","Graffiti yellow","Graffiti green","Sharpie green"]
XY=np.array([5468.91,5014.42])
# Physical (µm) offsets along the saved camera-frame axes. The central and four
# surrounding crops all lie inside the 10x P3 field, spanning 500 µm in X.
OFFSETS=[(0,0),(-180,-115),(180,-115),(-180,115),(180,115)]


def info(f,seq):
    ch=f.frame_metadata(seq).channels[0]
    e=next((e for e in f.events() if e.get("Index")==seq),{})
    xy=np.array([e.get("X Coord [µm]",ch.position.stagePositionUm.x),e.get("Y Coord [µm]",ch.position.stagePositionUm.y)])
    z=e.get("Ti2 ZDrive [µm]",e.get("Z Coord [µm]",ch.position.stagePositionUm.z))
    return xy,z,ch,e


def coarse(im):
    # Fixed downsampling, common BGR bandpass and illumination correction.
    small=cv2.resize(im,(360,256),interpolation=cv2.INTER_AREA).astype(np.float32)
    return cv2.GaussianBlur(small,(0,0),.85)-cv2.GaussianBlur(small,(0,0),5)


def compare(template,im):
    x,y=88,55; w,h=184,146
    dx,dy=12,12
    cut=template[y:y+h,x:x+w]
    area=im[y-dy:y+h+dy,x-dx:x+w+dx]
    cc=cv2.matchTemplate(area,cut,cv2.TM_CCOEFF_NORMED)
    iy,ix=np.unravel_index(np.argmax(cc),cc.shape)
    return float(cc[iy,ix]),((int(ix)-dx)*8,(int(iy)-dy)*8), bool(0<ix<2*dx and 0<iy<2*dy)


def energy(g):
    # Illumination-normalized Tenengrad, with Gaussian smoothing against noise.
    norm=g.astype(np.float32)/np.float32(max(np.mean(g),1))
    smooth=cv2.GaussianBlur(norm,(0,0),1.3)
    dx=cv2.Sobel(smooth,cv2.CV_32F,1,0,ksize=3)
    dy=cv2.Sobel(smooth,cv2.CV_32F,0,1,ksize=3)
    return float(np.mean((dx*dx+dy*dy)[4:-4,4:-4]))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("targets",nargs="+",type=Path,help="lists of saved ND2s or sweep directories")
    ap.add_argument("--initial",type=Path,default=INITIAL);ap.add_argument("--ref",type=Path,default=REFERENCE)
    ap.add_argument("--png",type=Path,default=ROOT/"Recovery-10x/P3-Fi3-focus-profile.png")
    ap.add_argument("--csv",type=Path,default=Path("work/P3-Fi3-focus-profile.csv"))
    a=ap.parse_args()
    files={a.initial.resolve()}
    for target in a.targets:
        if target.is_dir():
            files.update(p.resolve() for p in target.glob("*.nd2"))
        else:
            files.add(target.resolve())
    with nd2.ND2File(a.ref) as ref:
        refs={idx["P"]+1:coarse(ref.read_frame(seq)) for seq,idx in enumerate(ref.loop_indices)}
        ref_xy,_,ref_c,_=info(ref,2)
        mat=np.diag([1,-1])@np.array(ref_c.volume.cameraTransformationMatrix).reshape(2,2)
    rows=[];thumbs={}
    for path in sorted(files):
        with path.open("rb") as raw:
            if raw.seek(0,2)<40: continue
            raw.seek(-40,2)
            if not raw.read(32).startswith(b"ND2 CHUNK MAP SIGNATURE"): continue
        with nd2.ND2File(path) as f:
            if f.sizes.get("S")!=3 or f.sizes.get("P",1)!=1 or f.sizes.get("Z",1)!=1 or f.sizes.get("T",1)!=1:
                if path==a.initial.resolve(): raise ValueError("Initial frame must be an RGB snapshot.")
                continue
            im=f.read_frame(0)
            xy,z,ch,event=info(f,0); px=f.voxel_size().x
            if ch.microscope.objectiveMagnification!=10 or im.shape!=(2048,2880,3) or np.linalg.norm(xy-XY)>8:
                raise ValueError(f"Not a matching P3 10x fixed field: {path}")
            patch=coarse(im)
            matches={p:compare(c,patch) for p,c in refs.items()}
            r,delta,inside=matches[3]
            others=max(t[0] for p,t in matches.items() if p!=3)
            ok=inside and r>.40 and r-others>.15
            if not ok:
                delta=np.linalg.solve(mat,(ref_xy-xy))/px
            center=np.array([im.shape[1]/2,im.shape[0]/2])+delta
            half=round(65/px); g=cv2.cvtColor(im,cv2.COLOR_BGR2GRAY)
            vals=[]; crops=[]
            for off in OFFSETS:
                x,y=np.rint(center+np.array(off)/px).astype(int)
                crop=g[y-half:y+half,x-half:x+half]
                if crop.shape!=(2*half,2*half): raise ValueError("Incomplete camera patch")
                vals.append(energy(crop)); crops.append((x,y))
            ax,ay=crops[0]
            area=im[ay-half:ay+half,ax-half:ax+half]
            rgb=cv2.cvtColor(cv2.resize(area,(225,225),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2RGB)
            thumbs[path.name]=rgb
            rows.append(dict(file=path.name,z_um=float(z),stage_x_um=xy[0],stage_y_um=xy[1],
                shift_magnitude_um=round(np.linalg.norm(delta)*px,2),p3_texture_r=round(r,3),best_other_field_r=round(others,3),
                p3_texture_verified=ok,exposure_ms=event.get("Camera 2 Exposure Time [ms]"),
                brightfield_median_r=float(np.median(area[:,:,2])),brightfield_median_g=float(np.median(area[:,:,1])),
                brightfield_median_b=float(np.median(area[:,:,0])),**{f"region_{j+1}_energy":e for j,e in enumerate(vals)}))
    rows.sort(key=lambda row:row["z_um"])
    if not rows: raise ValueError("Empty sweep")
    raw=np.array([[r[f"region_{i+1}_energy"] for i in range(5)] for r in rows])
    normalized=raw/np.maximum(raw.max(axis=0),1e-12)
    profile=np.median(normalized,axis=1)
    zvals=np.array([r["z_um"] for r in rows])
    best=int(np.argmax(profile)); tile_best=zvals[np.argmax(normalized,axis=0)]
    best_z=zvals[best]
    close=np.abs(zvals-best_z)<.35
    smaller=np.flatnonzero((zvals<best_z-.35)&~close)
    larger=np.flatnonzero((zvals>best_z+.35)&~close)
    lower=profile[0]/profile[best];upper=profile[-1]/profile[best]
    if not len(smaller) or not len(larger):
        status="Strongest measured texture is at the end of the tested Z range"
    elif lower>.9 or upper>.9:
        status="Broad peak; one end retains more than 90% of maximum texture"
    else:
        status="Interior peak in measured brightfield texture"
    for j,row in enumerate(rows):
        row["median_normalized_focus"]=round(float(profile[j]),4)
    a.csv.parent.mkdir(parents=True,exist_ok=True)
    with a.csv.open("w",newline="",encoding="utf-8-sig") as c:
        wr=csv.DictWriter(c,fieldnames=list(rows[0]));wr.writeheader();wr.writerows(rows)
    print(f"{len(rows)} frames, measured Z {zvals[0]:.2f}..{zvals[-1]:.2f} um. Peak {best_z:.2f} um. {status}.")
    print("Normalized endpoints",round(lower,3),round(upper,3),"Regional peak Zs",np.round(tile_best,2))
    print("Peak region color R/G/B",*[rows[best][f"brightfield_median_{c}"] for c in "rgb"],"P3 NCC",rows[best]["p3_texture_r"],"other fields",rows[best]["best_other_field_r"])
    print([(round(r["z_um"],2),r["median_normalized_focus"],r["p3_texture_r"]) for r in rows])
    # Representative tiles include the measured peak and up to four other Z planes.
    inds=sorted(set([0,best,len(rows)-1,*np.rint(np.linspace(0,len(rows)-1,min(4,len(rows)))).astype(int)]))
    if len(inds)>5:inds=[0,inds[1],best,inds[-2],len(rows)-1];inds=sorted(set(inds))
    fig=plt.figure(figsize=(11.5,6.5))
    grid=fig.add_gridspec(2,5,height_ratios=[1.35,1],hspace=.50,wspace=.20,left=.073,right=.966,top=.81,bottom=.135)
    axis=fig.add_subplot(grid[0,:3])
    for i in range(5):
        axis.plot(zvals,normalized[:,i],color="#7B9295",linewidth=.7,alpha=.5)
    axis.plot(zvals,profile,"o-",color="#106F61",ms=4,lw=2.25)
    axis.scatter(best_z,profile[best],s=70,facecolor="white",edgecolor="#106F61",linewidth=2,zorder=4)
    axis.set(xlabel="Recorded Ti2 Z (µm)",ylabel="Fraction of regional peak")
    axis.ticklabel_format(style="plain",axis="x",useOffset=False);axis.spines[["top","right"]].set_visible(False);axis.set_ylim(0,1.1)
    fig.text(.073,.925,"Graffiti yellow through focus",size=24,weight="bold",color="#17363C")
    fig.text(.074,.867,"Fixed position 3   ·   10× / 0.45 NA   ·   Nikon DS-Fi3 visible light",size=13,color="#415D63")
    ax=fig.add_subplot(grid[0,3:]);ax.axis("off")
    ax.text(.00,.82,f"Peak at {best_z:,.2f} µm",size=16,weight="bold",color="#106F61")
    ax.text(.00,.62,"Dark curve: median of five fixed patches.\nLight curves: individual patch texture.",size=10,color="#334D53",va="top",linespacing=1.7)
    ax.text(.00,.25,f"Camera field compared with prior P3 at peak\nLocal texture correlation {rows[best]['p3_texture_r']:.2f}.",size=10,color="#334D53",va="top",linespacing=1.7)
    for j,idx in enumerate(inds):
        ax=fig.add_subplot(grid[1,j])
        ax.imshow(thumbs[rows[idx]["file"]])
        ax.set_title(f"{zvals[idx]:,.2f} µm"+("  ·  peak" if idx==best else ""),loc="left",fontsize=10,color="#106F61" if idx==best else "#233D42")
        ax.axis("off")
    fig.text(.073,.048,"Same central 130 µm crop at each Z, with recorded camera colors. The other four patches sample the surrounding ink texture.",size=9.5,color="#40585C")
    a.png.parent.mkdir(parents=True,exist_ok=True)
    fig.savefig(a.png,dpi=145);plt.close(fig)


if __name__=="__main__":
    main()
