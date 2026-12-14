"""Measure local translation from NIS-Elements AX and NSPARC Z stacks.

Compare only the central Z plane and the same excitation wavelength, using an
81-by-81 pixel crop centered on the Fi3-selected marked patch. Search +/-12 px.
Preprocess each plane in its native orientation by square-root transform and
difference of Gaussian filters (sigma 1.2 and 7 px). This removes constant
offsets and smooth shading. NCC is unchanged by positive scaling. We quantify
template ambiguity using more distant displacements and spatial split-half
agreement, and check within-mode repeatability on the adjacent Z planes. This
measures correspondence of visible ink patterns, not instrumental resolution.
"""
from pathlib import Path
import cv2
import numpy as np
import pandas as pd
import nd2

ROOT=Path(__file__).resolve().parents[1]
OUTPUT=ROOT/'outputs'
RADIUS=40
SEARCH=12
CONTROL=36
FLOOR=.45
checks=pd.read_csv(OUTPUT/'Fluorescence_measurements.csv').query("type=='fluorescence'")
eps=1e-9
def dog(a):
    p=np.sqrt(np.asarray(a,np.float32)+3/8)
    return cv2.GaussianBlur(p,(0,0),1.2)-cv2.GaussianBlur(p,(0,0),7)
def ncc(a,b):
    aa=np.ravel(a)-np.mean(a);bb=np.ravel(b)-np.mean(b)
    return float(np.dot(aa,bb)/max(np.linalg.norm(aa)*np.linalg.norm(bb),eps))
def box(a,x,y,r):
    return a[y-r:y+r+1,x-r:x+r+1]
def set_of_planes(f,pindex,ci):
    indices=sorted((idx['Z'],i) for i,idx in enumerate(f.loop_indices) if idx['P']==pindex)
    assert len(indices)==3
    return [dog(f.read_frame(i)[ci]) for _,i in indices]
def peak_idx(mat):
    return np.array(np.unravel_index(np.argmax(mat),mat.shape),dtype=int)
def quadratic_shift(surface,loc):
    dy,dx=loc; sub=np.zeros(2)
    for axis in range(2):
        step=np.eye(2,dtype=int)[axis]
        if not (0<loc[axis]<surface.shape[axis]-1): continue
        left,mid,right=[surface[tuple(loc+t*step)] for t in (-1,0,1)]
        denom=2*(left-2*mid+right)
        if abs(denom)>eps:sub[axis]=np.clip((left-right)/denom,-.5,.5)
    return loc+sub
