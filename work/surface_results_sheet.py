"""Create one physically scaled five-point results PNG for a matched objective."""
import argparse
import csv
from dataclasses import dataclass
from pathlib import Path

import cv2
import nd2
import numpy as np
from PIL import Image,ImageDraw,ImageFont


NAMES=["BIC green","BIC yellow","Graffiti yellow","Graffiti green","Sharpie green"]
INK="#162F37"; SUB="#475F64"; ACCENT="#12675B"
FONT=Path("C:/Windows/Fonts")


@dataclass
class Field:
    image:np.ndarray
    xy:np.ndarray
    matrix:np.ndarray
    mag:float
    nz:int
    recorded_z:tuple
    channel:str


def load(path,light,regions):
    fields={}
    with nd2.ND2File(path) as f:
        if f.sizes.get("T",1)!=1 or f.sizes.get("P",1)!=5:
            raise ValueError(f"Expected 5 positions, 1 timepoint: {path} {f.sizes}")
        if light and f.sizes.get("Z",1)!=1:
            raise ValueError(f"Supply one selected Fi3 plane per point: {f.sizes}")
        chan=0 if light else next(i for i,c in enumerate(f.metadata.channels)
                                   if abs((c.channel.excitationLambdaNm or 0)-488)<2 and "transmitDetector" not in c.microscope.modalityFlags)
        events={e["Index"]:e for e in f.events() if "Index" in e}
        for seq,idx in enumerate(f.loop_indices):
            ch=f.frame_metadata(seq).channels[chan]
            ev=events.get(seq,{})
            xy=np.array([ev.get("X Coord [µm]",ch.position.stagePositionUm.x),
                         ev.get("Y Coord [µm]",ch.position.stagePositionUm.y)])
            z=ev.get("Z Coord [µm]",ch.position.stagePositionUm.z)
            normalized=(ch.position.name or "").strip().lower().replace("grafitti","graffiti").replace("grafiti","graffiti")
            norm_names=[x.lower() for x in NAMES]
            if normalized in norm_names:
                p=norm_names.index(normalized)+1
            else:
                dist=np.linalg.norm(regions-xy,axis=1)
                p=int(np.argmin(dist))+1
                if dist[p-1]>650:
                    raise ValueError(f"Unrecognized name and coordinates in {path}: {ch.position}")
            vol=ch.volume
            if not all(vol.axesCalibrated[:2]) or vol.cameraTransformationMatrix is None:
                raise ValueError(f"No XY calibration for {path} P{p}")
            mat=np.diag([1.,-1.])@np.array(vol.cameraTransformationMatrix).reshape(2,2)@np.diag(vol.axesCalibration[:2])
            frame=f.read_frame(seq)
            if light:
                if frame.ndim==3 and frame.shape[-1]==3:
                    img=cv2.cvtColor(frame,cv2.COLOR_BGR2RGB)
                elif frame.ndim==2:
                    img=frame.copy()
                else:
                    raise ValueError(f"Unsupported camera frame shape {frame.shape}")
                if img.dtype!=np.uint8:
                    raise ValueError(f"Expected an 8-bit rendered camera image: {img.dtype}")
            else:
                img=frame if frame.ndim==2 else frame[chan]
            if p not in fields:
                fields[p]=Field(img.copy(),xy,mat,ch.microscope.objectiveMagnification,1,(z,),ch.channel.name)
            else:
                field=fields[p]
                if np.linalg.norm(xy-field.xy)>1:
                    raise ValueError(f"Point {p} drifted more than 1 µm in stage metadata during Z acquisition")
                np.maximum(field.image,img,out=field.image)
                field.nz+=1
                field.recorded_z=(*field.recorded_z,z)
    if set(fields)!=set(range(1,6)) or any(frame.nz!=f.sizes.get("Z",1) for frame in fields.values()):
        raise ValueError(f"Missing points/planes in {path}")
    return fields


def max_common_width(reference,fields,aspect):
    """Width of a same-centered crop inside all recorded fields, in reference orientation."""
    target=reference.matrix/np.linalg.norm(reference.matrix,axis=0)
    if not np.allclose(target.T@target,np.eye(2),atol=.01):
        raise ValueError("Expected orthogonal calibrated image axes")
    widths=[]
    for field in fields:
        height,width=field.image.shape[:2]
        midpoint=np.array([width/2,height/2])+np.linalg.solve(field.matrix,reference.xy-field.xy)
        bound=np.minimum(midpoint-2,[width-3,height-3]-midpoint)
        unit=np.linalg.solve(field.matrix,target)
        max_per_axis=.5*np.abs(unit[:,0])+(.5/aspect)*np.abs(unit[:,1])
        widths.append(np.min(bound/max_per_axis))
    final=min(widths)*.96
    if final<=0:
        raise ValueError("The documented fields have no common crop at the Fi3 stage position")
    return final


