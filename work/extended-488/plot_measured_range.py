from pathlib import Path
import csv
import json

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import nd2
import numpy as np

folder=Path((Path(__file__).with_name("this-run.txt")).read_text(encoding="utf8"))
stems=["P3-488-Z4052-4372-step2","P3-488-Z2052-4052-step25","P3-488-Z2162-2262-step2"]
def load(stem):
    base=folder/stem
    with (base/"extended-488-planes.csv").open(encoding="utf8") as f:
        rows=list(csv.DictReader(f))
    return rows,json.loads((base/"extended-488-summary.json").read_text(encoding="utf8"))

datasets=[load(s) for s in stems]
peak=datasets[0][1]["peak_net_counts"]
color=["#00665e","#426ba3","#b04a20"]
fig=plt.figure(figsize=(10,7.2),layout="constrained")
grid=fig.add_gridspec(2,4,height_ratios=[1.23,1])
full=fig.add_subplot(grid[0,:2])
near=fig.add_subplot(grid[0,2:])
for k,(rows,summary) in enumerate(datasets):
    z=[float(r["ti2_z_um"]) for r in rows]
    net=np.array([float(r["net_counts"]) for r in rows])
    full.plot(z,net,lw=1.1,c=color[k],marker=".",ms=2.5,label=["2 µm near focus","25 µm withdrawal survey","2 µm background check"][k])
    if k==0:
        near.plot(z,net/peak*100,color=color[0],lw=2)
        z1,z2=[summary[s]["half_maximum_z_um"] for s in ["lower","upper"]]
        near.plot([z1,z2],[50,50],"o-",color="#a64125",ms=4)
        near.annotate(f"{z2-z1:.1f} µm at half maximum",xy=((z1+z2)/2,50),xytext=(4252,72),
                      fontsize=9,ha="center",arrowprops=dict(arrowstyle="-",color="#943b24"),color="#943b24")
near.axvspan(4270,4318,color="#697575",alpha=.10,label="Earlier 13-plane range (approx.)")
full.axhline(0,color="0.5",lw=.6)
full.set_yscale("symlog",linthresh=1,linscale=.9)
full.set_yticks([0,1,10,100,500],labels=["0","1","10","100","500"])
full.set_ylim(-.35,850)
full.set_title("Measured signal across all three acquisitions",loc="left",size=11,fontweight="bold")
near.set_title("Fluorescence near focus",loc="left",size=11,fontweight="bold")
full.set_ylabel("Ink minus nearby background (counts)")
near.set_ylabel("Signal (% of peak)")
near.set_xlim(4180,4376)
for ax in [full,near]:
    ax.set_xlabel("Ti2 stage Z (µm)")
    ax.grid(axis="y",alpha=.20)
    ax.spines[["top","right"]].set_visible(False)
    ax.legend(fontsize=8,frameon=False,loc="upper left")
for k,(dataset,index,label) in enumerate([(1,2227,"Near background"),(0,4052,"Low-Z tail"),(0,4296,"Peak fluorescence"),(0,4372,"Highest Z sampled")]):
    rows=datasets[dataset][0]
    r=min(rows,key=lambda r:abs(float(r["ti2_z_um"])-index))
    with nd2.ND2File(folder/(stems[dataset]+".nd2")) as f:
        im=f.read_frame(int(r["native_frame_index"])).reshape(512,512).copy()
    ax=fig.add_subplot(grid[1,k])
    ax.imshow(im,cmap="gray",vmin=50,vmax=600,interpolation="nearest")
    for x,cl in [(208,"#ffaa3c"),(32,"#84c7ff")]:
        ax.add_patch(Rectangle((x,128),96,256,fill=False,edgecolor=cl,lw=.8))
    ax.set_title(f"{label}\nZ {float(r['ti2_z_um']):,.2f} µm",fontsize=9)
    ax.set_xlabel(f"Net {float(r['net_counts']):.2f} counts",fontsize=9)
    ax.set_xticks([]);ax.set_yticks([])
fig.suptitle("Graffiti yellow at point 3  •  488 nm, AX, 10×",fontweight="bold",fontsize=16,ha="left",x=.04)
fig.supxlabel("All four images use the same 50–600-count display. Orange outlines the ink region. Blue outlines the background region.",fontsize=9)
fig.savefig(folder/"P3-488-measured-range.png",dpi=135,facecolor="white")
