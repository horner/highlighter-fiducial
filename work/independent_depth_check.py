from pathlib import Path
import numpy as np
import cv2
import nd2

ROOT=Path("outputs/Surface-series/Runs")
FILES=[next((ROOT/d).glob("*.nd2")) for d in ("20261212_191602_762289_10x_nsparc","20261212_192213_249714_10x_ax")]

def load(path):
    with nd2.ND2File(path) as f:
        ch=next(i for i,c in enumerate(f.metadata.channels) if c.channel.excitationLambdaNm==488 and 'transmitDetector' not in c.microscope.modalityFlags)
        data=np.zeros((5,13,512,512),np.uint16)
        zz=np.zeros((5,13))
        events={e["Index"]:e for e in f.events() if "Index" in e}
        for k,idx in enumerate(f.loop_indices):
            p,z=idx["P"],idx["Z"]
            zz[p,z]=events[k]["Z Coord [µm]"]
            data[p,z]=f.read_frame(k)[ch]
        return data,zz

def curves(vol,window,stride):
    crd=np.arange(window//2,512-window//2+1,stride)
    energies=[]
    features=[]
    for im in vol:
        sqrt=np.sqrt(im.astype('f')+.375)
        smooth=cv2.GaussianBlur(sqrt,(0,0),1.5)
        dx=cv2.Sobel(smooth,cv2.CV_32F,1,0,ksize=3)
        dy=cv2.Sobel(smooth,cv2.CV_32F,0,1,ksize=3)
        energy=cv2.blur(dx*dx+dy*dy,(window,window))[np.ix_(crd,crd)]
        energies.append(energy)
        features.append(smooth-cv2.GaussianBlur(smooth,(0,0),5))
    return crd,np.stack(energies),np.stack(features)

def qc(sets,p,w=32,stride=16,out=None):
    modes=[]
    for vol,z in sets:
        grid,e,f=curves(vol[p],w,stride)
        # No axial smoothing. Restrict peaks to native measured planes.
        peak=e.argmax(axis=0);hi=e.max(axis=0)
        end=np.maximum(e[0],e[-1])/np.maximum(hi,1e-10)
        modes.append((f,peak,end,z[p,peak],e))
    f,k,er,z,e=modes[0];g,j,es,v,b=modes[1]
    r=np.zeros_like(z);axial=np.zeros_like(z)
    for y0,y in enumerate(grid):
        for x0,x in enumerate(grid):
            a=f[k[y0,x0],y-w//2:y+w//2,x-w//2:x+w//2].flatten()
            b_=g[j[y0,x0],y-w//2:y+w//2,x-w//2:x+w//2].flatten()
            r[y0,x0]=np.corrcoef(a,b_)[0,1] if min(a.std(),b_.std())>1e-8 else 0
            axial[y0,x0]=np.corrcoef(e[:,y0,x0],b[:,y0,x0])[0,1]
    basic=(k>0)&(k<12)&(j>0)&(j<12)
    mask=basic&(er<.85)&(es<.85)&(abs(v-z)<8.2)&(r>.55)&(axial>.65)
    text=[p+1,w,mask.sum(),mask.size, np.round(np.percentile(z[mask],[10,50,90]),1).tolist() if mask.any() else [], 
          np.round(np.percentile(v[mask]-z[mask],[10,50,90]),1).tolist() if mask.any() else [],int(basic.sum()),int(((k==12)&(j==12)).sum()), int(((k==12)|(j==12)).sum()),round(np.median(r),2)]
    # Shuffled-control AX field correspondence preserves z variation and weakens real texture match.
    print(text)
    if out is not None:
        np.savez_compressed(out, centers_px=grid-.5, mask=mask, ns_z=z, ax_z=v, 
                          ns_peak_index=k, ax_peak_index=j, xy_ncc=r, axial_r=axial,
                          ns_boundary_ratio=er,ax_boundary_ratio=es,
                          ns_global_mip=sets[0][0][p].max(axis=0),
                          ax_global_mip=sets[1][0][p].max(axis=0))
    return mask

if __name__=='__main__':
    data=[load(p) for p in FILES]
    for p in range(5):
        for w,step in ((16,8),(32,16),(48,16)):
            out=Path("work")/f"independent-surface-P{p+1}.npz" if w==32 else None
            qc(data,p,w,step,out)
