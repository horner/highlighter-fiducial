"""Export the measured Fi3 texture peaks to the report and a calibrated P3 figure."""
from pathlib import Path
import base64
import io
import json
import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
from matplotlib.patches import Patch,Rectangle
import nd2
import numpy as np
import pandas as pd
from PIL import Image

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
OUT=ROOT/"outputs/Surface-series"
NAMES=["BIC green","BIC yellow","Graffiti yellow","Graffiti green","Sharpie green"]
rows=pd.read_csv(HERE/"patches.csv")
survey=next((OUT/"Focus-surveys").rglob("*five-inks*.nd2"))
data={"dz":4,"method":{
    "source":survey.relative_to(OUT).as_posix(),
    "weakFluorescence":"Per-field 35th percentile of mean 488 nm NSPARC maximum projection across each 55.49 µm patch.",
    "colorMask":"Less than 2% of a patch in the stage-registered 4× Fi3 visible-ink mask. Visible-ink masks are based on chromatic contrast versus bare references and can miss faint color.",
    "eligibility":"Exclude outermost patch rows and columns; registered reference brightness 65–245 counts and survey mean 20–235 counts, both 8-bit.",
    "focus":"Divide native Fi3 plane by two in each XY dimension by local area averaging. Convert to grayscale. Within each 64×64 reduced-pixel patch, compute mean squared Sobel gradient on Gaussian-smoothed planes divided by mean luminance squared. The two smoothing sigmas of 1 and 2 reduced pixels must select planes within 4.3 µm. Each end must score below 85% of the peak on the primary sigma=1 curve; peak normalized gradient energy must exceed 0.0002. All Z are measured Ti2 event values.",
    "uncertainty":"Spatial distributions summarize accepted patches. Endpoint and patch cutoffs are analysis choices. The nominal Z sampling is 4 µm. Contrast identifies focused texture in selected fields; the optical plane and exact mineral interface may differ."
},"fields":[]}
sources={}
with nd2.ND2File(survey) as f:
    px=f.voxel_size().x
    ts=128*px
    for point,name in enumerate(NAMES,1):
        v=rows[(rows.point==point)&(rows.source=="wide")].copy()
        threshold=float(np.quantile(v.gfp_mip,.35))
        frac=(v.ink_frac<.02)
        eligible=v.row.between(1,14)&v.col.between(1,20)&v.ref_luminance.between(65,245)&v.mean_plane.between(20,235)
        vis=eligible & frac
        weak=vis & (v.gfp_mip<=threshold)
        good=(v.ends_vs_peak<.85)&(abs(v.focus_z-v.coarse_z)<=4.3)&(v.focus_score>.0002)
        t=v[weak&good]
        n=len(t);median=float(t.focus_z.median()) if n else None
        arc=np.load(HERE/f"curves-P{point}-wide.npz")
        zs=arc["z"]
        ranks=[(i,idx["Z"]) for i,idx in enumerate(f.loop_indices) if idx["P"]==point-1]
        zthumb=median if n else float(v.focus_z.median())
        k=int(np.argmin(abs(zs-zthumb))); seq=next(seq for seq,zi in ranks if zi==k)
        img=cv2.cvtColor(f.read_frame(seq),cv2.COLOR_BGR2GRAY)[:,32:32+22*128]
        low,high=np.percentile(img,[.5,99.5])
        thumb=np.uint8(np.clip((img.astype('f')-low)*255/(high-low),0,255))
        raw=io.BytesIO()
        Image.fromarray(cv2.resize(thumb,(704,512),interpolation=cv2.INTER_AREA)).save(raw,"PNG")
        zz=[[None]*22 for _ in range(16)]
        accepted=[]
        for _,q in t.iterrows():
            zz[int(q.row)][int(q.col)]=round(float(q.focus_z),2)
            accepted.append(dict(row=int(q.row),col=int(q.col),zUm=round(q.focus_z,2),
                xUm=round((q.col+.5)*ts,3),yUm=round((q.row+.5)*ts,3),
                stageXUm=round(q.x_um,2),stageYUm=round(q.y_um,2),
                endToPeak=round(q.ends_vs_peak,3),matchingCoarsePeakZ=round(q.coarse_z,2),
                colorCovered=round(q.ink_frac,4),fluorescenceMean=round(q.gfp_mip,3)))
        txt="Insufficient visually unmarked, weakly fluorescent patches in the recorded field."
        if n==2:txt="Two adjacent patches support a local focus height."
        if n>2:txt="Bracketed brightfield focus on both sides of the ink."
        def rnum(u):return round(float(u),3)
        data["fields"].append({
            "label":name,"point":point,"status":("supported local texture" if n>2 else ("two adjacent patches" if n else "unresolved")),
            "reference":rnum(median) if n else None,"count":n,"coverage":n/352,
            "fractionLabel":f"{n} of 352 patches","width":22,"height":16,"stepXY":ts,"z":zz,
            "range":list(map(rnum,[min(zs),max(zs)])),
            "p10p90":[rnum(q) for q in np.percentile(t.focus_z,[10,90])] if n else None,
            "rangeAccepted":[rnum(t.focus_z.min()),rnum(t.focus_z.max())] if n else None,
            "reason":txt,"patches":accepted,"weakFluorescenceThreshold":threshold,"visibleInkFreeCount":int(vis.sum()),
            "lowInkCandidateCount":int(weak.sum()),
            "stageXY":list(map(rnum,f.frame_metadata(seq).channels[0].position.stagePositionUm[:2])),
            "frameWidthUm":22*ts,"frameHeightUm":16*ts,"firstCenterXUm":.5*ts,"firstCenterYUm":.5*ts,
            "cropBoundsNativePx":[32,0,2848,2048],"nativeFirstCenterPx":[95.5,63.5],"nativePixelUm":px,
            "thumbnailZ":rnum(zs[k]),"image":"data:image/png;base64,"+base64.b64encode(raw.getvalue()).decode("ascii")
        })
        if point==3:sources=(data["fields"][-1],thumb,arc,t.copy())