def render_crop(reference,field,um,w,h):
    target=reference.matrix/np.linalg.norm(reference.matrix,axis=0)
    step=um/w
    transform=np.linalg.solve(field.matrix,target)*step
    fheight,fwidth=field.image.shape[:2]
    midpoint=np.array([fwidth/2,fheight/2])+np.linalg.solve(field.matrix,reference.xy-field.xy)
    offset=midpoint-transform@np.array([(w-1)/2,(h-1)/2])
    return cv2.warpAffine(field.image,np.column_stack((transform,offset)),(w,h),
                          flags=cv2.WARP_INVERSE_MAP|cv2.INTER_LINEAR)


def font(px,bold=False):
    return ImageFont.truetype(str(FONT/("segoeuib.ttf" if bold else "segoeui.ttf")),px)


def nm_description(fields):
    field=fields[1]
    if field.nz==1:
        return f"{field.channel}  ·  one plane"
    d=np.hstack([np.abs(np.diff(f.recorded_z)) for f in fields.values()])
    if not np.all(np.isfinite(d)) or np.all(d==0):
        return f"{field.channel}  ·  {field.nz} Z planes"
    return f"{field.channel}  ·  {field.nz} planes  ·  ~{np.median(d):.2g} µm steps"


def build(light,ns,ax,out,focus_selection=None,channel_qc=None):
    sets=[light,ns,ax]
    mags={x.mag for s in sets for x in s.values()}
    if len(mags)!=1 or None in mags:
        raise ValueError(f"Mismatched objective magnifications: {mags}")
    mag=next(iter(mags))
    w,h=345,206
    um=min(max_common_width(light[p],[s[p] for s in sets],w/h) for p in range(1,6))
    crops={ (p,j):render_crop(light[p],s[p],um,w,h) for p in range(1,6) for j,s in enumerate(sets)}
    # Common linear contrast for the whole column. The pooled 99.5th percentile
    # avoids letting one isolated clipped pixel obscure the weaker fields.
    limits={}
    for j in (1,2):
        pool=np.concatenate([crops[p,j].ravel() for p in range(1,6)])
        lo,hi=np.percentile(pool,[1.,99.5])
        limits[j]=(int(np.floor(lo)),max(int(np.ceil(hi)),int(np.floor(lo))+1))
    canvas=Image.new("RGB",(1296,2006 if channel_qc else 1604),"white")
    d=ImageDraw.Draw(canvas)
    def label(x,y,s,px,col=INK,bold=False):
        d.text((x,y),s,font=font(px,bold),fill=col)
    label(39,22,f"{mag:g}×   |   Ink on hydroxyapatite",44,INK,True)
    label(41,89,"Five saved positions in visible light and 488 nm fluorescence",28,SUB)
    x0=181;step=361
    light_title="Fi3 color  ·  selected Z plane" if focus_selection else "Fi3 color camera  ·  one plane"
    for j,(title,subtitle) in enumerate([("Visible light",light_title),
                  ("NSPARC",nm_description(ns)),("AX",nm_description(ax))]):
        x=x0+j*step
        label(x,156,title,29,ACCENT,True)
        label(x,202,subtitle,18,SUB)
    scale=next((bar for bar in (1000,500,250,200,100,50,25,20,10,5) if bar<=um*.26),1)
    for p in range(1,6):
        y=249+(p-1)*233
        d.line((39,y-10,1253,y-10),fill="#DCE4E2",width=2)
        label(41,y+31,f"Point {p}",24,ACCENT,True)
        words=NAMES[p-1].split()
        label(41,y+80,words[0],27,INK,True)
        label(41,y+117,words[1],25,INK)
        if focus_selection:
            label(41,y+165,f"{light[p].recorded_z[0]:.1f} µm",19,SUB)
            evidence={1:"Broad peak",2:"Broad peak",3:"Interior peak",4:"Interior peak",5:"Peak at edge"}
            label(41,y+191,evidence[p],17,SUB)
        for j in range(3):
            a=crops[p,j]
            if j:
                lo,hi=limits[j]
                a=np.uint8(np.round(np.clip((a.astype(float)-lo)/(hi-lo),0,1)*255))
            tile=Image.fromarray(a).convert("RGB")
            tx=x0+j*step
            canvas.paste(tile,(tx,y))
            length=round(scale/um*w)
            bx=tx+16; by=y+h-14
            d.line((bx-1,by,bx+length+1,by),fill="black",width=8)
            d.line((bx,by,bx+length,by),fill="white",width=4)
    y=1424
    d.line((39,y-8,1253,y-8),fill="#D0DBD9",width=2)
    label(41,y+4,f"Scale bars  {scale:g} µm      •      Each crop  {um:.0f} × {um*h/w:.0f} µm",22,INK,True)
    label(41,y+47,f"Fluorescence shows the brightest 488 nm value through Z at each pixel. Linear limits in detector counts",19,SUB)
    label(41,y+78,f"are fixed across the five marks: NSPARC {limits[1][0]}–{limits[1][1]} and AX {limits[2][0]}–{limits[2][1]}. Brightness across detectors is uncalibrated.",19,SUB)
    if focus_selection:
        label(41,y+113,"At point 5, the brightfield texture was still sharpening at the upper Z limit. Its surface focus is unresolved.",18,SUB)
    else:
        label(41,y+113,"Views use the recorded stage positions and camera orientation. Local feature alignment can differ between modes.",18,SUB)
    if channel_qc:
        with channel_qc.open(encoding="utf-8-sig") as source:
            measure={(int(row["point"]),int(row["excitation_nm"])):row for row in csv.DictReader(source)}
        d.line((39,1593,1253,1593),fill="#BACCC7",width=2)
        label(41,1613,"Which channels match between NSPARC and AX?",31,INK,True)
        label(41,1669,"Ink",21,SUB,True)
        for j,nm in enumerate([405,488,561,640]):
            label(327+j*225,1669,f"{nm} nm",21,SUB,True)
        for p in range(1,6):
            ty=1710+(p-1)*39
            label(41,ty,f"{p}    {NAMES[p-1]}",21,INK)
            for j,nm in enumerate([405,488,561,640]):
                r=measure[p,nm]
                accepted=r["field_texture_interpretation"]=="repeatable local match"
                count=int(r["coherent_count"]);ncc=r["ncc_median"]
                tx=319+j*225
                if accepted:d.rectangle((tx,ty,tx+208,ty+33),fill="#DDEFE9")
                display=f"{count}/9   ·   {float(ncc):.2f}" if ncc else f"{count}/9"
                label(tx+8,ty+2,display,20,ACCENT if accepted else SUB,accepted)
        label(41,1918,"Each cell shows how many of nine separate patches agree on position, followed by their median correlation.",18,SUB)
        label(41,1949,"Green shading requires ≥5 matching patches, median correlation ≥0.55 and repeatability across adjacent Z planes.",18,SUB)
    canvas.save(out,dpi=(160,160))
    return um,limits


