"""Map local 488 nm focus in co-registered AX/NSPARC stacks on their measured Z grid."""
import base64
import csv
import io
import json
from pathlib import Path

import cv2
import nd2
import numpy as np
from PIL import Image
from scipy import ndimage

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs/Surface-series"
WORK = ROOT / "work"
FILES = [OUT / "Runs/20261212_191602_762289_10x_nsparc/10x_nsparc.nd2",
         OUT / "Runs/20261212_192213_249714_10x_ax/10x_ax.nd2"]
NAMES = ["BIC green", "BIC yellow", "Graffiti yellow", "Graffiti green", "Sharpie green"]


def read_native(path):
    with nd2.ND2File(path) as f:
        assert (f.sizes["P"], f.sizes["Z"], f.sizes["Y"], f.sizes["X"]) == (5, 13, 512, 512)
        channels = f.metadata.channels
        ci, = [i for i,c in enumerate(channels) if c.channel.excitationLambdaNm == 488
               and "transmitDetector" not in c.microscope.modalityFlags]
        events = {r["Index"]:r for r in f.events() if "Index" in r}
        sets = [[] for _ in NAMES]
        for i, ix in enumerate(f.loop_indices):
            r = events[i]
            ch = f.frame_metadata(i).channels[ci]
            assert ch.microscope.objectiveMagnification == 10
            sets[ix["P"]].append((r["Z Coord [µm]"], r["X Coord [µm]"], r["Y Coord [µm]"], f.read_frame(i)[ci].copy()))
        assert abs(f.voxel_size().x - f.voxel_size().y) < .001
        px = f.voxel_size().x
    fields = []
    for values in sets:
        z, x, y, raw = zip(*sorted(values,key=lambda r:r[0]))
        assert len(z) == 13 and np.max(np.abs(np.diff(z)-4)) < .3
        assert np.ptp(x) < .5 and np.ptp(y) < .5
        fields.append((np.array(z), np.median([x,y],axis=1), np.stack(raw)))
    return fields, px


def features(raw):
    texture, energy = [], []
    for im in raw:
        smooth = cv2.GaussianBlur(np.sqrt(im.astype(np.float32)+.375),(0,0),1.5)
        texture.append(smooth-cv2.GaussianBlur(smooth,(0,0),5.5))
        dx = cv2.Sobel(smooth,cv2.CV_32F,1,0,ksize=3)
        dy = cv2.Sobel(smooth,cv2.CV_32F,0,1,ksize=3)
        energy.append(dx*dx+dy*dy)
    return np.stack(energy), np.stack(texture)


