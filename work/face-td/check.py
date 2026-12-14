from pathlib import Path
import numpy as np
import cv2
import nd2
import json, csv
import sys
from scipy.ndimage import median_filter

work=Path(__file__).resolve().parent
sys.path.insert(0,str(work.parent))
from ink_surface_analysis import FILES,NAMES

field=json.loads((work.parent/'ink-surface-data.json').read_text())['fields']
def tilemean(raw,w):
    z,y,x=raw.shape
    return raw.reshape(z,y//w,w,x//w,w).mean(axis=(2,4))
def foc(raw,s):
    dx=[];dy=[]
    for sl in raw:
        im=cv2.GaussianBlur(sl.astype('float32'),(0,0),s)
        dx.append(cv2.Sobel(im,cv2.CV_32F,1,0)**2)
        dy.append(cv2.Sobel(im,cv2.CV_32F,0,1)**2)
    return np.stack(dx),np.stack(dy)
with nd2.ND2File(FILES[1]) as f:
    print(f.sizes,f.voxel_size())
    names=[c.channel.name for c in f.metadata.channels]
    ctd=names.index('TD'); cg=names.index('GFP')
    events={ev['Index']:ev for ev in f.events() if 'Index' in ev}
    sink=[[] for i in range(5)]
    for i,ix in enumerate(f.loop_indices):
        td,gfp=f.read_frame(i)[[ctd,cg]]
        sink[ix['P']].append((events[i]['Z Coord [µm]'],td,gfp))

rows=[]
for fi,vals in enumerate(sink):
    z,td,gfp=zip(*sorted(vals,key=lambda t:t[0]));z=np.array(z);td=np.stack(td);gfp=np.stack(gfp)
    print('\nP',fi+1,NAMES[fi],z.round(2))
    mip=gfp.max(axis=0)
    w=32
    m=tilemean(mip[None],w)[0]
    brights=[m<=np.percentile(m,25),m>=np.percentile(m,75),np.ones_like(m,bool)]
    fluor_z=np.array(field[fi]['z'],dtype=float)
    fluor_med=np.nanmedian(fluor_z.reshape(16,2,16,2),axis=(1,3))
    for sigma in (1.2,2.,3.):
        dx,dy=foc(td,sigma)
        tx=tilemean(dx,w);ty=tilemean(dy,w);ds=tx+ty
        norm=ds/ds.max(0)
        peak=ds.argmax(0); px=tx.argmax(0);py=ty.argmax(0)
        end=np.maximum(norm[0],norm[-1])
        # broad physical agreement vs 488 image Z; do not assume low fluorescence means bare.
        use=(peak>0)&(peak<len(z)-1)&(end<=.8)&(np.abs(px.astype(int)-py.astype(int))<=2)
        for label,msk in zip(['dim','bright','all'],brights):
            curve=np.median(norm[:,msk],axis=1)
            good=msk&use
            print(sigma,label,'n',int(good.sum()),'median/10-90Z',np.round(np.percentile(z[peak[good]],[10,50,90]),1) if good.any() else None,
                  'curve',np.round(curve,2),'fieldpeakplane',int(curve.argmax())+1,
                  'deltaZ',np.round(np.nanmedian(z[peak[good]]-fluor_med[good]),1) if good.any() else None)
        if sigma==1.2:
            for y,x in np.ndindex(m.shape):
                rows.append((fi+1,y,x,m[y,x],float(z[peak[y,x]]),round(end[y,x],4),int(use[y,x]),float(z[px[y,x]]),float(z[py[y,x]]),fluor_med[y,x]))
    population=np.median(td,axis=(1,2));print('TDmed',population)
with (work/'patches.csv').open('w',newline='') as f:
    wr=csv.writer(f);wr.writerow(['point','row32','col32','gfp_mip_mean','td_peak_z','edge_fraction','passes_gradient_xy_check','dx_peak_z','dy_peak_z','median_screened_fluor_z']);wr.writerows(rows)
