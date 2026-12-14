from pathlib import Path
import csv
import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import numpy as np
import nd2

names=["BIC green","BIC yellow","Graffiti yellow","Graffiti green","Sharpie green"]
ref=[(2470,1050),(320,1170),(440,700),(180,250),(600,230)]
ink=[(1200,1300),(1450,590),(1550,600),(1740,1060),(1440,1024)]
base=Path("outputs")
maskdir=Path("work/Fi3_masks")
maskdir.mkdir(exist_ok=True)
def subset(ar,xy):
    x,y=xy
    return ar[y-100:y+100,x-100:x+100]

fig,axes=plt.subplots(2,3,figsize=(14,7.9))
fig.subplots_adjust(top=.86,bottom=.055,left=.035,right=.97,wspace=.075,hspace=.29)
fig.text(.035,.948,"Visible ink contrast on the disk",weight="bold",fontsize=21,color="#1e3440")
fig.text(.035,.895,"Nikon DS-Fi3  ·  matched 4× brightfield fields  ·  219 µm square references",fontsize=12,color="#45616a")
records=[]
with nd2.ND2File(base/"Optical_Fi3.nd2") as f:
 for i,(b,s,n,ax) in enumerate(zip(ref,ink,names,axes.flat)):
    rgb=f.read_frame(i)[:,:,::-1].copy()
    # Ratio coordinates separate the ink's blue absorption and red–green color.
    sm=cv2.GaussianBlur(rgb,(0,0),4).astype(np.float32)
    total=np.maximum(sm.sum(axis=2),1)
    chrom=np.stack(((sm[:,:,1]-sm[:,:,2])/total,(sm[:,:,1]-sm[:,:,0])/total),axis=2)
    neutral=np.median(subset(chrom,b),axis=(0,1))
    peak=np.median(subset(chrom,s),axis=(0,1))
    direction=peak-neutral
    contrast=((chrom-neutral)@direction)/(direction@direction)
    bg99=float(np.quantile(subset(contrast,b),.99))
    threshold=max(.3,bg99)
    eligible=sm.mean(axis=2)>=65
    mask=np.uint8(eligible & (contrast>threshold))
    # Remove features smaller than 25 x 25 microns from the display mask.
    num,cc,stats,_=cv2.connectedComponentsWithStats(mask)
    keep=stats[:,cv2.CC_STAT_AREA]*(f.voxel_size().x**2)>=625
    keep[0]=False
    mask=np.uint8(keep[cc])*255
    cv2.imwrite(str(maskdir/f"P{i+1}-visible-ink.png"),mask)
    rows,cols=rgb.shape[:2]
    scale=.25
    disp=cv2.resize(rgb,None,fx=scale,fy=scale,interpolation=cv2.INTER_AREA)
    ax.imshow(disp)
    down=cv2.resize(mask,(disp.shape[1],disp.shape[0]),interpolation=cv2.INTER_AREA)
    if down.max()>128:
        ax.contour(down,levels=[128],colors=["#922e70"],linewidths=.42,alpha=.9)
    for point,label,col in ((b,"B","#174560"),(s,"I","#812851")):
        x,y=point
        ax.add_patch(Rectangle(((x-100)*scale,(y-100)*scale),200*scale,200*scale,
                               fill=False,ec="white",lw=2.2))
        ax.add_patch(Rectangle(((x-100)*scale,(y-100)*scale),200*scale,200*scale,
                               fill=False,ec=col,lw=1))
        ax.text((x+100)*scale+1,(y-100)*scale,label,color="white",fontsize=8,weight="bold",
                bbox={"facecolor":col,"edgecolor":"none","pad":1.6})
    ax.set_title(f"{i+1}. {n}",loc="left",weight="bold",fontsize=13,color="#1e3440")
    ax.axis("off")
    ch=f.frame_metadata(i).channels[0]
    mat=np.diag([1,-1]) @ np.array(ch.volume.cameraTransformationMatrix).reshape(2,2)
    for label,p in [("visually unmarked",b),("visible ink",s)]:
        xyz=ch.position.stagePositionUm
        pxy=np.array(xyz[:2])+mat@((np.array(p)-np.array([cols,rows])/2)*f.voxel_size().x)
        med_rgb=np.round(np.median(subset(rgb,p),axis=(0,1))).astype(int)
        records.append([i+1,n,label,*p,200,*np.round(pxy/1000,5),*med_rgb])
    print(i+1,'99th percentile background score',round(bg99,2),'fraction in ink ROI',round((subset(mask,s)>0).mean(),3))
ax=axes.flat[-1];ax.axis("off")
ax.text(0,.91,"Reading the overlays",transform=ax.transAxes,color="#1e3440",fontsize=13,weight="bold")
ax.text(0,.78,"B    Visually unmarked disk\nI     Representative visible ink",transform=ax.transAxes,fontsize=11,va="top",linespacing=1.6)
ax.text(0,.55,"Purple contours trace color shifts toward\nthe marked reference within each field.\nAreas with weak dye may fall outside them.",transform=ax.transAxes,fontsize=10.5,va="top",linespacing=1.45)
ax.text(0,.26,"The lower dark band at point 5 is outside\nthe illuminated surface. Labels come from\nthe saved stage positions.",transform=ax.transAxes,fontsize=10.5,va="top",linespacing=1.45)
fig.savefig(base/"Fi3-visible-ink-regions.png",dpi=150)
with (base/"Fi3-reference-regions.csv").open("w",newline="",encoding="utf-8") as out:
    wr=csv.writer(out)
    wr.writerow(["point","ink_label","region","center_x_px","center_y_px","side_px","stage_x_mm","stage_y_mm","median_R_8bit","median_G_8bit","median_B_8bit"])
    wr.writerows(records)
