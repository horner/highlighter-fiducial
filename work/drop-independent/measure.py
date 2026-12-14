"""Point-3 488-nm axial contrast from fixed ROIs selected on independent brightfield."""
from pathlib import Path
import json, csv
import cv2, nd2, numpy as np
from scipy.ndimage import distance_transform_edt
import hashlib

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
OUT=ROOT/"outputs"
metadata=json.loads((ROOT/"work/channel-volume/data.json").read_text())["series"]
mask4=cv2.imread(str(ROOT/"work/Fi3_masks/P3-visible-ink.png"),0).astype("f")/255

def geo(f,index):
    c=f.frame_metadata(index).channels[0]
    xy=np.array(c.position.stagePositionUm[:2])
    scale=f.voxel_size().x*np.diag([1,-1]) @ np.array(c.volume.cameraTransformationMatrix).reshape(2,2)
    return np.array([f.sizes["X"],f.sizes["Y"]])/2,xy,scale

def tiles(img,size):
    return img.reshape(512//size,size,512//size,size).mean((1,3))

curves=[]
widths=[]
with nd2.ND2File(OUT/"Optical_Fi3.nd2") as wide:
    center,stage,scale=geo(wide,2)
    bf=np.mean(wide.read_frame(2),axis=2).astype("f")
for key, data in metadata.items():
    with nd2.ND2File(OUT/"Surface-series"/data["source"]) as f:
        idx=[i for i,ix in enumerate(f.loop_indices) if ix["P"]==2]
        local_c,local_stage,local_scale=geo(f,idx[0])
        gy,gx=np.mgrid[:512,:512]
        physical=(np.stack((gx,gy),-1)-local_c)@local_scale.T+local_stage
        uv=(physical-stage)@np.linalg.inv(scale).T+center
        def remap(img):
            return cv2.remap(img,uv[:,:,0].astype("f"),uv[:,:,1].astype("f"),cv2.INTER_LINEAR,borderMode=cv2.BORDER_CONSTANT,borderValue=-1)
        mask,level=remap(mask4),remap(bf)
        native_idx=data["channels"]["488"]["nativeChannelIndex"]
        volume=np.stack([f.read_frame(i)[native_idx] for i in idx])
        assert hashlib.sha256(volume.astype("<u2").tobytes()).hexdigest()==data["channels"]["488"]["rawSha256"]
    for size in [16,32]:
        frac=tiles(mask,size)
        valid=(tiles(((level>=65)&(level<245)).astype("f"),size)>.95)
        valid[[0,-1],:]=False;valid[:,[0,-1]]=False
        tissue=valid&(frac>=.9); background=valid&(frac<=.02)
        # Compare fixed same-field controls with narrower or more separated reference bands.
        us=np.stack([tiles(im,size) for im in volume])
        dist=distance_transform_edt(~tissue)*size
        outside=distance_transform_edt(mask<.5)
        for method,t,b in [
            ("visible",tissue,background),
            ("local-bg",tissue,background&(dist<=100)),
            ("conservative-bg",tissue,background&(tiles(outside,size)>24)),
            ("strict-foreground",valid&(frac>.99),background),
        ]:
            if not np.any(b):continue
            fg=us[:,t];bg=us[:,b]
            ink=np.median(fg,axis=1)
            base=np.median(bg,axis=1)
            limit=np.percentile(bg,95,axis=1)
            delta=ink-base
            rel=delta/delta.max()
            above=np.flatnonzero(rel>=.5)
            if np.any(np.diff(above)!=1) or above[0]==0 or above[-1]+1>=len(rel):
                raise ValueError(f"No unique pair of half-peak brackets for {key} {method}")
            z=np.array(data["zs"])
            def half_between(left,right):
                return z[left]+(.5-rel[left])/(rel[right]-rel[left])*(z[right]-z[left])
            lower=half_between(above[0]-1,above[0])
            upper=half_between(above[-1],above[-1]+1)
            widths.append(dict(detector=key,tile_size=size,method=method,
              lower_um=lower,upper_um=upper,apparent_fwhm_um=upper-lower))
            print(key,size,method,'counts',t.sum(),b.sum(),'ends(vs peak)',np.round(delta[[0,-1]]/delta.max(),3),'peak z',data["zs"][np.argmax(delta)],
              'signal edges',np.round(ink[[0,-1]],2),'local background upper 95%',np.round(limit[[0,-1]],2),
              'fraction above 95%',np.round((fg>limit[:,None]).mean(axis=1)[[0,-1]],2))
            for k,z in enumerate(data["zs"]):
                curves.append(dict(detector=key,tile_size=size,method=method,plane=k+1,z_um=z,ink_n=t.sum(),reference_n=b.sum(),
                  ink_patch_median=ink[k],background_patch_median=base[k],background_patch_p95=limit[k],excess=delta[k],fraction_peak=delta[k]/delta.max(),
                  fraction_fg_above_bg95=(fg[k]>limit[k]).mean()))
            if method=="visible" and size==16:
                np.savez_compressed(HERE/f"{key}-masks.npz",ink=t,reference=b)
                print("profile",np.round(delta,2),"norm",np.round(delta/delta.max(),2))
                # Is each previously selected lateral patch brighter than the same per-plane background?
                print("above-p95",np.round(np.mean(fg>limit[:,None],axis=1),2))
with (HERE/"profiles.csv").open("w",newline="") as h:
    w=csv.DictWriter(h,fieldnames=list(curves[0]));w.writeheader();w.writerows(curves)
with (HERE/"widths.csv").open("w",newline="") as h:
    w=csv.DictWriter(h,fieldnames=list(widths[0]));w.writeheader();w.writerows(widths)