repeat_file=HERE/"independent-P3-patches.csv"
if repeat_file.is_file():
    repeat=pd.read_csv(repeat_file).set_index(["row","col"])
    for patch in data["fields"][2]["patches"]:
        q=repeat.loc[(patch["row"],patch["col"])]
        patch["repeatPeakZUm"]=round(q.reverseFocusZUm,2)
        patch["repeatEndToPeak"]=round(q.reverseEndToPeak,3)
    data["fields"][2]["repeatMedian"]=round(repeat.reverseFocusZUm.median(),2)
(HERE/"surface.json").write_text(json.dumps(data,allow_nan=False,separators=(",",":")),encoding="utf8")
pd.DataFrame([{"point":a["point"],"position":a["label"],**q} for a in data["fields"] for q in a["patches"]]).to_csv(OUT/"Disc-face-heights.csv",index=False)
f,im,arc,t=sources
plt.rcParams.update({"font.family":"DejaVu Sans","font.size":11,"axes.spines.right":False,"axes.spines.top":False,
                    "axes.labelcolor":"#324c55","axes.edgecolor":"#9aa9ac","xtick.color":"#415b63","ytick.color":"#415b63"})
fig=plt.figure(figsize=(12.2,7.6),facecolor="white")
ink="#193a42"
fig.text(.052,.952,"Focus height of the disc face near Graffiti yellow",fontsize=24,weight="bold",color=ink,va="top")
fig.text(.052,.883,"Point 3  ·  10× Fi3 brightfield  ·  43 low-ink patches with bracketed focus",fontsize=13,color="#395962",va="top")
fig.text(.052,.787,"Where the height was measured",fontsize=15.5,weight="bold",color=ink)
fig.text(.56,.787,"How sharply each patch came into focus",fontsize=15.5,weight="bold",color=ink)
ax=fig.add_axes([.052,.29,.455,.447])
w,h=f["frameWidthUm"]/1000,f["frameHeightUm"]/1000
ax.imshow(im,cmap="gray",vmin=0,vmax=255,extent=[0,w,h,0],interpolation="antialiased")
ax.set_xlim(0,w);ax.set_ylim(h,0);ax.set_axis_off()
colors=["#56d2f3","#ffb94b","#c089fd"]
us=sorted(t.focus_z.unique())
def col(z):
    return colors[int(np.argmin(abs(np.array(us)-z)))]
delta=f["stepXY"]/1000
for _,q in t.iterrows():
    xy=(q.col*delta,q.row*delta)
    ax.add_patch(Rectangle(xy,delta,delta,facecolor=col(q.focus_z),edgecolor="none",alpha=.47,zorder=2))
    ax.add_patch(Rectangle(xy,delta,delta,facecolor="none",edgecolor=col(q.focus_z),lw=.85,zorder=3))
ax.plot([.047,.247],[h-.042]*2,lw=3,color="white",solid_capstyle="butt")
ax.text(.047,h-.054,"200 µm",color="white",size=9,weight="bold",bbox=dict(facecolor="#25343a",alpha=.65,pad=1,edgecolor="none"))
ax2=fig.add_axes([.625,.335,.33,.375])
scores=arc["focus"][:,t.row.astype(int),t.col.astype(int)]
scores=scores/scores.max(0)
for y in scores.T:ax2.plot(arc["z"],y,color="#9aafb1",lw=.7,alpha=.32)
ax2.plot(arc["z"],np.median(scores,axis=1),"-o",ms=3,lw=2,color="#095e60",label="First scan · median")
if (HERE/"independent-P3-curves.npz").is_file():
    rec=np.load(HERE/"independent-P3-curves.npz")
    rc=rec["score"]/rec["score"].max(0)
    ax2.plot(rec["z"],np.median(rc,axis=1),"--",lw=1.9,color="#98552f",label="Repeat · median")
ax2.set_xlim(4267,4367);ax2.set_ylim(0,1.05);ax2.set_xlabel("Ti2 stage Z (µm)");ax2.set_ylabel("Sharpness / patch peak")
ax2.yaxis.grid(True,alpha=.23);ax2.set_axisbelow(True);ax2.set_xticks(np.arange(4270,4360,20))
ax2.ticklabel_format(axis="x",style="plain",useOffset=False);ax2.legend(frameon=False,loc="upper right",fontsize=9)
fig.text(.052,.250,"Stage Z at each patch peak",color=ink,weight="bold",fontsize=10)
fig.legend([Patch(fc=col(z)) for z in us],[f"{z:,.1f} µm  ({sum(abs(t.focus_z-z)<.01)})" for z in us],
    loc="upper left",bbox_to_anchor=(.046,.245),ncol=3,fontsize=9.4,frameon=False,columnspacing=.75,handletextpad=.3)
fig.text(.57,.248,"Middle 80% of patch heights",fontsize=10,color=ink,weight="bold")
fig.text(.57,.205,"4,298.9–4,302.9 µm",fontsize=18,weight="bold",color="#095e60")
fig.text(.052,.127,"Each 55 µm square sits outside visible ink by the color-mask criterion and has weak 488 nm fluorescence.",fontsize=11,color=ink)
fig.text(.052,.084,"A reverse-direction scan placed median focus at 4,300.9 µm. Both scans sampled the local texture every 4 µm.",fontsize=11,color=ink)
fig.savefig(OUT/"Disc-face-height.png",dpi=150)
