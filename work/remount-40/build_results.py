"""Generate the offline remounted-disc results report from selected native 40× acquisitions."""
import argparse
import base64
import gzip
import html
import io
import json
import re
from pathlib import Path
from urllib.parse import quote

import cv2
import nd2
import numpy as np
from PIL import Image

HERE=Path(__file__).resolve().parent


def link(root,path,label=None):
    rel=path.relative_to(root).as_posix()
    return f'<a href="{quote(rel)}">{html.escape(label or rel)}</a>'


def image_uri(image):
    output=io.BytesIO()
    Image.fromarray(np.ascontiguousarray(image)).save(output,format="PNG")
    return "data:image/png;base64,"+base64.b64encode(output.getvalue()).decode("ascii")


def meta(f):
    channels=f.metadata.channels
    if any(c.microscope.objectiveMagnification!=40 for c in channels):
        raise ValueError("Run report requires a native 40× acquisition")
    if f.sizes.get("P",1)!=1 or f.sizes.get("T",1)!=1:
        raise ValueError("Only fixed-field, single-timepoint files are supported")
    events={int(ev["Index"]):ev for ev in f.events() if isinstance(ev.get("Index"),(int,np.integer))}
    rows=[]
    for i in range(len(f.loop_indices)):
        ev=events[i]
        rows.append((float(ev["Z Coord [µm]"]),i,float(ev["X Coord [µm]"]),float(ev["Y Coord [µm]"])))
    rows.sort()
    xyz=np.array(rows)
    if not np.all(np.isfinite(xyz)) or np.max(abs(xyz[:,2:]-np.array([6137.8,4845.])))>1:
        raise ValueError("This stack is outside the remounted-disc field")
    if len(rows)>1 and min(np.diff(xyz[:,0]))<=0:
        raise ValueError("Stage Z repeats in native file")
    return rows


