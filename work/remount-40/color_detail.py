"""Show the same localized transmitted-light feature at three fixed-exposure planes."""
import csv
import json
from pathlib import Path
import sys

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import nd2
import numpy as np

out = Path(sys.argv[1])
summary = json.loads((out/"summary.json").read_text())
source = Path(summary["source"])
rows = list(csv.DictReader((out/"planes.csv").open(encoding="utf8")))
tile = list(csv.DictReader((out/"tiles.csv").open(encoding="utf8")))[summary["displayed_tile"]-1]
yp, yq, xp, xq = [int(tile[key]) for key in ("y0","y1_exclusive","x0","x1_exclusive")]
k = int(np.argmin([abs(float(row["stage_z_um"])-summary["displayed_peak_stage_z_um"]) for row in rows]))
center_title="Selected optical peak"
if k in (0,len(rows)-1):
    cols=[c for c in rows[0] if c.startswith("tile_")]
    values=np.array([[float(row[c]) for c in cols] for row in rows])
    scaled=values/np.maximum(np.abs(values).max(axis=0),1e-12)
    k=1+int(np.argmax(np.median(scaled[1:-1],axis=1)))
    center_title="Interior comparison"
indices = [0, k, len(rows)-1]
with nd2.ND2File(source) as fi:
    frames = [fi.read_frame(int(rows[i]["native_frame"])) for i in indices]
    energies=[]
    for frame in frames:
        tile_green = frame[yp:yq, xp:xq, 1].astype(np.float32)
        blur = cv2.GaussianBlur(tile_green, (0,0), 1.4)
        gx = cv2.Sobel(blur,cv2.CV_32F,1,0,ksize=3,scale=1/8)
        gy = cv2.Sobel(blur,cv2.CV_32F,0,1,ksize=3,scale=1/8)
        energies.append(gx*gx + gy*gy)
    rad=min(80, (yq-yp)//4, (xq-xp)//4)
    local_average=cv2.GaussianBlur(sum(energies)/3,(0,0),7)
    y,x=np.unravel_index(np.argmax(local_average[rad:-rad,rad:-rad]),local_average[rad:-rad,rad:-rad].shape)
    y,x=int(y)+yp+rad,int(x)+xp+rad
    px=float(summary["pixel_xy_um"][0])
    width=2*rad*px
    fig,axes=plt.subplots(2,3,figsize=(11,6.1),constrained_layout=True)
    for j,(frame, i, title) in enumerate(zip(frames,indices,("Lower endpoint",center_title,"Upper endpoint"))):
        h,w=frame.shape[:2]
        small=cv2.resize(frame,(720, round(720*h/w)),interpolation=cv2.INTER_AREA)
        axes[0,j].imshow(small,extent=(0,w,h,0))
        axes[0,j].add_patch(Rectangle((x-rad,y-rad),2*rad,2*rad,fill=False,ec="white",lw=1.3))
        axes[0,j].set_title(f"{title}\nStage Z {float(rows[i]['stage_z_um']):.2f} µm")
        axes[1,j].imshow(frame[y-rad:y+rad,x-rad:x+rad],interpolation="nearest")
        axes[1,j].plot([7,7+5/px],[2*rad-10]*2,color="white",lw=3)
        axes[1,j].text(7,2*rad-17,"5 µm",fontsize=9,color="white")
        for ax in axes[:,j]:
            ax.axis("off")
    fig.suptitle(f"40× Fi3 transmitted light · fixed RGB display\nField {w*px:.1f} × {h*px:.1f} µm; detail {width:.1f} µm across",fontsize=13)
    fig.savefig(out/"color-detail.png",dpi=150)
    plt.close(fig)
print("detail center native xy",x,y,"detail square width um",width)
