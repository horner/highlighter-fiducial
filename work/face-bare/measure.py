"""Assess focused texture in regions outside the independent 4x Fi3 visible-ink mask."""
from pathlib import Path
import sys
import csv
import pandas as pd
import cv2
import numpy as np
import nd2

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
OUT=ROOT/"outputs"
SURVEY=OUT/"Surface-series/Focus-surveys"
NAMES=["BIC green","BIC yellow","Graffiti yellow","Graffiti green","Sharpie green"]
PATCH=64
X0=16
def tile(a):
    return a[:,X0:X0+22*PATCH].reshape(16,PATCH,22,PATCH).transpose(0,2,1,3)

def get_geom(f,i):
    meta=f.frame_metadata(i).channels[0]
    m=np.diag([1,-1]) @ np.array(meta.volume.cameraTransformationMatrix).reshape(2,2)*f.voxel_size().x
    p=np.array(meta.position.stagePositionUm[:2])
    return np.array([f.sizes["X"],f.sizes["Y"]]),p,m

def reproject(img,src,tgt):
    # Remap from native coordinate system of target, represented at half scale.
    ss,sp,sm=src
    ts,tp,tm=tgt
    yy,xx=np.mgrid[:ts[1]//2,:ts[0]//2]
    uv=np.stack([xx*2+.5-ts[0]/2,yy*2+.5-ts[1]/2],axis=-1)
    target=uv@tm.T+tp
    ip=(target-sp)@np.linalg.inv(sm).T+ss/2
    return cv2.remap(img,ip[:,:,0].astype('f'),ip[:,:,1].astype('f'),cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=255)

ref=nd2.ND2File(OUT/"Optical_Fi3.nd2")
fl=nd2.ND2File(next((OUT/"Surface-series/Runs").glob("*191602*/*.nd2")))
files=[next(SURVEY.rglob("*five-inks*.nd2")),next(SURVEY.rglob("*P1-P2-P5*.nd2"))]
recs=[]
for src in files:
    with nd2.ND2File(src) as f:
        narrow=f.sizes["Z"]==9
        groups=[0,1,4] if narrow else list(range(5))
        events={r["Index"]:r for r in f.events() if "Index" in r}
        for fpi,p in enumerate(groups):
            g=next(i for i,idx in enumerate(f.loop_indices) if idx["P"]==fpi)
            fi=next(i for i,idx in enumerate(fl.loop_indices) if idx["P"]==p)
            rg=get_geom(ref,p); sg=get_geom(f,g); fg=get_geom(fl,fi)
            mask=cv2.imread(str(ROOT/f"work/Fi3_masks/P{p+1}-visible-ink.png"),0)
            mapped=reproject(mask,rg,sg)
            frac=tile(mapped/255.).mean((2,3))
            refim=cv2.cvtColor(ref.read_frame(p),cv2.COLOR_BGR2GRAY)
            light=tile(reproject(refim,rg,sg)).mean((2,3))
            chid=[i for i,ch in enumerate(fl.metadata.channels) if ch.channel.excitationLambdaNm==488][0]
            mip=np.maximum.reduce([fl.read_frame(i)[chid] for i,idx in enumerate(fl.loop_indices) if idx["P"]==p]).astype('f')
            strength=tile(reproject(mip,fg,sg)).mean((2,3))
            zed=[]; focus=[]; coarse=[]; photo=[]
            for i,idx in enumerate(f.loop_indices):
                if idx["P"]!=fpi:continue
                zed.append(events[i]["Z Coord [µm]"])
                img=cv2.cvtColor(cv2.resize(f.read_frame(i),None,fx=.5,fy=.5,interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
                photo.append(tile(img).mean((2,3)))
                for sigma,measurements in [(1.,focus),(2.,coarse)]:
                    smooth=cv2.GaussianBlur(img.astype('f'),(0,0),sigma)
                    dx=cv2.Sobel(smooth,cv2.CV_32F,1,0,ksize=3)
                    dy=cv2.Sobel(smooth,cv2.CV_32F,0,1,ksize=3)
                    measurements.append(tile(dx*dx+dy*dy).mean((2,3))/np.maximum(photo[-1],1)**2)
            zed=np.array(zed)
            np.savez_compressed(HERE/f"curves-P{p+1}-{'fine' if narrow else 'wide'}.npz",z=zed,focus=np.stack(focus),coarse=np.stack(coarse),ink_fraction=frac,td=light,fluorescence=strength)
            focus=np.stack(focus);coarse=np.stack(coarse)
            r,c=np.indices(frac.shape)
            peak=focus.argmax(0); cp=coarse.argmax(0); mx=focus[peak,r,c]
            ep=np.maximum(focus[0],focus[-1])/np.maximum(mx,1e-18)
            lo,hi=zed.min(),zed.max()
            for y,x in np.ndindex(frac.shape):
                xx=X0+PATCH*(x+.5); yy=PATCH*(y+.5); stage=sg[2]@(np.array([xx*2-.5,yy*2-.5])-sg[0]/2)+sg[1]
                recs.append(dict(point=p+1,source="fine" if narrow else "wide",row=y,col=x,x_um=stage[0],y_um=stage[1],ink_frac=frac[y,x],ref_luminance=light[y,x],mean_plane=np.mean(photo,axis=0)[y,x],gfp_mip=strength[y,x],focus_z=zed[peak[y,x]],coarse_z=zed[cp[y,x]],ends_vs_peak=ep[y,x],focus_score=mx[y,x],start_z=lo,end_z=hi))
ref.close();fl.close()
pd.DataFrame(recs).to_csv(HERE/"patches.csv",index=False)
