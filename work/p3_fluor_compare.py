"""Compare four-channel AX and NSPARC P3 stacks at matching recorded Z."""
import argparse,csv,re
from pathlib import Path

import cv2
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
import nd2
import numpy as np

from highmag_stack_qc import sharpness


WAVES=[405,488,561,640]


def stack(path,mode):
    rows={nm:[] for nm in WAVES}
    with nd2.ND2File(path) as f:
        det={v.strip() for v in re.findall(r"Detector mode:\s*([^\r\n]+)",f.text_info.get("capturing",""),re.I)}
        if det!={("NSPARC" if mode=="NSPARC" else "Multi-Channel")}:
            raise ValueError(f"Expected {mode} native capture metadata, read {det} in {path}")
        cmeta=f.metadata.channels
        indexes={int(c.channel.excitationLambdaNm):j for j,c in enumerate(cmeta) if c.channel.excitationLambdaNm and "transmitDetector" not in c.microscope.modalityFlags}
        if set(WAVES)-indexes.keys():raise ValueError(f"Missing excitation lines {path}")
        events={e["Index"]:e for e in f.events() if "Index" in e}
        for i,ix in enumerate(f.loop_indices):
            frame=f.read_frame(i);meta=f.frame_metadata(i).channels[0];v=meta.volume
            ev=events.get(i,{})
            xy=np.array([ev.get("X Coord [µm]",meta.position.stagePositionUm.x),ev.get("Y Coord [µm]",meta.position.stagePositionUm.y)])
            if np.linalg.norm(xy-[5468.91,5014.42])>12 or meta.microscope.objectiveMagnification!=10:
                raise ValueError(f"Unexpected objective or stage coordinates at {path} {xy}")
            z=ev.get("Ti2 ZDrive [µm]",ev.get("Z Coord [µm]",meta.position.stagePositionUm.z))
            px,py=v.axesCalibration[:2]
            for nm in WAVES:
                raw=frame[indexes[nm]].copy()
                bits=cmeta[indexes[nm]].volume.bitsPerComponentSignificant
                cap=(1<<bits)-1
                rows[nm].append(dict(z=z,raw=raw,score=sharpness(raw),p95=float(np.percentile(raw,95)),clip=(100*(raw==cap).mean()) if raw.max()<=cap else np.nan))
    if any(len(rr)<3 for rr in rows.values()):raise ValueError("At least 3 planes per channel required")
    for rr in rows.values():rr.sort(key=lambda x:x["z"])
    return rows,float(px),float(py)


def preprocess(img):
    sqrt=np.sqrt(img.astype(np.float32)+.375)
    return cv2.GaussianBlur(sqrt,(0,0),1.2)-cv2.GaussianBlur(sqrt,(0,0),6)