def selected_light(summary,broad,narrow,regions):
    with summary.open(encoding="utf-8-sig") as s:
        selected={int(r["point"]):r for r in csv.DictReader(s)}
    fields={}
    for scan,path in [("broad",broad),("narrow",narrow)]:
        with nd2.ND2File(path) as f:
            events={r["Index"]:r for r in f.events() if "Index" in r}
            for i in range(len(f.loop_indices)):
                ch=f.frame_metadata(i).channels[0]
                ev=events.get(i,{})
                xy=np.array([ev.get("X Coord [µm]",ch.position.stagePositionUm.x),ev.get("Y Coord [µm]",ch.position.stagePositionUm.y)])
                z=ev.get("Z Coord [µm]",ch.position.stagePositionUm.z)
                dist=np.linalg.norm(regions-xy,axis=1);p=int(np.argmin(dist))+1
                if dist[p-1]>12: raise ValueError(f"Unmatched P{p} XY on {path}")
                r=selected[p]
                if r["shown_scan"]!=scan or abs(z-float(r["shown_z_um"]))>.12: continue
                if p in fields: raise ValueError(f"Ambiguous choice of Fi3 plane for P{p}")
                vol=ch.volume
                if not all(vol.axesCalibrated[:2]): raise ValueError("Uncalibrated Fi3 plane")
                mat=np.diag([1.,-1.])@np.array(vol.cameraTransformationMatrix).reshape(2,2)@np.diag(vol.axesCalibration[:2])
                raw=f.read_frame(i)
                if raw.shape[-1]!=3 or raw.dtype!=np.uint8:raise ValueError("Expected native 8-bit Fi3 RGB")
                fields[p]=Field(cv2.cvtColor(raw,cv2.COLOR_BGR2RGB),xy,mat,ch.microscope.objectiveMagnification,1,(z,),ch.channel.name)
    if sorted(fields)!=[1,2,3,4,5]:raise ValueError(f"Missing Fi3 frames {sorted(fields)}")
    return fields,selected


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ["nsparc","ax","out"]:
        p.add_argument("--"+name,required=True,type=Path)
    for name in ["light","broad","narrow","selection"]:
        p.add_argument("--"+name,type=Path)
    p.add_argument("--channel-qc",type=Path)
    a=p.parse_args()
    with Path("outputs/Fi3-reference-regions.csv").open(encoding="utf-8-sig") as f:
        regions=sorted([r for r in csv.DictReader(f) if r["region"]=="visible ink"],key=lambda r:int(r["point"]))
    xy=np.array([[float(r["stage_x_mm"]),float(r["stage_y_mm"])] for r in regions])*1000
    if a.selection:
        light,selected=selected_light(a.selection,a.broad,a.narrow,xy)
    else:
        light=load(a.light,True,xy);selected=None
    width,limits=build(light,load(a.nsparc,False,xy),load(a.ax,False,xy),a.out,selected,a.channel_qc)
    print(a.out,"width_um",round(width,1),"display_limits",limits)


if __name__=="__main__":
    main()
