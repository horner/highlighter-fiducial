"""Fixed-region fluorescence and transmitted-light focus comparison at 10× point 3."""
from pathlib import Path
import csv
import cv2
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import nd2
import numpy as np

here = Path(__file__).resolve().parent
src = next((here.parents[1]/'outputs/Surface-series/Runs/20261212_192213_249714_10x_ax').glob('*.nd2'))
with nd2.ND2File(src) as f:
    frames = []
    events = {r['Index']:r for r in f.events() if 'Index' in r}
    ns = [c.channel.name for c in f.metadata.channels]
    for k, ix in enumerate(f.loop_indices):
        if ix['P'] == 2:
            data = f.read_frame(k)
            frames.append((events[k]['Z Coord [µm]'],data[ns.index('TD')].copy(),data[ns.index('GFP')].copy()))
z,td,gfp=zip(*sorted(frames,key=lambda t:t[0]))
z=np.array(z); td=np.stack(td); gfp=np.stack(gfp)
roi=(slice(128,384),slice(32,128))

def grad(arr,sigma):
    sm=cv2.GaussianBlur(arr.astype(np.float32),(0,0),sigma)
    return cv2.Sobel(sm,cv2.CV_32F,1,0)**2+cv2.Sobel(sm,cv2.CV_32F,0,1)**2

def get_curve(arr,sig,region):
    energies=[grad(fr,sig)[region].mean() for fr in arr]
    return np.array(energies)/max(energies)

curves={}
for sigma in (1.2,2.):
    curves['left_weak_488_s'+str(sigma)] = get_curve(td,sigma,roi)
    curves['whole_field_s'+str(sigma)] = get_curve(td,sigma,(slice(None),slice(None)))
with (here/'P3-off-ink-curves.csv').open('w',newline='') as fp:
    wr=csv.writer(fp);wr.writerow(['ti2_z_um',*curves])
    for k,zz in enumerate(z):wr.writerow([round(zz,2),*[round(float(v[k]),4) for v in curves.values()]])

fig,axs=plt.subplots(1,3,figsize=(13.6,5.3),gridspec_kw={'width_ratios':[1,1,1.25]})
fig.subplots_adjust(left=.035,right=.983,bottom=.185,top=.79,wspace=.28)
fig.text(.035,.91,'Point 3  |  Focus alongside the Graffiti yellow ink',fontsize=20,weight='bold',color='#19373d')
fig.text(.035,.85,'AX 10×   ·   13 recorded Z planes at nominal 4 µm intervals',fontsize=11,color='#395762')
cent=8
for ax,im,title in zip(axs[:2],[np.max(gfp,axis=0),td[cent]],['488 nm, maximum projection','Transmitted light at Z 4301.94 µm']):
    lo,hi=np.percentile(im,[1,99.7]);ax.imshow(im,cmap='gray',vmin=lo,vmax=hi,interpolation='nearest')
    ax.add_patch(Rectangle((31.5,127.5),96,256,fc='none',ec='#23d9c7',lw=1.7))
    ax.plot([12,12+250/3.4363226353],[487,487],c='white',lw=3)
    ax.text(12,478,'250 µm',color='white',fontsize=8,weight='bold')
    ax.axis('off');ax.set_title(title,loc='left',fontsize=11,weight='bold')
ax=axs[2]
for key,label,color in [('left_weak_488_s1.2','Boxed region','#007c78'),('whole_field_s1.2','Whole field','#555171')]:
    ax.plot(z,curves[key],'o-',color=color,ms=3.7,label=label,linewidth=1.6)
ax.set(xlabel='Ti2 stage Z (µm)',ylabel='Focus score / peak',ylim=(.55,1.04))
ax.ticklabel_format(useOffset=False,style='plain',axis='x');ax.grid(axis='y',alpha=.23)
ax.spines[['top','right']].set_visible(False);ax.legend(loc='lower right',frameon=False,fontsize=9)
ax.set_title('Transmitted-light sharpness',loc='left',fontsize=11,weight='bold')
fig.text(.035,.055,'The boxed region has weak 488 nm fluorescence. Its transmitted texture sharpens around Z 4302 µm. The mineral interface itself is unlabelled.',fontsize=10,color='#365258')
fig.savefig(here/'P3-off-ink-focus.png',dpi=150,facecolor='white')