def measure(reg,za,zb):
    x,y=int(reg.ink_center_x_px),int(reg.ink_center_y_px)
    assert min(x,y,511-x,511-y)>RADIUS+CONTROL
    a=box(za[1],x,y,RADIUS);b=box(zb[1],x,y,RADIUS);bc=box(zb[1],x,y,RADIUS+CONTROL)
    # OpenCV always returns source sampled relative to target, i.e. opposite
    # sign to the correction to apply to the NSPARC image.
    cc=cv2.matchTemplate(bc,a,cv2.TM_CCOEFF_NORMED)
    local=cc[CONTROL-SEARCH:CONTROL+SEARCH+1,CONTROL-SEARCH:CONTROL+SEARCH+1]
    best=peak_idx(local); subsamp=quadratic_shift(local,best)-SEARCH
    r_best=float(local[tuple(best)])
    yy,xx=np.indices(cc.shape);rr=np.hypot(xx-CONTROL,yy-CONTROL)
    control=float(np.quantile(cc[(rr>=20)&(rr<=CONTROL)],.99))
    yy,xx=np.indices(a.shape);blocks=(yy//14+xx//14)%2
    # Independent displacement estimates from complementary checkerboards.
    maps=[]
    for parity in (0,1):
        mask=(blocks==parity); vals=np.empty_like(local)
        for iy,dy in enumerate(range(-SEARCH,SEARCH+1)):
            for ix,dx in enumerate(range(-SEARCH,SEARCH+1)):
                vals[iy,ix]=ncc(a[mask],box(zb[1],x+dx,y+dy,RADIUS)[mask])
        maps.append(vals)
    locs=[peak_idx(m) for m in maps]
    split_d=float(np.linalg.norm(locs[0]-locs[1]))
    heldout=min(float(maps[0][tuple(locs[1])]),float(maps[1][tuple(locs[0])]))
    repeat_a=min(ncc(a,box(z,x,y,RADIUS)) for z in (za[0],za[2]))
    repeat_b=min(ncc(b,box(z,x,y,RADIUS)) for z in (zb[0],zb[2]))
    passes=(r_best>=FLOOR and min(repeat_a,repeat_b)>=FLOOR and split_d<=2 and heldout>=FLOOR and r_best-control>.08 and max(abs(best-SEARCH))<SEARCH)
    smaller={}
    for side in (25,45,61):
        ra=side//2
        aa=box(za[1],x,y,ra)
        bb=box(zb[1],x,y,ra)
        smaller[f'ncc_nominal_{side}px']=round(ncc(aa,bb),4)
        csmall=cv2.matchTemplate(box(zb[1],x,y,ra+SEARCH),aa,cv2.TM_CCOEFF_NORMED)
        xy=peak_idx(csmall)-SEARCH
        smaller[f'best_dx_{side}px']=int(-xy[1]);smaller[f'best_dy_{side}px']=int(-xy[0])
    return {**smaller,'ncc_nominal':round(float(local[SEARCH,SEARCH]),4),'ncc_best_local':round(r_best,4),
            'AX_adjacent_z_min_ncc':round(repeat_a,4),'NSPARC_adjacent_z_min_ncc':round(repeat_b,4),
            'distant_offset_p99_ncc':round(control,4),'split_shift_disagreement_px':round(split_d,3),
            'heldout_min_ncc':round(heldout,4),'roi_center_x_px':x,'roi_center_y_px':y,
            'roi_width_px':2*RADIUS+1,'empirical_alignment_supported':bool(passes),
            'correction_for_NSPARC_dx_px':round(float(-subsamp[1]),3) if passes else '',
            'correction_for_NSPARC_dy_px':round(float(-subsamp[0]),3) if passes else '',
            'correction_for_NSPARC_dx_um':round(float(-subsamp[1]*reg.um_per_px_x),2) if passes else '',
            'correction_for_NSPARC_dy_um':round(float(-subsamp[0]*reg.um_per_px_y),2) if passes else ''}
def run():
    out=[]
    with nd2.ND2File(OUTPUT/'AX_surface_stack.nd2') as ax, nd2.ND2File(OUTPUT/'NSPARC_CF_surface_stack.nd2') as ns:
        assert ax.sizes['X']==ns.sizes['X']==512 and ax.sizes['Z']==ns.sizes['Z']==3
        for p in range(1,6):
            for nm in [405,488,561,640]:
                a=checks.query("point_id==@p and excitation_nm==@nm and mode=='AX'").iloc[0]
                b=checks.query("point_id==@p and excitation_nm==@nm and mode=='NSPARC'").iloc[0]
                assert abs(a.ink_center_x_px-b.ink_center_x_px)<=1 and abs(a.ink_center_y_px-b.ink_center_y_px)<=1
                za=set_of_planes(ax,p-1,a.channel_index-1);zb=set_of_planes(ns,p-1,b.channel_index-1)
                metric=measure(a,za,zb)
                out.append(dict(point=p,ink=a.ink,excitation_nm=nm,**metric))
    df=pd.DataFrame(out);df.to_csv(ROOT/'work/local_registration.csv',index=False,encoding='utf-8-sig')
    print(df[['point','excitation_nm','ncc_nominal','ncc_best_local','AX_adjacent_z_min_ncc','NSPARC_adjacent_z_min_ncc','split_shift_disagreement_px','distant_offset_p99_ncc','empirical_alignment_supported','correction_for_NSPARC_dx_px','correction_for_NSPARC_dy_px']].to_string(index=False))
if __name__=='__main__':run()