def analyze_fluor(path,qc,expected):
    with nd2.ND2File(path) as f:
        rows=meta(f)
        ci,=[i for i,c in enumerate(f.metadata.channels) if c.channel.excitationLambdaNm==488 and
             "transmitDetector" not in c.microscope.modalityFlags and "brightfield" not in c.microscope.modalityFlags]
        modes={mode.strip() for mode in re.findall(r"Detector mode:\s*([^\r\n]+)",f.text_info.get("capturing",""),re.I)}
        if modes=={"NSPARC"}:detector="NSPARC"
        elif modes=={"Multi-Channel"}:detector="AX"
        else:raise ValueError(f"Unrecognized detector metadata in {path.name}: {modes}")
        if expected and expected!=detector:
            raise ValueError(f"Native mode {detector} differs from requested label {expected}")
        dims=(f.sizes["Y"],f.sizes["X"])
        vox=np.empty((len(rows),*dims),dtype="<u2")
        for k,(_,seq,*_) in enumerate(rows):
            raw=f.read_frame(seq)
            plane=raw[ci] if raw.ndim==3 else raw
            assert plane.shape==dims and plane.dtype==np.uint16
            vox[k]=plane
        pixel=f.voxel_size().x
        assert abs(f.voxel_size().y-pixel)<1e-6
        name=f.metadata.channels[ci].channel.name
        wavelengths=sorted({round(ch.channel.excitationLambdaNm) for ch in f.metadata.channels
                            if ch.channel.excitationLambdaNm and "fluorescence" in ch.microscope.modalityFlags and
                            "transmitDetector" not in ch.microscope.modalityFlags})
        bits=int(f.attributes.bitsPerComponentSignificant)
    zs=np.array([r[0] for r in rows])
    if qc and qc.get("bracketed_peak_distribution_um"):
        start=int(np.argmin(abs(zs-qc["bracketed_peak_distribution_um"]["median"])))
    else:start=len(zs)//2
    hr=np.bincount(vox.reshape(-1),minlength=1<<bits)
    cum=hr.cumsum()
    low=int(np.searchsorted(cum,.01*cum[-1]))
    high=min(2**bits-1,max(low+max(1,(2**bits)//64),int(np.searchsorted(cum,.998*cum[-1]))))
    if high<=low:low=max(0,high-1)
    thumbnail=np.rint(np.clip((vox[start].astype(float)-low)/(high-low),0,1)*255).astype(np.uint8)
    native=vox.tobytes()
    blob=gzip.compress(native,compresslevel=5,mtime=0)
    assert gzip.decompress(blob)==native
    return dict(label=detector,source=path.name,channel=name,nativeBands=wavelengths,w=dims[1],h=dims[0],pixel=pixel,initial=start,n=len(zs),
                z=zs.round(2).tolist(),bits=bits,low=low,high=high,fallback=image_uri(thumbnail),
                gz=base64.b64encode(blob).decode("ascii"))


def brightfield(path,qc,texture_focus=None):
    with nd2.ND2File(path) as f:
        assert "Fi3" in f.text_info.get("capturing","Fi3") and f.metadata.channels[0].channel.name=="Brightfield"
        rows=meta(f);z=np.array([r[0] for r in rows])
        best=qc.get("bracketed_peak_distribution_um") if qc else None
        target=texture_focus if texture_focus is not None else best["median"] if best else None
        index=int(np.argmin(abs(z-target))) if target is not None else len(rows)//2
        frame=f.read_frame(rows[index][1])
        img=frame[...,1] if frame.ndim==3 else frame
        ny,nx=img.shape
        low,high=np.percentile(img,[.7,99.7])
        out=np.rint(255*np.clip((img.astype(float)-low)/max(high-low,1),0,1)).astype("uint8")
        out=cv2.resize(out,(720,round(ny*720/nx)),interpolation=cv2.INTER_AREA)
        intrinsic=(f.voxel_size().x*nx,f.voxel_size().y*ny)
    selection="Nearest acquired plane to the median bracketed texture peak." if target is not None else (
        "Middle acquired plane, shown as a field reference." if len(rows)>1 else "Single acquired reference frame.")
    return (f'<figure class="single"><div class="frame"><img src="{image_uri(out)}" alt="Brightfield image in the remounted 40× field">'
            f'<span class="scale" style="width:{25/intrinsic[0]*100:.3f}%">25 µm</span></div>'
            f'<figcaption>Fi3 green camera component at stage Z {z[index]:,.2f} µm. The native field spans '
            f'{intrinsic[0]:.1f} × {intrinsic[1]:.1f} µm. {selection}</figcaption></figure>')


def summarize(label,qc,path,root):
    if qc is None:
        return (f'<tr><th scope="row">{html.escape(label)}</th><td colspan="3">See the native acquisition '
                f'for recorded data.</td><td>{link(root,path,"ND2")}</td></tr>')
    lo,hi=qc["z_range_um"]
    num=sum(qc["status_counts"].values())
    good=qc["status_counts"].get("bracketed",0)
    d=qc["bracketed_peak_distribution_um"]
    measurement=(f'Median {d["median"]:,.1f} µm<br>Range {d["min"]:,.1f}–{d["max"]:,.1f} µm' if d
                 else 'No bracketed tiles')
    return (f'<tr><th scope="row">{html.escape(label)}</th><td>{qc["plane_count"]} planes<br>{lo:,.1f}–{hi:,.1f} µm</td>'
            f'<td>{good} / {num}</td><td>{measurement}</td><td>{link(root,path,"ND2")}</td></tr>')


def file_section(root,heading,files):
    if not files:return ""
    return (f'<details><summary>{heading}</summary><ul class="sources">'+
            "".join(f"<li>{link(root,p)}</li>" for p in files)+"</ul></details>")


def generate(args):
    root=Path((HERE/"current.txt").read_text(encoding="utf-8-sig").strip()).resolve()
    qcs={}
    for p in root.rglob("summary.json"):
        q=json.loads(p.read_text(encoding="utf-8-sig"))
        if "source" in q and "bracketed_peak_distribution_um" in q:
            qcs[Path(q["source"]).resolve()]=(q,p.parent)
    def choose(rel):
        p=(root/rel).resolve();p.relative_to(root)
        return p,qcs.get(p,(None,None))[0]
    stacks=[];metrics=[]
    chosen=[]
    for mode,paths in (("AX",args.ax),("NSPARC",args.nsparc)):
        for fn in paths:
            p,q=choose(fn)
            item=analyze_fluor(p,q,mode);stacks.append(item)
            chosen.append(p)
            metrics.append(summarize(mode+" · 488 nm",q,p,root))
    bright=""
    if args.brightfield:
        bp,bq=choose(args.brightfield)
        chosen.append(bp)
        bdir=qcs[bp][1] if bp in qcs else None
        band_path=bdir/"texture-summary.json" if bdir else None
        local_focus=None
        scale_figure=""
        if band_path and band_path.exists():
            bands=json.loads(band_path.read_text(encoding="utf8"))
            mid=next(b for b in bands if .86<b["inner_sigma_um"]<.89)
            useful=[b for b in bands if b["bracketed_tiles"]>=10]
            local_focus=mid["median_bracketed_z_um"]
            lo,hi=bq["z_range_um"]
            metrics.insert(0,(f'<tr><th scope="row">Fi3 brightfield texture</th><td>{bq["plane_count"]} planes<br>{lo:,.1f}–{hi:,.1f} µm</td>'
                f'<td>{mid["bracketed_tiles"]} / {sum(bq["status_counts"].values())}</td><td>Median {local_focus:,.1f} µm<br>'
                f'Range {mid["min_bracketed_z_um"]:,.1f}–{mid["max_bracketed_z_um"]:,.1f} µm</td><td>{link(root,bp,"ND2")}</td></tr>'))
            centers=[b["median_bracketed_z_um"] for b in useful]
            scale_figure=(f'<p class="help">The 0.87–2.62 µm spatial filter gave the tabled brightfield height. Across three scales with ≥10 bracketed tiles, '
                          f'median texture focus varied from {min(centers):,.1f} to {max(centers):,.1f} µm. '
                          f'The fine native-gradient measure had {bq["status_counts"].get("bracketed",0)} bracketed tiles.</p>')
            figpath=bdir/"texture-scale.png"
            if figpath.is_file():
                img="data:image/png;base64,"+base64.b64encode(figpath.read_bytes()).decode("ascii")
                scale_figure+=(f'<figure><a href="{quote(figpath.relative_to(root).as_posix())}"><img src="{img}" alt="Brightfield texture focus curves at five filter scales and stage Z of bracketed regions"></a>'
                               '<figcaption>Gray squares lack a bracketed peak at the middle filter scale.</figcaption></figure>')
        else:metrics.insert(0,summarize("Fi3 brightfield",bq,bp,root))
        bright="<h2>Brightfield texture through focus</h2>"+brightfield(bp,bq,local_focus)+scale_figure
    result=""
    if metrics:
        result=('<h2>Optical height measurements</h2><div class="scroll"><table><thead><tr><th>Acquisition</th>'
                '<th>Stage Z sampled</th><th>Bracketed tiles</th><th>Tile peak Z</th><th>Source</th></tr></thead>'
                f'<tbody>{"".join(metrics)}</tbody></table></div><p class="help">Each analysis uses fixed image tiles. '
                'Fi3 peaks track brightfield sharpness; fluorescence peaks track intensity above a local reference. '
                '“Bracketed” means the tile had one prominent peak inside its sampled Z interval with lower signals at both ends. '
                'These are optical focus or fluorescence coordinates of the measured features.</p>')
    view=""
    if stacks:
        for i,s in enumerate(stacks):
            if sum(x["label"]==s["label"] for x in stacks)>1:
                s["choice"]=s["label"]+" · "+chosen[i].stem
            else:s["choice"]=s["label"]+" · 488 nm"
        opts="".join(f'<option value="{i}">{html.escape(s["choice"])}</option>' for i,s in enumerate(stacks))
        view=(f'<h2>488 nm fluorescence through Z</h2><div class="frames"><div class="frame"><canvas id="plane-image" '
              f'aria-label="Native fluorescence plane; click to read a detector count" hidden></canvas>'
              f'<img id="snapshot" src="{stacks[0]["fallback"]}" alt="Recorded 488 nm plane"><span class="scale" hidden id="bar"></span></div>'
              f'<div class="controls"><label for="stack">Acquisition</label><select id="stack">{opts}</select>'
              '<div class="zcontrol"><label for="plane">Recorded Z plane</label><output id="stage" class="numbers" aria-live="polite"></output>'
              '<input type="range" id="plane" min="0" max="0" value="0" disabled><button id="before" disabled>Previous</button> '
              '<button id="after" disabled>Next</button></div><p id="contrast" class="help"></p>'
              '<p class="help">Select a pixel to read the native detector count.</p><output id="pixel" class="numbers"></output>'
              '<p id="loading" role="status"></p></div></div>'
              f'<script type="application/json" id="volumes">{json.dumps(stacks,ensure_ascii=True,separators=(",",":"))}</script>')
    files="<h2>Acquisition files and settings</h2>"
    if args.park:
        files+=f'<p>{html.escape(args.park)}</p>'
    def listing(paths):return sorted(paths,key=lambda p:p.relative_to(root).as_posix().casefold())
    nd=list(root.glob("*.nd2"));mac=list(root.glob("*.mac"));scr=list(root.glob("*.png"))+list(root.glob("*.jpg"))
    raw_notes=list(root.glob("*.txt"))
    launchers=list(root.glob("*.py"))+list(root.glob("*.cmd"))+list(root.glob("*.ps1"))
    checks=[]
    for _,dir_ in qcs.values():
        checks.extend(p for p in dir_.iterdir() if p.is_file() and p.suffix.lower() in (".png",".csv",".json",".html"))
    files+=file_section(root,"Original ND2 acquisitions",listing(nd))+file_section(root,"Configuration screenshots",listing(scr))
    if launchers:
        files+='<p class="filelist">'+''.join(link(root,p,p.name) for p in listing(launchers))+'</p>'
        if any(p.name=="Repeat-40x.py" for p in launchers):
            files+='<p class="help">Repeat-40x.py accepts Fi3, NSPARC or AX as its mode and defaults to a preview.</p>'
    files+=file_section(root,"NIS macros and settings",listing(mac+raw_notes))+file_section(root,"Focus analysis and measurements",listing(set(checks)))
    template=(HERE/"results_view.html").read_text(encoding="utf8")
    section=""
    if args.profile:
        fig,_=choose(args.profile)
        src="data:image/png;base64,"+base64.b64encode(fig.read_bytes()).decode("ascii")
        section='<h2>Fluorescence along Z</h2>'
        raw_profiles=[]
        for summary_file in sorted(fig.parent.glob("*-488-summary.json")):
            profile=json.loads(summary_file.read_text(encoding="utf8"))
            raw_profiles.append(f'{html.escape(profile["label"])} {profile["fieldMean"]["peakZ"]:,.2f} µm')
        if raw_profiles:
            section+='<p>Peak of the whole-field mean at 488 nm: '+', '.join(raw_profiles)+'.</p>'
        matched=root/"AX-QC"/"matched-488-profiles.json"
        if matched.is_file():
            comparison=json.loads(matched.read_text(encoding="utf8"))["profiles"]
            ns,ax=comparison["NSPARC"],comparison["AX"]
            section+=(f'<p>At the same bright patches, subtracting the same dim reference regions gave a peak at '
                      f'{ns["peak_z_um"]:,.2f} µm on NSPARC and {ax["peak_z_um"]:,.2f} µm on AX. '
                      f'The apparent axial widths at half maximum were {ns["apparent_full_width_half_maximum_um"]:.1f} and '
                      f'{ax["apparent_full_width_half_maximum_um"]:.1f} µm, respectively. These widths describe the fluorescence profiles.</p>')
        section+=(f'<figure><a href="{quote(fig.relative_to(root).as_posix())}">'
                  f'<img src="{src}" alt="488 nm XZ sections and raw fluorescence profiles through the remounted field"></a></figure>')
        if args.profile_csv:
            resources=[]
            for rel in args.profile_csv:
                data,_=choose(rel)
                resources.append(link(root,data,data.name))
            section+='<p class="filelist">Per-plane measurements '+''.join(resources)+'</p>'
        local_map=fig.parent/"488-tile-peak-heights.png"
        if local_map.is_file():
            tiles=sorted(fig.parent.glob("*-488-tiles.csv"))
            section+=('<p class="filelist">'+link(root,local_map,"See the local peak-Z maps")+
                      ''.join(link(root,p,p.stem.upper().split("-")[0]+" tile measurements") for p in tiles)+'</p>')
    for key,value in {"CONCLUSION":html.escape(args.conclusion),"RESULTS":result,"VIEWER":view,"SECTION":section,"BRIGHTFIELD":bright,"SOURCES":files}.items():
        template=template.replace("@@"+key+"@@",value)
    assert "@@" not in template
    out=Path(args.output).resolve() if args.output else root/"40x-results.html"
    out.write_text(template,encoding="utf8")
    print(out,"bytes",out.stat().st_size)


if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--ax",action="append",default=[])
    ap.add_argument("--nsparc",action="append",default=[])
    ap.add_argument("--brightfield")
    ap.add_argument("--profile")
    ap.add_argument("--profile-csv",action="append",default=[])
    ap.add_argument("--conclusion",required=True)
    ap.add_argument("--park")
    ap.add_argument("--output")
    generate(ap.parse_args())