def tiling(stack, size):
    n,y,x=stack.shape
    return stack.reshape(n,y//size,size,x//size,size).transpose(0,1,3,2,4)


def corr(a,b,axis):
    a = a-a.mean(axis=axis,keepdims=True)
    b = b-b.mean(axis=axis,keepdims=True)
    return (a*b).sum(axis=axis)/np.maximum(1e-12,np.sqrt((a*a).sum(axis=axis)*(b*b).sum(axis=axis)))


def projection_uri(raw):
    im=raw.max(axis=0)
    hi=np.quantile(im,.995)
    display=np.round(255*np.arcsinh(np.minimum(im,hi)/max(1,hi*.05))/np.arcsinh(hi/max(1,hi*.05))).astype('uint8')
    buf=io.BytesIO()
    Image.fromarray(display).save(buf,format="PNG")
    return "data:image/png;base64,"+base64.b64encode(buf.getvalue()).decode()


def summarize_patches(za, zb, ea, eb, ta, tb, size):
    sa=tiling(ea,size).mean(axis=(3,4))
    sb=tiling(eb,size).mean(axis=(3,4))
    ia=sa.argmax(axis=0)
    ib=sb.argmax(axis=0)
    r,c=np.indices(ia.shape)
    maxa=sa[ia,r,c];maxb=sb[ib,r,c]
    sita=np.maximum(sa[0],sa[-1])/np.maximum(maxa,1e-12)
    sitb=np.maximum(sb[0],sb[-1])/np.maximum(maxb,1e-12)
    ci=ia
    ra=tiling(ta,size)[ci,r,c]
    rb=tiling(tb,size)[ci,r,c]
    spatial=corr(ra,rb,axis=(2,3))
    # Reject a competing peak three or more planes away when it is separated
    # from the primary one by a distinct trough. Broad single peaks may pass.
    def unique_peak(s,primary):
        bad = np.zeros(primary.shape,bool)
        mx=s.max(axis=0)
        for k in range(1,len(s)-1):
            rival=(s[k]>=s[k-1]) & (s[k]>=s[k+1]) & (s[k]>=.90*mx) & (np.abs(primary-k)>=3)
            if rival.any():
                for i,j in zip(*np.nonzero(rival)):
                    lo,hi=sorted((int(primary[i,j]),k))
                    if s[lo:hi+1,i,j].min()<.85*min(s[k,i,j],mx[i,j]):
                        bad[i,j]=True
        return ~bad
    axial=corr(sa,sb,axis=0)
    good=((ia>0)&(ia<12)&(ib>0)&(ib<12)&(sita<=.8)&(sitb<=.8)
          &(np.abs(za[ia]-zb[ib])<=4.3)&(spatial>=.60)&(axial>=.70)&unique_peak(sa,ia)&unique_peak(sb,ib))
    return good,ia,ib,spatial,axial,sita,sitb


def main():
    ns,px=read_native(FILES[0]); ax,pb=read_native(FILES[1])
    assert abs(px-pb)<.001
    fields=[];rows=[]
    for p,((za,xya,rawa),(zb,xyb,rawb)) in enumerate(zip(ns,ax)):
        assert np.max(np.abs(za-zb))<.4 and np.linalg.norm(xya-xyb)<.5
        ea,ta=features(rawa);eb,tb=features(rawb)
        size=16
        good,ia,ib,spatial,axial,sita,sitb=summarize_patches(za,zb,ea,eb,ta,tb,size)
        check=summarize_patches(za,zb,ea,eb,ta,tb,size*2)[0]
        candidates=int(good.sum())
        components, _ = ndimage.label(good)  # 4-neighbour connectivity in two dimensions
        sizes=np.bincount(components.ravel())
        good &= sizes[components]>=4
        z=za[ia]
        print(p+1,NAMES[p],int(good.sum()),good.size,"coarse fraction",round(check.mean(),3),
              "z range",np.round(np.percentile(z[good],[0,10,50,90,100]),1) if good.any() else None,flush=True)
        measured=[[round(float(v),2) if flag else None for v,flag in zip(zrow,grow)] for zrow,grow in zip(z,good)]
        field={"label":NAMES[p],"width":int(good.shape[1]),"height":int(good.shape[0]),"stepXY":float(px*size),
               "z":measured,"image":projection_uri(rawa),"reference":float(np.median(z[good])) if good.any() else None,
               "reason":"The 488 nm signal was still sharpening at the upper Z limit. Two isolated patches passed the local checks, too few to form a supported surface." if not good.any() else "",
               "coverage":float(good.mean()),"fractionLabel":f"{good.sum():,} of {good.size:,} patches",
               "stageXY":xya.round(2).tolist(),"range":za[[0,-1]].round(2).tolist(),"count":int(good.sum()),
               "candidates":candidates,"coarseFraction":float(check.mean()),
               "p10p90":np.round(np.percentile(z[good],[10,90]),2).tolist() if good.any() else [],
               "rangeAccepted":np.round([z[good].min(),z[good].max()],2).tolist() if good.any() else []}
        fields.append(field)
        for y,x in np.ndindex(good.shape):
            rows.append((p+1,NAMES[p],x,y,round((x+.5)*px*size,2),round((y+.5)*px*size,2),
                         int(good[y,x]),float(za[ia[y,x]]),float(zb[ib[y,x]]),round(float(spatial[y,x]),3),
                         round(float(axial[y,x]),3),round(float(sita[y,x]),3),round(float(sitb[y,x]),3)))
    (WORK/"ink-surface-data.json").write_text(json.dumps({"dz":4,"fields":fields},allow_nan=False,separators=(",",":")),encoding="utf8")
    with (WORK/"ink-3d-patch-audit.csv").open("w",newline="",encoding="utf8") as s:
        wr=csv.writer(s);wr.writerow(["point","ink","column","row","field_x_um","field_y_um","retained","nsparc_peak_z_um","ax_peak_z_um","xy_texture_r","z_curve_r","nsparc_edge_fraction","ax_edge_fraction"]);wr.writerows(rows)

if __name__=="__main__":
    main()
