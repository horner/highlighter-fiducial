"""Axial fluorescence and raw plane comparison for the original fixed point-3 strips."""
from pathlib import Path
import json
import gzip
import hashlib
import numpy as np
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import PowerNorm
from matplotlib.patches import Rectangle

HERE=Path(__file__).resolve().parent
ROOT=HERE.parents[1]
SOURCE=ROOT/"work/channel-volume"
DEST=ROOT/"outputs/Surface-series/Graffiti-yellow-488nm-axial-profile.png"
meta=json.loads((SOURCE/"data.json").read_text(encoding="utf8"))
ink=(slice(128,384),slice(208,304))
local=(slice(128,384),slice(32,128))
color={"nsparc":"#00776d","ax":"#a44a16"}
titlecol="#18353c"; quiet="#416068"
plt.rcParams.update({"font.family":"DejaVu Sans","text.color":titlecol,"axes.labelcolor":titlecol,
                     "xtick.color":quiet,"ytick.color":quiet,"axes.edgecolor":"#94a6a7",
                     "font.size":10, "savefig.facecolor":"white"})
fig=plt.figure(figsize=(11,8.0),facecolor="white")
fig.text(.060,.942,"488 nm fluorescence persists at both ends of the stack",fontsize=22,weight="semibold")
fig.text(.061,.900,"Graffiti yellow · point 3 · 10× objective · same ink and reference regions in all 13 planes",fontsize=11.8,color=quiet)
ax=fig.add_axes([.123,.560,.575,.275])
ax.set_axisbelow(True); ax.grid(axis="y",color="#dce4e5",lw=.8);ax.spines[["top","right"]].set_visible(False)
ax.set_ylim(-3,108);ax.set_xlim(4268,4320);ax.set_xticks([4270,4280,4290,4300,4310,4320]);ax.set_yticks([0,25,50,75,100])
ax.set_ylabel("Fluorescence above local\nreference (% of own peak)",fontsize=10)
ax.set_xlabel("Ti2 stage Z (µm)",fontsize=10)
ax.axhline(50,ls=(0,(4,4)),color="#8f9f9f",lw=.9);ax.axhline(0,color="#576f72",lw=.9)
summaries={}
for name,s in meta["series"].items():
    ch=s["channels"]["488"]
    byt=gzip.decompress((SOURCE/ch["file"]).read_bytes())
    assert hashlib.sha256(byt).hexdigest()==ch["rawSha256"]
    stack=np.frombuffer(byt,"<u2").reshape(s["depth"],s["height"],s["width"])
    if name=="nsparc":ns=stack;nsz=np.array(s["zs"]);cal=s["xyUm"]
    signal=stack[(slice(None),)+ink].mean((1,2))-stack[(slice(None),)+local].mean((1,2))
    rel=100*signal/signal.max();z=np.array(s["zs"]);peak=int(rel.argmax())
    left=np.interp(50,rel[:peak+1],z[:peak+1]);right=np.interp(50,rel[peak:][::-1],z[peak:][::-1])
    summaries[name]=(rel[0],rel[-1],right-left)
    ax.plot(z,rel,marker="o" if name=="nsparc" else "s",label=name.upper(),markersize=4.5,lw=2,color=color[name])
    ax.plot([left,right],[50,50],lw=0,marker="|",ms=10,mew=1.4,color=color[name])
ax.legend(loc="upper right",frameon=False,fontsize=9,handlelength=2.0)
for name, y in [("nsparc",.806),("ax",.685)]:
    a,b,w=summaries[name]
    fig.text(.737,y,name.upper(),weight="bold",color=color[name],fontsize=12)
    fig.text(.737,y-.034,f"First plane  {a:.0f}%   ·   Last  {b:.0f}%",fontsize=9.5)
    fig.text(.737,y-.063,f"Half-maximum width  {w:.1f} µm",fontsize=9.5)
fig.text(.061,.448,"NSPARC planes at fixed display contrast",fontsize=13.5,weight="semibold")
for j,(k,left) in enumerate(zip((0,5,12),(.061,.371,.681))):
    a=fig.add_axes([left,.130,.252,.265])
    a.imshow(ns[k],cmap="gray",norm=PowerNorm(gamma=1/1.4,vmin=0,vmax=912),interpolation="nearest")
    a.set_axis_off();a.set_title(f"Plane {k+1}   ·   Z {nsz[k]:,.2f} µm",fontsize=10,loc="left",pad=5)
    if j==1:
        for x,c,ls in [(208,"#ffb656","-"),(32,"#68dceb","--")]:
            a.add_patch(Rectangle((x-.5,127.5),96,256,fill=False,edgecolor=c,linewidth=1,linestyle=ls))
    if j==0:
        a.plot([24,24+250/cal],[474,474],color="white",lw=2,solid_capstyle="butt")
        a.text(24,459,"250 µm",fontsize=8,color="white")
fig.text(.061,.085,"The solid amber box marks the ink and the dashed cyan box marks the local reference. Grayscale is fixed at 0–912 counts, gamma 1.4.",fontsize=9.3,color=quiet)
fig.text(.061,.047,"Each curve uses mean raw ink counts minus the same-plane reference and is scaled to its own peak. Half-maximum marks optical response width.",fontsize=9.2,color=quiet)
fig.savefig(DEST,dpi=165)
plt.close(fig)
from PIL import Image
im=Image.open(DEST);im.thumbnail((900,760));im.save(HERE/"axial_qa.png")
print(DEST,summaries)
