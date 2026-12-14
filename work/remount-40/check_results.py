"""Check relative links, native values of all fluorescence planes and reference display image."""
import base64
import gzip
import io
import json
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote
import argparse
import nd2
import numpy as np
from PIL import Image

class Parse(HTMLParser):
    def __init__(self):
        super().__init__()
        self.links=[]
        self.vol=False
        self.volumes=[]
    def handle_starttag(self,t,a):
        attrs=dict(a)
        if t=="a":self.links.append(attrs["href"])
        if t=="script" and attrs.get("id")=="volumes":self.vol=True
    def handle_data(self,d):
        if self.vol:self.volumes=json.loads(d)
    def handle_endtag(self,t):
        if t=="script":self.vol=False

def audit(p,base):
    parser=Parse()
    parser.feed(p.read_text(encoding="utf8"))
    bad=[url for url in parser.links if not (base/unquote(url)).is_file()]
    assert not bad,bad
    for s in parser.volumes:
        frames=np.frombuffer(gzip.decompress(base64.b64decode(s["gz"])),dtype="<u2").reshape((s["n"],s["h"],s["w"]))
        with nd2.ND2File(base/s["source"]) as f:
            c,=[i for i,ch in enumerate(f.metadata.channels) if ch.channel.name==s["channel"] and ch.channel.excitationLambdaNm==488]
            e={ev["Index"]:ev for ev in f.events() if "Index" in ev}
            order=sorted(e,key=lambda j:e[j]["Z Coord [µm]"])
            assert len(order)==s["n"]
            for k,j in enumerate(order):
                frame=f.read_frame(j);native=frame[c] if frame.ndim==3 else frame
                assert np.array_equal(frames[k],native)
                assert abs(e[j]["Z Coord [µm]"]-s["z"][k])<0.006
            with Image.open(io.BytesIO(base64.b64decode(s["fallback"].split(",")[1]))) as png:
                expected=np.rint(255*np.clip((frames[s["initial"]].astype(float)-s["low"])/(s["high"]-s["low"]),0,1)).astype("uint8")
                assert np.array_equal(expected,np.asarray(png))
        print(s["label"],s["n"],"native planes matched")
    print("Links verified",len(parser.links))

if __name__=="__main__":
    ap=argparse.ArgumentParser()
    root=Path((Path(__file__).resolve().parent/"current.txt").read_text(encoding="utf-8-sig").strip())
    ap.add_argument("--report",type=Path,default=root/"40x-results.html")
    audit(ap.parse_args().report,root)
