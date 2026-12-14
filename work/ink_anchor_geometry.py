from pathlib import Path
from itertools import combinations
import numpy as np
import pandas as pd
import cv2
import nd2
from PIL import Image
from scipy.ndimage import map_coordinates
from matplotlib import pyplot as plt
from matplotlib.patches import Polygon

out=Path("outputs")
frames=pd.read_csv(out/"Fluorescence_measurements.csv")
ref=pd.read_csv(out/"Fi3-reference-regions.csv").query("region == 'visible ink'")
xy0=frames.query("mode=='AX' and excitation_nm==488")[["x_um","y_um"]].to_numpy()
inkxy=ref[["stage_x_mm","stage_y_mm"]].to_numpy()*1000
file=Path(r"D:\dougfeducials\scan3-ho_0002.nd2")
with nd2.ND2File(file) as f:
    ch=f.frame_metadata(0).channels[0]; center=np.array(ch.position.stagePositionUm[:2])
    scale=f.voxel_size().x; width,height=f.sizes["X"],f.sizes["Y"]
    mat=np.diag([1,-1])@np.array(ch.volume.cameraTransformationMatrix).reshape((2,2))*scale
    disp=cv2.cvtColor(cv2.resize(f.asarray(),(795,786),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2RGB)
down=np.array([disp.shape[1]/width,disp.shape[0]/height])
def map_xy(points):
    return (np.linalg.solve(mat,(points-center).T).T+[width/2,height/2])*down
def to_stage(points):
    return (mat@(points/down-[width/2,height/2]).T).T+center

xy=map_xy(xy0)
ink_pix=map_xy(inkxy)
grid=np.indices(disp.shape[:2])[::-1].reshape(2,-1).T
stage=to_stage(grid)
mosaics={}; ownership={}
corners=[]
with nd2.ND2File(out/"AX_surface_stack.nd2") as f:
    seqs=[i for i,j in enumerate(f.loop_indices) if j["Z"]==1]
    names=[x.channel.name for x in f.metadata.channels]
    c=f.frame_metadata(seqs[0]).channels[0]; m=np.diag([1,-1])@np.array(c.volume.cameraTransformationMatrix).reshape(2,2)*f.voxel_size().x
    for band in ['GFP','Cy5']:
        plane=np.full(len(grid),np.nan);best=np.full(len(grid),1e10);src=np.full(len(grid),-1)
        for i,seq in enumerate(seqs):
            pos=xy0[i]
            scanxy=np.linalg.solve(m,(stage-pos).T).T+[256,256]
            dist=np.amax(np.abs(scanxy-256),axis=1)
            keep=(dist<255)&(dist<best)
            plane[keep]=map_coordinates(f.read_frame(seq)[names.index(band)].astype(float),[scanxy[keep,1],scanxy[keep,0]],order=1)
            src[keep]=i
            best[keep]=dist[keep]
        mosaics[band]=plane.reshape(disp.shape[:2])
        ownership[band]=src.reshape(disp.shape[:2])

fig,ax=plt.subplots(1,3,figsize=(14.5,6.4))
fig.subplots_adjust(top=.80,left=.032,bottom=.22,right=.985,wspace=.065)
fig.patch.set_facecolor("white")
fig.text(.032,.925,"Where the ink marks fall on the disk",weight="bold",fontsize=23,color="#18313b")
fig.text(.032,.864,"Same orientation and physical scale in all three panels  ·  circles mark saved stage positions",fontsize=12,color="#385862")
ax[0].imshow(disp)
for j,band in enumerate(['GFP','Cy5'],1):
    arr=mosaics[band]
    lo,hi=([55,1250] if band=='GFP' else [48,460])
    val=np.clip((arr-lo)/(hi-lo),0,1)
    canvas=np.empty(arr.shape+(3,))
    canvas[:]=[.81,.83,.82]
    col=np.repeat(np.nan_to_num(val)[...,None],3,axis=2)
    canvas[np.isfinite(arr)]=col[np.isfinite(arr)]
    ax[j].imshow(canvas)
for k,(a,title) in enumerate(zip(ax,["Brightfield overview","AX · 488 nm excitation","AX · 640 nm excitation"])):
    a.set_title(title,loc="left",fontsize=15,pad=10,weight="bold",color="#17303b");a.axis("off")
    a.set_xlim(55,743);a.set_ylim(710,65)
    for i,(x,y) in enumerate(xy,1):
        a.scatter(x,y,s=48,marker='o',facecolor='none',edgecolor='black',linewidth=2.2)
        a.scatter(x,y,s=48,marker='o',facecolor='none',edgecolor='white',linewidth=.8)
        a.annotate(str(i),(x,y),xytext=(5,7),textcoords='offset points',fontsize=10,weight='bold',color='white',bbox={'boxstyle':'circle,pad=.18','fc':'#164657','ec':'white','lw':.6})
    if k==0:
        tri=np.vstack([xy[[0,1,2]],xy[0]])
        a.plot(tri[:,0],tri[:,1],ls=(0,(4,3)),lw=1.45,color="#315077")
        a.plot([92,92+1000/scale*down[0]],[684,684],color="white",lw=3)
        a.text(92,669,"1 mm",color="white",weight='bold',fontsize=10)
fig.text(.032,.160,"Dashed triangle: saved positions 1–2–3 (1.99 mm²). Their 488 nm ink patches exceed local background in both detector modes.",fontsize=11,color="#17313b")
fig.text(.032,.112,"Gray = outside scanned fields. Overlapping fields use the view closest to its center. Linear displays: 55–1,250 AU at 488 nm and 48–460 AU at 640 nm.",fontsize=10,color="#516365")
fig.text(.032,.069,"1  BIC green      2  BIC yellow      3  Graffiti yellow      4  Graffiti green      5  Sharpie green",fontsize=10.5,color="#24454e")
fig.savefig('work/Ink-anchor-geometry.png',dpi=160)
