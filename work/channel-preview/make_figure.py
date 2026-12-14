"""Build a five-panel static preview from orthographic projections of the four native stacks."""
from pathlib import Path
import json
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image

HERE=Path(__file__).resolve().parent
OUT=HERE.parents[1]/"outputs"/"Surface-series"
labels={405:"#6094ff",488:"#53ef81",561:"#ffab50",640:"#eb65de"}
individual={wave:np.asarray(Image.open(HERE/f"full-{wave}.ppm")) for wave in labels}
merged=np.asarray(Image.open(HERE/"full-merged.ppm"))
corners=json.loads((HERE/"full-hull.json").read_text())
hull=np.asarray([*corners,corners[0]])
plt.rcParams.update({"font.family":"DejaVu Sans","font.size":10,"text.color":"#1b3942"})
fig=plt.figure(figsize=(13.0,7.75),facecolor="white")
fig.text(.042,.925,"Graffiti yellow in four fluorescence channels",weight="bold",fontsize=23.5)
fig.text(.044,.87,"Point 3   ·   NSPARC CF   ·   10× objective   ·   13 recorded planes through 48 µm",fontsize=13.0,color="#4a656b")

def panel(rgb,x,y,w,h,caption,swatch=None):
    ax=fig.add_axes([x,y,w,h],facecolor="black")
    ax.imshow(rgb,interpolation="bilinear",origin="upper")
    ax.plot(hull[:,0]-.5,hull[:,1]-.5,linewidth=.55,dashes=(3,3),color="#78918d",alpha=.7)
    ax.set_xlim(-.5,rgb.shape[1]-.5)
    ax.set_ylim(rgb.shape[0]-.5,-.5)
    ax.set_axis_off()
    ax.set_aspect("equal",adjustable="box",anchor="W")
    ax.text(.075 if swatch else .006,1.025,caption,transform=ax.transAxes,va="bottom",fontsize=12 if swatch else 15,weight="bold")
    if swatch:
        ax.plot([.025],[1.071],marker="o",markersize=7,mec="#555e61",mew=.5,
                mfc=swatch,transform=ax.transAxes,clip_on=False)
    return ax

panel(merged,.043,.17,.472,.633,"All four channels")
for i,wave in enumerate(labels):
    x=(.536,.765)[i%2]; y=(.505,.170)[i//2]
    panel(individual[wave],x,y,.202,.272,f"{wave} nm",labels[wave])
fig.text(.044,.091,"Maximum intensity along each viewing ray   ·   8× vertical exaggeration   ·   Field width 1.76 mm",fontsize=11.1,color="#294750")
fig.text(.044,.047,"Colors label excitation channels. Each channel has its own contrast setting. The 561 and 640 nm signals are weak in this stack.",fontsize=10.1,color="#4a656b")
fig.savefig(OUT/"Graffiti-yellow-four-channel-volume.png",dpi=158,facecolor="white")
plt.close(fig)
