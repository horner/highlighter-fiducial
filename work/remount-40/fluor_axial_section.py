"""Summarize original 488 nm detector counts in a completed remount acquisition."""
import argparse
import csv
import json
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize
from matplotlib.ticker import MaxNLocator
import cv2
import nd2
import numpy as np
from scipy.stats import spearmanr

HERE=Path(__file__).resolve().parent
RUN=Path((HERE/"current.txt").read_text(encoding="utf-8-sig").strip())
RESULTS=RUN/"488-field-profiles"
WORK=HERE/"fluor-sections"


def completed(path):
    status=path.with_name(path.stem+"-status.txt")
    if not status.is_file():
        return False
    raw=status.read_bytes()
    text=raw.decode("utf-16-le" if b"\0" in raw else "utf-8-sig").lstrip("\ufeff")
    return text.startswith("OK saved")


def read(path,label):
    if not completed(path):
        raise ValueError(f"Requires a completed acquisition status for {path.name}.")
    with nd2.ND2File(path) as f:
        ci,=[k for k,c in enumerate(f.metadata.channels) if c.channel.excitationLambdaNm==488
             and "transmitDetector" not in c.microscope.modalityFlags and "brightfield" not in c.microscope.modalityFlags]
        channel=f.metadata.channels[ci]
        assert channel.microscope.objectiveMagnification==40
        detector_modes={match.strip() for match in re.findall(r"Detector mode:\s*([^\r\n]+)",f.text_info.get("capturing",""))}
        assert detector_modes==({"NSPARC"} if label=="NSPARC" else {"Multi-Channel"}),(label,detector_modes)
        matrix=list(channel.volume.cameraTransformationMatrix)
        H,W=f.sizes["Y"],f.sizes["X"]
        projection=np.zeros((H,W),dtype=np.uint16)
        assert H%8==0 and W%8==0 and f.sizes.get("P",1)==1 and f.sizes.get("T",1)==1
        ev={int(e["Index"]):e for e in f.events() if isinstance(e.get("Index"),(int,np.integer))}
        ceiling=2**int(f.attributes.bitsPerComponentSignificant)-1
        z=[];xy=[];section=[];planes=[];tiles=[];settings=[]
        precision=f.voxel_size()
        y0,y1=H//2-4,H//2+4
        for seq,idx in enumerate(f.loop_indices):
            row=ev[seq]
            z.append(float(row["Z Coord [µm]"]))
            xy.append([row["X Coord [µm]"],row["Y Coord [µm]"]])
            fr=f.read_frame(seq)
            a=fr[ci] if fr.ndim==3 else fr
            assert a.shape==(H,W) and a.dtype==np.uint16 and np.max(a)<=ceiling
            np.maximum(projection,a,out=projection)
            # Histograms give exact empirical quantiles including zeros. Use the
            # same linear quantile convention as numpy.percentile on a sorted image.
            hist=np.bincount(a.ravel(),minlength=ceiling+1)
            cum=np.cumsum(hist)
            def quantile(p):
                r=p*(a.size-1);lo=int(r);hi=int(np.ceil(r))
                q0,q1=np.searchsorted(cum,[lo,hi],side="right")
                return float(q0+(q1-q0)*(r-lo))
            planes.append([a.mean(dtype=float),quantile(.5),quantile(.95),int(a.min()),int(a.max()),hist[ceiling],hist[0]])
            section.append(a[y0:y1].mean(0))
            tiles.append(a.reshape(8,H//8,8,W//8).mean((1,3)))
            names=channel.channel.name
            settings.append([row.get(names+" - Gain [%]"),row.get(names+" - Laser Power [%]")])
        assert len(z)==f.sizes["Z"] and len(z)>=3
    z,xy,planes,section,tiles=map(np.asarray,(z,xy,planes,section,tiles))
    assert np.isfinite(z).all() and np.ptp(xy,axis=0).max()<.5
    order=np.argsort(z)
    z,planes,section,tiles=z[order],planes[order],section[order],tiles[order]
    assert np.all(np.diff(z)>.2)
    maxima=tiles.argmax(0);mx=tiles.max(0)
    # Only classify well-bracketed local maxima when endpoints drop by at
    # least 15% of raw peak and three estimated standard deviations of noise.
    # Raw detector offset is retained in the percentage rule.
    dif=np.diff(tiles,n=2,axis=0)
    noise=1.4826*np.median(np.abs(dif-np.median(dif,axis=0)),axis=0)/np.sqrt(6)
    flank=np.maximum(tiles[0],tiles[-1])
    good=(maxima>0)&(maxima<len(z)-1)&(mx-flank>=np.maximum(.15*mx,3*noise))
    anynear=np.zeros_like(good)
    for q in range(1,len(z)-1):
        anynear|=(np.abs(maxima-q)>3)&(tiles[q]>=mx-.04*np.maximum(mx-flank,1))&(tiles[q]>=tiles[q-1])&(tiles[q]>=tiles[q+1])
    good&=~anynear
    info=dict(label=label,source=path.name,channel=names,bitsCeiling=ceiling,px=float(precision.x),
              py=float(precision.y),H=H,W=W,yStart=y0,yStop=y1,n=len(z),xy=np.median(xy,axis=0).tolist(),
              settings=[list(t) for t in sorted(set(tuple(s) for s in settings),key=str)],cameraToStageOrientation=matrix,
              low=float(z[0]),high=float(z[-1]),step=float(np.median(np.diff(z))),
              fieldSizeUm=[W*float(precision.x),H*float(precision.y)],stripWidthUm=(y1-y0)*float(precision.y),
              tileRule="8 by 8 equal non-overlapping raw-mean tiles. Require an interior measured maximum; the decline to each endpoint must be at least 15% of the raw maximum and at least three noise standard deviations (MAD of second differences / sqrt(6)). Exclude competing local maxima >3 planes away within 4% of the peak-to-endpoint amplitude. No background subtraction.",
              saturationCount=int(planes[:,5].sum()),maxSaturationPlane=int(planes[:,5].max()),
              totalPixels=int(len(z)*H*W),rawMin=int(planes[:,3].min()),rawMax=int(planes[:,4].max()),
              bracketedTileCount=int(good.sum()),lowEndpointTileCount=int((maxima==0).sum()),
              highEndpointTileCount=int((maxima==len(z)-1).sum()),
              bracketedTileRangeUm=[float(v) for v in np.percentile(z[maxima[good]],[0,50,100])] if good.any() else None)
    for name,vec in zip(["fieldMean","fieldMedian","fieldP95"],planes.T[:3]):
        k=int(np.argmax(vec))
        tops=np.flatnonzero(vec==vec[k])
        info[name]=dict(peak=float(vec[k]),peakZ=float(z[k]),peakZs=z[tops].tolist(),first=float(vec[0]),last=float(vec[-1]),
                        lowFraction=float(vec[0]/vec[k]) if vec[k] else None,highFraction=float(vec[-1]/vec[k]) if vec[k] else None)
    return info,z,planes,section,tiles,good,projection


def write(result):
    info,z,planes,xz,tiles,good,projection=result
    RESULTS.mkdir(exist_ok=True);WORK.mkdir(exist_ok=True)
    name=info["label"].lower()
    (RESULTS/(name+"-488-summary.json")).write_text(json.dumps(info,indent=2),encoding="utf8")
    with (RESULTS/(name+"-488-per-z.csv")).open("w",newline="",encoding="utf-8") as fp:
        csvout=csv.writer(fp)
        csvout.writerow(["stage_z_um","field_mean_raw_counts","field_median_raw_counts","field_95th_percentile_raw_counts","field_min","field_max","pixels_at_digital_ceiling","pixels_at_zero"])
        csvout.writerows((round(float(stage),3),*row) for stage,row in zip(z,planes.tolist()))
    with (RESULTS/(name+"-488-tiles.csv")).open("w",newline="",encoding="utf-8") as fp:
        csvout=csv.writer(fp)
        csvout.writerow(["row","column","x_center_um","y_center_um","max_raw_mean_z_um","low_raw_mean","max_raw_mean","high_raw_mean","bracketed_peak"])
        for row,col in np.ndindex(8,8):
            t=tiles[:,row,col]
            csvout.writerow((row+1,col+1,(col+.5)*info["W"]*info["px"]/8,(row+.5)*info["H"]*info["py"]/8,z[np.argmax(t)],t[0],t.max(),t[-1],int(good[row,col])))
    np.savez_compressed(WORK/(name+"-xz.npz"),z=z,planes=planes,xz=xz,tiles=tiles,good=good,projection=projection)
    print(json.dumps({k:info[k] for k in ["label","n","low","high","px","rawMin","rawMax","fieldMean","fieldMedian","fieldP95","saturationCount","bracketedTileCount","lowEndpointTileCount","highEndpointTileCount","bracketedTileRangeUm"]},ensure_ascii=True),flush=True)


def figure(results):
    plt.rcParams.update({"font.size":9,"font.family":"DejaVu Sans","axes.labelcolor":"#28454c",
        "text.color":"#173942","axes.spines.top":False,"axes.spines.right":False})
    n=len(results)
    fig,axs=plt.subplots(n,2,squeeze=False,figsize=(11.3,2.9*n+2.0),gridspec_kw={"width_ratios":[1.36,1]})
    fig.subplots_adjust(left=.078,right=.973,bottom=.27 if n==1 else .215,top=.78 if n==1 else .835,wspace=.24,hspace=.61)
    fig.text(.042,.949,"488 nm fluorescence through the remounted field",fontsize=19,weight="semibold")
    fig.text(.043,.89 if n==1 else .906,"40×  ·  center-strip X–Z section and whole-field detector counts",fontsize=11,color="#45636a")
    if n>1:
        reference=results[0][0]
        for other,*_ in results[1:]:
            assert np.max(abs(np.asarray(reference["xy"])-other["xy"]))<1.
            assert np.allclose(reference["cameraToStageOrientation"],other["cameraToStageOrientation"],atol=.00001)
            assert np.allclose([reference[k] for k in ["W","H","px","py"]],[other[k] for k in ["W","H","px","py"]],rtol=.001)
    for r,(info,z,p,xz,tiles,good,_) in enumerate(results):
        ax,line=axs[r];dx=info["px"]
        lo,hi=np.percentile(xz,[.5,99.5]);hi=max(lo+1,hi)
        xedges=(np.arange(info["W"]+1))*dx
        mids=(z[1:]+z[:-1])/2;zedges=np.r_[z[0]-(z[1]-z[0])/2,mids,z[-1]+(z[-1]-z[-2])/2]
        image=ax.pcolormesh(xedges,zedges,xz,cmap="magma",shading="flat",vmin=lo,vmax=hi,rasterized=True)
        ax.set_title(f'{info["label"]}  ·  X–Z section',loc="left",weight="semibold")
        ax.set(xlabel="Image X (µm)",ylabel="Ti2 stage Z (µm)")
        ax.ticklabel_format(style="plain",useOffset=False)
        ax.set_xlim(0,xedges[-1]);ax.set_ylim(zedges[0],zedges[-1])
        ax.yaxis.set_major_locator(MaxNLocator(4))
        cbar=fig.colorbar(image,ax=ax,pad=.018,fraction=.035,aspect=15)
        cbar.set_label("Counts",fontsize=8)
        cbar.ax.tick_params(labelsize=8)
        for vec,name,col,style in zip(p.T[:3],["Mean","Median","95th percentile"],["#0b7069","#ad5b15","#576db1"],["-","--",":"]):
            line.plot(z,vec,label=name,color=col,lw=2,ls=style)
        best=np.argmax(p[:,0])
        line.axvline(z[best],ls=":",color="#4a5b58",lw=.8,zorder=0)
        line.plot(z[best],p[best,0],marker="o",ms=4,color="#0b7069")
        line.set(xlabel="Ti2 stage Z (µm)",ylabel="Native detector counts")
        line.set_title(f'{info["label"]}  ·  mean peaks at Z {z[best]:,.2f} µm',loc="left",weight="semibold")
        line.set_xlim(z[0],z[-1]);line.xaxis.set_major_locator(MaxNLocator(5));line.set_ylim(bottom=0)
        line.ticklabel_format(style="plain",useOffset=False)
        line.grid(axis="y",alpha=.18)
    handles,labels=axs[-1,1].get_legend_handles_labels()
    fig.legend(handles,labels,ncols=3,loc="center",bbox_to_anchor=(.800,.135 if n==1 else .126),
               fontsize=8,frameon=False,handlelength=1.3,columnspacing=1)
    strip_um=(info["yStop"]-info["yStart"])*info["py"]
    fig.text(.043,.072,f'Sections average a {strip_um:.1f} µm-wide strip through the field center. Each detector uses its own linear count scale. Z is enlarged for visibility.',fontsize=8.7)
    fig.text(.043,.037,"Profiles use every recorded pixel. No background subtraction was applied. Peaks identify fluorescent signal in the sampled field.",fontsize=8.7)
    out=RESULTS/"488-axial-profiles.png"
    fig.savefig(out,dpi=165,facecolor="white");plt.close(fig)
    return out


def tile_figure(results):
    n=len(results)
    fig,axes=plt.subplots(1,n,squeeze=False,figsize=(5+n*2.35,5.15))
    fig.subplots_adjust(left=.095,right=.81 if n==1 else .86,bottom=.24,top=.77,wspace=.16)
    fig.text(.042,.92,"Local heights of the 488 nm intensity peak",fontsize=16,weight="bold")
    first=results[0][0]
    tile_um=first["W"]*first["px"]/8
    fig.text(.043,.848,f"40×  ·  {tile_um:.1f} µm tiles  ·  mean native counts per tile at each measured plane",fontsize=9.2,color="#45636a")
    selected=np.concatenate([z[tiles.argmax(0)[good]] for _,z,_,_,tiles,good,_ in results])
    lo=np.floor(selected.min()) if selected.size else 0
    hi=np.ceil(selected.max()) if selected.size else 1
    norm=Normalize(lo,max(lo+1,hi))
    cmap=plt.get_cmap("viridis").copy()
    cmap.set_bad("#e5e8e7")
    all_good=True
    for ax,(info,z,p,xz,tiles,good,_) in zip(axes[0],results):
        peak=tiles.argmax(0)
        width,height=info["W"]*info["px"],info["H"]*info["py"]
        spatial=np.where(good,z[peak],np.nan)
        im=ax.imshow(spatial,cmap=cmap,norm=norm,interpolation="nearest",extent=(0,width,height,0),aspect="equal")
        for (y,x),k in np.ndenumerate(peak):
            if not good[y,x]:
                all_good=False
                marker="L" if k==0 else "H" if k==len(z)-1 else "·"
                ax.text((x+.5)*width/8,(y+.5)*height/8,marker,ha="center",va="center",weight="bold",fontsize=10,color="#2e4144")
        ax.set_xticks(np.arange(100,401,100));ax.set_yticks(np.arange(100,401,100))
        ax.set(xlabel="Image X (µm)",ylabel="Image Y (µm)")
        ax.set_title(f'{info["label"]} · {np.count_nonzero(good)}/64 bracketed',fontsize=11,weight="bold",loc="left")
    b=axes[0,-1].get_position()
    cax=fig.add_axes([b.x1+.036,b.y0+.035,.018,b.height-.075])
    cb=fig.colorbar(im,cax=cax);cb.set_label("Peak Ti2 stage Z (µm)",fontsize=9)
    cb.ax.yaxis.set_major_locator(MaxNLocator(4));cb.ax.ticklabel_format(style="plain",useOffset=False,axis="y")
    fig.text(.044,.116,"Color gives the acquired plane with highest mean 488 nm intensity in each retained tile.",fontsize=8.7)
    fig.text(.044,.073,("Every tile peaked inside the scan and passed the endpoint-drop check." if all_good else
                        "Gray tiles lack a bracketed maximum. L and H mark maxima at the low and high endpoints."),fontsize=8.7)
    fig.text(.044,.030,"No spatial interpolation or background subtraction. Heights describe the fluorescent signal.",fontsize=8.7)
    out=RESULTS/"488-tile-peak-heights.png"
    fig.savefig(out,dpi=155,facecolor="white");plt.close(fig)
    return out


def compare(first,second):
    meta_a,za,_,_,ta,ga,pa=first
    meta_b,zb,_,_,tb,gb,pb=second
    keep=ga&gb
    heights_a=za[ta.argmax(0)];heights_b=zb[tb.argmax(0)]
    delta=heights_b[keep]-heights_a[keep]
    # Maximum projections and a spatially filtered version assess whether the
    # same nominal XY coordinates also carry corresponding image structure.
    images=[]
    for mip in [pa,pb]:
        im=np.log1p(mip.astype(np.float32))
        images.append(cv2.GaussianBlur(im,(0,0),1)-cv2.GaussianBlur(im,(0,0),12))
    shift,phase_strength=cv2.phaseCorrelate(images[0].copy(),images[1].copy(),
                                            cv2.createHanningWindow((pa.shape[1],pa.shape[0]),cv2.CV_32F))
    report=dict(first=meta_a["label"],second=meta_b["label"],sourceFiles=[meta_a["source"],meta_b["source"]],
                patch_count=int(keep.sum()),tile_width_um=meta_a["px"]*meta_a["W"]/8,
                stage_center_separation_um=float(np.linalg.norm(np.asarray(meta_a["xy"])-meta_b["xy"])),
                raw_mip_pearson=float(np.corrcoef(pa.ravel(),pb.ravel())[0,1]),
                log_filtered_mip_pearson=float(np.corrcoef(images[0].ravel(),images[1].ravel())[0,1]),
                phase_correlation_shift_px=list(shift),phase_correlation_response=phase_strength)
    if len(delta):
        report.update(median_AX_minus_NSPARC_um=float(np.median(delta)),mean_AX_minus_NSPARC_um=float(delta.mean()),
                      percentiles10_90_AX_minus_NSPARC_um=np.percentile(delta,[10,90]).round(3).tolist(),
                      full_range_AX_minus_NSPARC_um=[float(delta.min()),float(delta.max())],
                      within_1_1um=int((np.abs(delta)<=1.1).sum()),within_2_1um=int((np.abs(delta)<=2.1).sum()),
                      spearman_peak_height=float(spearmanr(heights_a[keep],heights_b[keep]).statistic))
    (RESULTS/"detector-agreement.json").write_text(json.dumps(report,indent=2),encoding="utf8")
    print(json.dumps(report),flush=True)


if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--nsparc",type=Path);ap.add_argument("--ax",type=Path)
    args=ap.parse_args();out=[]
    for label,src in [("NSPARC",args.nsparc),("AX",args.ax)]:
        if src:
            path=src if src.is_absolute() else RUN/src
            entry=read(path,label);write(entry);out.append(entry)
    if out:
        print(figure(out))
        print(tile_figure(out))
        if len(out)==2:
            compare(*out)
