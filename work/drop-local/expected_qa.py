import nd2
import numpy as np
import json
from pathlib import Path

here=Path(__file__).resolve().parent
parent=here.parents[1]
data={}
for key,p,glo,ghi in [("nsparc","*191602*",0,912),("ax","*192213*",50,1825),("pilot","*185315*",0,912)]:
    src=next((parent/"outputs/Surface-series/Runs").glob(p+"/*.nd2"))
    with nd2.ND2File(src) as f:
        ci=next(i for i,c in enumerate(f.metadata.channels) if c.channel.excitationLambdaNm==488 and "transmitDetector" not in c.microscope.modalityFlags)
        records={r["Index"]:r for r in f.events() if "Index" in r}
        frames=[]
        for seq,ix in enumerate(f.loop_indices):
            if key!="pilot" and ix["P"]!=2:continue
            v=f.read_frame(seq)[ci];e=records[seq]
            x0,x1=108*512/192,109*512/192;y0,y1=97*512/192,98*512/192
            a=0
            for y in range(int(y0),int(np.ceil(y1))):
                for x in range(int(x0),int(np.ceil(x1))):
                    a+=float(v[y,x])*(min(x+1,x1)-max(x,x0))*(min(y+1,y1)-max(y,y0))
            disp=round(255*np.clip((a/((x1-x0)*(y1-y0))-glo)/(ghi-glo),0,1)**(1/1.4))
            si=float(v[128:384,208:304].mean())
            bg=float(v[128:384,32:128].mean())
            frames.append(dict(z=round(float(e["Z Coord [µm]"]),2),net=si-bg,ink=si,bg=bg,probe=disp))
        frames.sort(key=lambda d:d["z"])
        mx=max(f["net"] for f in frames)
        for i,x in enumerate(frames):
            x.update(plane=i+1,pct=x["net"]*100/mx if key!="pilot" else None)
        data[key]=frames
(here/"validation.json").write_text(json.dumps(data),encoding="utf8")
