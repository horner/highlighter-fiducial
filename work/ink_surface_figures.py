"""Static report figures for the measured 10x focus grids and a native XZ section."""
import csv
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.colors import Normalize, LinearSegmentedColormap
from matplotlib.ticker import MaxNLocator
from mpl_toolkits.mplot3d.art3d import Poly3DCollection
import numpy as np

from ink_surface_analysis import FILES, OUT, WORK, read_native

INK="#183941"
MUTED="#486368"
plt.rcParams.update({"font.family":"DejaVu Sans","text.color":INK,"axes.labelcolor":INK,
                     "axes.edgecolor":"#8aa09d","xtick.color":MUTED,"ytick.color":MUTED})


def overview(fields):
    fig=plt.figure(figsize=(11.5,9.4),facecolor="#ffffff")
    fig.subplots_adjust(left=.065,right=.95,top=.845,bottom=.15,hspace=.24,wspace=.12)
    fig.text(.056,.945,"The fluorescent layer at 10×",fontsize=26,weight="semibold")
    fig.text(.057,.902,"Best-focus Z from paired 488 nm stacks   ·   55 µm sampling patches   ·   12× vertical exaggeration",fontsize=12,color=MUTED)
    cmap=LinearSegmentedColormap.from_list("depth",["#2d4b8b","#2f9d8b","#f8b944"])
    norm=Normalize(-16,16)
    for pos,f in enumerate(fields[:4],1):
        ax=fig.add_subplot(2,2,pos,projection="3d",computed_zorder=False)
        arr=np.array(f["z"],dtype=float)
        step=f["stepXY"]; extent=step*f["width"]
        y,x=np.where(np.isfinite(arr))
        v=arr[y,x]-f["reference"]
        vertices=[[(xx*step,yy*step,zz),((xx+1)*step,yy*step,zz),((xx+1)*step,(yy+1)*step,zz),(xx*step,(yy+1)*step,zz)]
                  for xx,yy,zz in zip(x,y,v)]
        patches=Poly3DCollection(vertices,facecolors=cmap(norm(v)),edgecolors=(.1,.2,.23,.13),linewidths=.27)
        ax.add_collection3d(patches)
        ax.set(xlim=(0,extent),ylim=(0,extent),zlim=(-20,20))
        ax.set_box_aspect((extent,extent,40*12),zoom=1.12)
        ax.set_proj_type("ortho")
        ax.view_init(32,-58)
        for axis in (ax.xaxis,ax.yaxis,ax.zaxis):
            axis.set_pane_color((.955,.972,.965,1))
            axis._axinfo["grid"].update({"color":"#c6d4d1","linewidth":.45})
        ax.set_xticks([0,800,1600]);ax.set_yticks([0,800,1600]);ax.set_zticks([-16,0,16])
        ax.tick_params(labelsize=8,pad=0)
        ax.set_xlabel("X (µm)",fontsize=9,labelpad=1);ax.set_ylabel("Y (µm)",fontsize=9,labelpad=1)
        ax.set_zlabel("ΔZ (µm)",fontsize=9,labelpad=1)
        ax.text2D(-.06,1.06,f["label"],transform=ax.transAxes,fontsize=15,weight="bold")
        ax.text2D(-.06,.98,f"{100*f['coverage']:.0f}% of field   ·   median Z {f['reference']:,.1f} µm",transform=ax.transAxes,fontsize=9.4,color=MUTED)
    bar=fig.colorbar(plt.cm.ScalarMappable(norm=norm,cmap=cmap),cax=fig.add_axes([.62,.089,.31,.017]),orientation="horizontal",ticks=[-16,-8,0,8,16])
    bar.set_label("ΔZ from each field’s median (µm)",fontsize=10)
    bar.outline.set_visible(False)
    fig.text(.058,.095,"Sharpie green",fontsize=12,weight="bold")
    fig.text(.058,.066,"No supported surface within its 48 µm scan.",fontsize=10.5,color=MUTED)
    fig.savefig(OUT/"3D-surface-overview.png",dpi=145,facecolor="white")
    plt.close(fig)


def xz(fields):
    row=16; size=16; point=2
    fig,axes=plt.subplots(2,1,sharex=True,figsize=(10.6,4.7),facecolor="white")
    fig.subplots_adjust(left=.113,right=.975,top=.79,bottom=.145,hspace=.33)
    f=fields[point]
    selected=np.array(f["z"][row],dtype=float)
    x=(np.arange(f["width"])+.5)*f["stepXY"]
    with (WORK/"ink-3d-patch-audit.csv").open(encoding="utf8") as s:
        samples=[r for r in csv.DictReader(s) if int(r["point"])==point+1 and int(r["row"])==row]
    fig.text(.041,.918,"A section through Graffiti yellow",fontsize=21,weight="semibold")
    fig.text(.042,.848,"The same 55 µm-wide strip across the field. Rings mark the accepted focus plane in each detector.",fontsize=10.7,color=MUTED)
    for idx,(p,ax,label) in enumerate(zip(FILES,axes,["NSPARC","AX"])):
        data,px=read_native(p)
        zs,xy,vol=data[point]
        stripe=vol[:,row*size:(row+1)*size,:].mean(axis=1)
        sx=np.arange(stripe.shape[1]+1)*px
        edges=np.r_[zs[0]-(zs[1]-zs[0])/2,(zs[1:]+zs[:-1])/2,zs[-1]+(zs[-1]-zs[-2])/2]
        hi=np.percentile(stripe,99);st=np.arcsinh(stripe/max(hi*.04,1))
        ax.pcolormesh(sx,edges,st,cmap="magma",vmin=0,vmax=np.arcsinh(hi/max(hi*.04,1)),rasterized=True)
        y=selected if idx==0 else np.array([float(r["ax_peak_z_um"]) if int(r["retained"]) else np.nan for r in samples])
        ax.scatter(x,y,facecolors="none",edgecolors="#abfff2",linewidths=.9,s=21)
        ax.set_xlim(0,sx[-1]);ax.set_ylim(edges[0],edges[-1]);ax.ticklabel_format(style="plain",useOffset=False,axis="y")
        ax.set_ylabel("Ti2 Z (µm)",fontsize=9)
        ax.yaxis.set_major_locator(MaxNLocator(3));ax.tick_params(labelsize=8.5)
        ax.text(.012,.80,label,transform=ax.transAxes,color="white",weight="bold",fontsize=9,
                bbox={"boxstyle":"round,pad=.22","facecolor":"#271633","edgecolor":"none","alpha":.86})
    axes[-1].set_xlabel("Distance along image X (µm)",fontsize=10)
    fig.savefig(WORK/"ink-3d-cross-section.png",dpi=140,facecolor="white")
    plt.close(fig)


if __name__=="__main__":
    fields=json.loads((WORK/"ink-surface-data.json").read_text(encoding="utf8"))["fields"]
    overview(fields);xz(fields)
