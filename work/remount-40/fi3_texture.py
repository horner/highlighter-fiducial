"""Measure axial variation in Fi3 brightfield texture at several spatial scales."""
import csv
import json
from pathlib import Path
import sys

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import nd2
import numpy as np

from qc40 import inspect_tile, write_csv


def analyze(out):
    config=json.loads((out/"summary.json").read_text())
    planes=list(csv.DictReader((out/"planes.csv").open(encoding="utf8")))
    z=np.array([float(q["stage_z_um"]) for q in planes])
    # Downsample exactly 4× only when the native dimensions are divisible by four.
    h,w=config["image_native_yx"]
    px,py=config["pixel_xy_um"]
    if h%4 or w%4 or abs(px-py)>0.01*px:
        raise ValueError("Expected a Fi3 camera field admitting isotropic fourfold reduction")
    sigma=np.array([1,2,4,8,12],float)
    by_plane=[]
    with nd2.ND2File(config["source"]) as f:
        for row in planes:
            green=f.read_frame(int(row["native_frame"]))[...,1]
            im=cv2.resize(green,(w//4,h//4),interpolation=cv2.INTER_AREA).astype(np.float32)
            features=[]
            for s in sigma:
                band=cv2.GaussianBlur(im,(0,0),s)-cv2.GaussianBlur(im,(0,0),3*s)
                energy=np.square(band)
                features.append([float(b.mean()) for y in np.array_split(energy,5,axis=0)
                                for b in np.array_split(y,5,axis=1)])
            by_plane.append(features)
    scores=np.asarray(by_plane)
    tile_rows=[]; profiles=[]; bands=[]
    fig,axes=plt.subplots(1,2,figsize=(11.0,4.3),constrained_layout=True,gridspec_kw={"width_ratios":[1.7,1]})
    ax=axes[0]
    for j,s in enumerate(sigma):
        v=scores[:,j]
        normalized=v/np.maximum(v.max(0),1e-12)
        median=np.median(normalized,axis=1)
        a,b=s*px*4,s*px*12
        picks=[inspect_tile(t,z,0) for t in v.T]
        good=[float(z[k]) for k,status in picks if status=="bracketed"]
        bands.append(dict(inner_sigma_um=a,outer_sigma_um=b,bracketed_tiles=len(good),
                          median_bracketed_z_um=float(np.median(good)) if good else None,
                          min_bracketed_z_um=min(good) if good else None,max_bracketed_z_um=max(good) if good else None,
                          max_median_profile_z_um=float(z[np.argmax(median)])))
        for i,(k,status) in enumerate(picks):
            tile_rows.append(dict(inner_sigma_um=a,outer_sigma_um=b,tile=i+1,
                peak_stage_z_um=float(z[k]),low_endpoint_to_peak=normalized[0,i],
                high_endpoint_to_peak=normalized[-1,i],status=status))
        for k in range(len(z)):
            row=dict(inner_sigma_um=a,outer_sigma_um=b,stage_z_um=z[k],median_normalized_score=median[k])
            row.update({f"tile_{i+1}_raw_counts_squared":t for i,t in enumerate(v[k])})
            profiles.append(row)
        ax.plot(z,median,label=f"{a:.2f}–{b:.2f} µm",lw=2.1)
        if j==1:
            moderate=np.array([z[k] if st=="bracketed" else np.nan for k,st in picks]).reshape(5,5)
    ax.set_xlabel("Measured stage Z (µm)")
    ax.set_ylabel("Median tile contrast energy / tile peak")
    ax.set_title("Optical texture through focus",loc="left")
    ax.legend(title="Gaussian filter σ",fontsize=8,frameon=False)
    ax.spines[["right","top"]].set_visible(False)
    ax.grid(axis="y",alpha=.18)
    ax=axes[1]
    ax.set_facecolor("#dce0e3")
    heat=ax.imshow(moderate,cmap="viridis",vmin=z[0],vmax=z[-1])
    ax.set_title(f"Bracketed tile peaks\n{sigma[1]*px*4:.2f}–{sigma[1]*px*12:.2f} µm filter σ")
    ax.set_xticks([]); ax.set_yticks([])
    cb=fig.colorbar(heat,ax=ax,shrink=.85); cb.set_label("Measured stage Z (µm)")
    fig.savefig(out/"texture-scale.png",dpi=160)
    plt.close(fig)
    write_csv(out/"texture-tiles.csv",tile_rows)
    write_csv(out/"texture-profiles.csv",profiles)
    (out/"texture-summary.json").write_text(json.dumps(bands,indent=2),encoding="utf8")


if __name__=="__main__":
    analyze(Path(sys.argv[1]))
