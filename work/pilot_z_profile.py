"""Profile 488 nm fluorescence in a finished one- or five-position ND2 Z stack."""
import argparse,csv
from collections import defaultdict
from pathlib import Path

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import nd2
import numpy as np

from highmag_stack_qc import sharpness


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path",type=Path)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--point",choices=range(1,6),type=int,help="Original point number for a single-position pilot")
    args=parser.parse_args();args.out.mkdir(exist_ok=True,parents=True)
    datasets=defaultdict(list); previews={}; prof=[]
    with nd2.ND2File(args.path) as f:
        size=f.sizes
        if size.get("T",1)!=1 or size.get("Z",1)<3 or (args.point and size.get("P",1)>1):
            raise ValueError(f"A completed Z series with >=3 planes is required: {size}")
        ci=next(i for i,c in enumerate(f.metadata.channels) if c.channel.excitationLambdaNm and abs(c.channel.excitationLambdaNm-488)<1)
        ev={e["Index"]:e for e in f.events() if "Index" in e}
        mag=f.metadata.channels[ci].microscope.objectiveMagnification
        for seq,ind in enumerate(f.loop_indices):
            frame=f.read_frame(seq)
            im=frame[ci] if frame.ndim==3 else frame
            ch=f.frame_metadata(seq).channels[ci];e=ev.get(seq,{})
            p=ind.get("P",0);z=ind.get("Z",0);h,w=im.shape
            x0,x1,x2=np.rint(np.array([.1,.5,.9])*w).astype(int)
            y0,y1,y2=np.rint(np.array([.1,.5,.9])*h).astype(int)
            reg=im[y0:y2,x0:x2]
            tile=[sharpness(im[ya:yb,xa:xb]) for ya,yb in [(y0,y1),(y1,y2)] for xa,xb in [(x0,x1),(x1,x2)]]
            cap=(1<<ch.volume.bitsPerComponentSignificant)-1
            original_name=["BIC green","BIC yellow","Graffiti yellow","Graffiti green","Sharpie green"][args.point-1] if args.point else ""
            row=dict(point=args.point or p+1,name=ch.position.name or original_name,z_index=z+1,
                     z_um=e.get("Z Coord [µm]",ch.position.stagePositionUm.z),z_series_um=e.get("Z-Series"),
                     energy=sharpness(im),p95=float(np.percentile(reg,95)),median=float(np.median(reg)),
                     ceiling_clip_pct=float(100*np.mean(reg==cap)) if np.max(reg)<=cap else None,
                     q1=tile[0],q2=tile[1],q3=tile[2],q4=tile[3])
            datasets[p].append(row);prof.append(row)
            previews[p,z]=cv2.resize(im,(150,150),interpolation=cv2.INTER_AREA)
        for p,rr in datasets.items():
            if sorted(r["z_index"] for r in rr)!=list(range(1,size["Z"]+1)):
                raise ValueError("Incomplete survey")
    csvout=args.out/(args.path.stem+"-488-profile.csv")
    with csvout.open("w",encoding="utf-8-sig",newline="") as file:
        wr=csv.DictWriter(file,fieldnames=list(prof[0]));wr.writeheader();wr.writerows(prof)
    for p,seq in datasets.items():
        seq.sort(key=lambda r:r["z_index"])
        peak=int(np.argmax([r["energy"] for r in seq])); rr=seq[peak];n=len(seq)
        z=np.array([r["z_um"] for r in seq])
        scores=np.array([r["energy"] for r in seq]); val=scores/max(scores.max(),1e-12)
        p95=np.array([r["p95"] for r in seq]);bright=p95/max(p95.max(),1)
        tiles=np.array([[r[q] for r in seq] for q in ("q1","q2","q3","q4")])
        qpeaks=np.argmax(tiles,axis=1)
        agree=int(np.count_nonzero(np.abs(qpeaks-peak)<=1))
        end=max(val[0],val[-1])
        summary=(f"Peak {peak+1}/{n} at {z[peak]:.2f} um; endpoints {val[0]:.3f}/{val[-1]:.3f}; "
                 f"P95 peak {np.argmax(p95)+1}/{n}; tiles {qpeaks+1}; 488 max clip {max((r['ceiling_clip_pct'] or 0) for r in seq):.4f}%")
        if peak in (0,n-1):
            status="Peak at stack edge"
        elif end>.90 or agree<3:
            status="Broad or nonuniform peak"
        else:
            status="Interior texture peak"
        print(f"{rr['name'] or 'Position '+str(p+1)} | {status} | {summary}")
        fig,axes=plt.subplots(1,4,figsize=(10,3.2),gridspec_kw={"width_ratios":[2.6,1,1,1]})
        fig.subplots_adjust(left=.065,right=.99,top=.72,bottom=.23,wspace=.24)
        fig.text(.05,.90,f"488 nm through focus  ·  {mag:g}×  ·  {rr['name'] or 'Position '+str(p+1)}",weight="bold",fontsize=15)
        ax=axes[0];ax.plot(z,val,"o-",color="#0c7467",ms=4,lw=1.7,label="Texture");ax.plot(z,bright,"s--",ms=3,lw=1.1,color="#a44b1a",label="95th-percentile intensity")
        ax.set_xlabel("Recorded stage Z (µm)");ax.set_ylabel("Fraction of peak");ax.set_ylim(0,1.07)
        ax.legend(loc="lower right",fontsize=7);ax.spines[["top","right"]].set_visible(False)
        ax.ticklabel_format(axis="x",useOffset=False)
        limits=np.percentile(np.stack([previews[p,j] for j in range(n)]),[1,99.5])
        for a,idx,label in zip(axes[1:],[0,peak,n-1],["First","Texture peak","Last"]):
            a.imshow(previews[p,idx],cmap="gray",vmin=limits[0],vmax=max(limits[1],limits[0]+1))
            a.set_title(f"{label}\n{z[idx]:.2f} µm",loc="left",fontsize=9);a.axis("off")
        fig.text(.05,.035,f"{status}.  {agree}/4 subregions peaked within one plane of the whole-field estimate.  All previews share a linear scale.",fontsize=8.5)
        png=args.out/(args.path.stem+f"-P{rr['point']}-488-focus.png")
        fig.savefig(png,dpi=155,facecolor="white");plt.close(fig)


if __name__=="__main__":
    main()
