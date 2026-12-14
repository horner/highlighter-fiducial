"""Prepare the fixed-window, fixed-field 488 nm plane comparison."""
from pathlib import Path
from io import BytesIO
import base64
import gzip
import hashlib
import json
import csv
import cv2
import nd2
import numpy as np
from PIL import Image

here=Path(__file__).resolve().parent
work=here.parent
root=work.parent
source=work/"channel-volume"
meta=json.loads((source/"data.json").read_text(encoding="utf8"))
raw={}
zs={}
for key,s in meta["series"].items():
    c=s["channels"]["488"]
    b=gzip.decompress((source/c["file"]).read_bytes())
    assert hashlib.sha256(b).hexdigest()==c["rawSha256"]
    raw[key]=np.frombuffer(b,"<u2").reshape(13,512,512)
    zs[key]=s["zs"]

pilot=next((root/"outputs/Surface-series/Runs").glob("*185315*/*.nd2"))
with nd2.ND2File(pilot) as f:
    index=next(i for i,c in enumerate(f.metadata.channels) if c.channel.excitationLambdaNm==488 and "transmitDetector" not in c.microscope.modalityFlags)
    assert f.metadata.channels[index].microscope.objectiveMagnification==10
    records={r["Index"]:r for r in f.events() if "Index" in r}
    zplanes=[]
    for seq in range(len(f.loop_indices)):
        pos=f.frame_metadata(seq).channels[index].position.stagePositionUm
        record=records[seq]
        assert abs(record.get("X Coord [µm]",pos.x)-5468.9)<3 and abs(record.get("Y Coord [µm]",pos.y)-5014.4)<3
        zplanes.append((record.get("Z Coord [µm]",pos.z),f.read_frame(seq)[index].copy()))
    zplanes.sort(key=lambda item:item[0])
    zs["pilot"]=[round(float(z),2) for z,_ in zplanes]
    raw["pilot"]=np.stack([im for _,im in zplanes])
assert raw["pilot"].shape==(9,512,512) and 4356.8<zs["pilot"][0]<4357.2

template=(here/"explorer-template.html").read_text(encoding="utf8")
selectors={}
rows=[]
for key,stack in raw.items():
    detector="nsparc" if key=="pilot" else key
    win=meta["series"][detector]["channels"]["488"]["display"]
    sig=stack[:,128:384,208:304].mean((1,2))
    bg=stack[:,128:384,32:128].mean((1,2))
    net=sig-bg
    refpeak=int(np.argmax(net)) if key!="pilot" else None
    selectors[key]=dict(z=zs[key],ink=np.round(sig,5).tolist(),bg=np.round(bg,5).tolist(),
                        peak=refpeak,ref="nsparc" if key=="pilot" else key,
                        lo=win["black"],hi=win["white"],gamma=win["gamma"])
    for i in range(len(sig)):
        rows.append(dict(series=key,plane=i+1,z=zs[key][i],ink=float(sig[i]),bg=float(bg[i]),net=float(net[i]),
                    pct=None if refpeak is None else 100*net[i]/net[refpeak]))

for size in (256,224,192,160,128):
    for key,stack in raw.items():
        d=selectors[key]
        frames=[]
        for im in stack:
            avg=cv2.resize(im.astype(np.float32),(size,size),interpolation=cv2.INTER_AREA)
            v=np.rint(255*np.clip((avg-d["lo"])/(d["hi"]-d["lo"]),0,1)**(1/d["gamma"])).astype(np.uint8)
            out=BytesIO()
            Image.fromarray(v).save(out,format="PNG",optimize=True)
            assert np.array_equal(np.asarray(Image.open(BytesIO(out.getvalue()))),v)
            frames.append("data:image/png;base64,"+base64.b64encode(out.getvalue()).decode())
        d["imgs"]=frames
    data=json.dumps(selectors,separators=(",",":"))
    fragment=template.replace("@@DATA@@",data).replace("@@SIZE@@",str(size))
    if len(fragment.encode("utf8"))+fragment.count("\n") < 995000:break
assert "@@" not in fragment
dest=work/"graffiti-yellow-488-dropoff.html"
dest.write_text(fragment,encoding="utf8",newline="\n")
assert dest.stat().st_size<1_000_000
with (here/"explorer-native-values.csv").open("w",newline="",encoding="utf8") as ff:
    writer=csv.DictWriter(ff,fieldnames=rows[0])
    writer.writeheader();writer.writerows(rows)
print("XY",size,"file",dest.stat().st_size,"planes",len(rows))