def region_agreement(a,b,inverted=False):
    # Disjoint field subregions, each matched independently to its local neighborhood.
    a=preprocess(a);b=preprocess(b);h,w=a.shape
    if inverted: b=-b
    radius=31;search=19;results=[]
    for fy in [.26,.50,.74]:
        for fx in [.26,.50,.74]:
            x=round(fx*w);y=round(fy*h)
            patch=a[y-radius:y+radius+1,x-radius:x+radius+1]
            area=b[y-radius-search:y+radius+search+1,x-radius-search:x+radius+search+1]
            if area.shape!=(2*(radius+search)+1,2*(radius+search)+1):continue
            if min(patch.std(),area.std())<=1e-9:continue
            cc=cv2.matchTemplate(area,patch,cv2.TM_CCOEFF_NORMED)
            i,j=np.unravel_index(cc.argmax(),cc.shape);d=np.array([j-search,i-search])
            yy,xx=np.indices(cc.shape);far=((xx-j)**2+(yy-i)**2>=8**2)
            r=float(cc[i,j])
            good=(max(abs(d))<search and r>=.45 and r>float(np.quantile(cc[far],.99))+.08)
            results.append((d,r,good))
    supported=[p for p in results if p[2]]
    if not supported:return {"accepted_patch_count":0,"coherent_count":0,"ncc_median":None,"dx":None,"dy":None}
    shift=np.median([d for d,_,_ in supported],axis=0)
    coherent=[p for p in supported if np.linalg.norm(p[0]-shift)<=2]
    return dict(accepted_patch_count=len(supported),coherent_count=len(coherent),
                ncc_median=round(float(np.median([p[1] for p in coherent])),3) if coherent else None,
                dx=float(shift[0]),dy=float(shift[1]))


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--nsparc",type=Path,required=True);ap.add_argument("--ax",type=Path,required=True)
    ap.add_argument("--png",type=Path,required=True);ap.add_argument("--csv",type=Path,required=True)
    a=ap.parse_args()
    data={};pxs=[]
    for mode,path in [("NSPARC",a.nsparc),("AX",a.ax)]:
        data[mode],px,py=stack(path,mode);pxs.append([px,py])
    if not np.allclose(pxs,pxs[0],rtol=.025) or data["NSPARC"][488][0]["raw"].shape!=data["AX"][488][0]["raw"].shape:
        raise ValueError("Native pixel grids differ. Resample in calibrated stage coordinates before registration.")
    zs={mode:np.array([x["z"] for x in v[488]]) for mode,v in data.items()}
    scores={mode:np.array([x["score"] for x in v[488]]) for mode,v in data.items()}
    nscore={mode:s/max(s.max(),1e-15) for mode,s in scores.items()}
    # Choose the closest shared plane where both modes have good 488 texture.
    candidates=[]
    for i,z in enumerate(zs["NSPARC"]):
        j=int(abs(zs["AX"]-z).argmin())
        if abs(zs["AX"][j]-z)<=.60*max(np.median(np.diff(zs["AX"])),np.median(np.diff(zs["NSPARC"]))):
            candidates.append((min(nscore["NSPARC"][i],nscore["AX"][j]),-abs(zs["AX"][j]-z),i,j))
    if not candidates:raise ValueError("No sufficiently close paired Z planes")
    _,_,i,j=max(candidates);sel={"NSPARC":i,"AX":j};res=[];metrics={}
    for nm in WAVES:
        r=region_agreement(data["AX"][nm][j]["raw"],data["NSPARC"][nm][i]["raw"])
        metrics[nm]=r
        for mode in data:
            row=data[mode][nm];ss=np.array([k["score"] for k in row]);best=int(np.argmax(ss));prev=row[best]
            res.append(dict(mode=mode,nm=nm,chosen_z_um=row[sel[mode]]["z"],best_texture_z_um=prev["z"],
                     focus_peak_at_end=(best==0 or best==len(row)-1),focus_edge_to_peak=round(float(max(ss[0],ss[-1])/max(ss.max(),1e-12)),3),
                     max_clipped_percent=max(f["clip"] for f in row),chosen_p95=row[sel[mode]]["p95"],**r))
    a.csv.parent.mkdir(exist_ok=True,parents=True)
    with a.csv.open("w",encoding="utf-8-sig",newline="") as f:
        w=csv.DictWriter(f,fieldnames=list(res[0]));w.writeheader();w.writerows(res)
    fig=plt.figure(figsize=(10.1,7.6))
    grid=fig.add_gridspec(3,4,height_ratios=[1,1,.82],left=.12,right=.97,top=.82,bottom=.14,wspace=.08,hspace=.28)
    fig.text(.058,.942,"Graffiti yellow in four fluorescence channels",color="#15313A",weight="bold",size=20)
    fig.text(.059,.885,f"Point 3  ·  10×  ·  Matched planes at Ti2 Z {zs['NSPARC'][i]:,.2f} µm (NSPARC) and {zs['AX'][j]:,.2f} µm (AX)",size=11,color="#435D63")
    for rownum,mode in enumerate(data):
        for c,nm in enumerate(WAVES):
            ax=fig.add_subplot(grid[rownum,c])
            im=data[mode][nm][sel[mode]]["raw"]
            h,w=im.shape
            crop=im[h//4:3*h//4,w//4:3*w//4]
            lo,hi=np.percentile(crop,[1,99.4]);hi=max(hi,lo+1)
            ax.imshow(crop,cmap="gray",vmin=lo,vmax=hi,interpolation="nearest")
            bar=100 if crop.shape[1]*px>=400 else 50
            x0,y0=8,crop.shape[0]-11
            ax.plot([x0,x0+bar/px],[y0,y0],lw=4,c="black");ax.plot([x0,x0+bar/px],[y0,y0],lw=2,c="white")
            ax.set_xticks([]);ax.set_yticks([])
            for spine in ax.spines.values():spine.set_visible(False)
            if not c:ax.set_ylabel(mode,fontsize=12,weight="bold",color="#106F61")
            if not rownum:ax.set_title(f"{nm} nm",loc="left",fontsize=12,weight="bold")
            if rownum:
                val=metrics[nm];n=val["coherent_count"]
                ax.set_xlabel(f"{n}/9 patches agree",fontsize=9,color="#106F61" if n>=3 else "#526065")
    ax=fig.add_subplot(grid[2,:2]); ax.plot(zs["NSPARC"],nscore["NSPARC"],"o-",ms=3,label="NSPARC",c="#106D63")
    ax.plot(zs["AX"],nscore["AX"],"s--",ms=3,label="AX",c="#A8552C")
    ax.set_ylabel("488 nm texture\n(fraction of peak)");ax.set_xlabel("Recorded Ti2 Z (µm)");ax.set_ylim(0,1.08);ax.ticklabel_format(axis="x",useOffset=False)
    ax.legend(loc="best",fontsize=8);ax.spines[["top","right"]].set_visible(False)
    ax=fig.add_subplot(grid[2,2:]);ax.axis("off")
    ax.text(0,.95,"Spatial agreement",weight="bold",fontsize=12,color="#163940",va="top")
    ax.text(0,.72,"Nine separate patches were matched within each\nchannel. The count shows how many agreed on\nthe same shift within two native pixels.",fontsize=10,va="top",linespacing=1.55,color="#28454B")
    clip=data["AX"][488][j]["clip"]
    fig.text(.059,.066,f"AX reached its detector ceiling in {clip:.1f}% of the matched 488 nm plane. Bright peaks in that image are clipped.",size=9,color="#45595D")
    fig.text(.059,.035,f"Bars are {bar} µm. Each panel has its own linear contrast limits to show texture. Intensity scales differ across panels.",size=9,color="#45595D")
    a.png.parent.mkdir(parents=True,exist_ok=True);fig.savefig(a.png,dpi=160);plt.close(fig)
    print("Plane pair:",zs["NSPARC"][i],zs["AX"][j],"pixel sizes",pxs)
    for r in res:print(r)


if __name__=="__main__":main()
