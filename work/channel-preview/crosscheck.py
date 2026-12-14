"""Independent native ND2 extraction for testing preview provenance and delivery."""
from pathlib import Path
import gzip
from hashlib import sha256
import json
import nd2
import numpy as np

HERE=Path(__file__).resolve().parent
src=next((HERE.parents[1]/"outputs"/"Surface-series"/"Runs").glob("*191602*/*.nd2"))
out=HERE/"source"
out.mkdir(exist_ok=True)
with nd2.ND2File(src) as f:
    rows={r["Index"]:r for r in f.events() if "Index" in r}
    seqs=[i for i,ind in enumerate(f.loop_indices) if ind["P"]==2]
    assert all(f.frame_metadata(i).channels[0].position.name.strip().lower()=="grafitti yellow" for i in seqs)
    seqs.sort(key=lambda i:rows[i]["Z Coord [µm]"])
    zs=[round(rows[i]["Z Coord [µm]"],2) for i in seqs]
    channels={}
    frames=np.stack([f.read_frame(i) for i in seqs])
    for ci,ch in enumerate(f.metadata.channels):
        wave=round(ch.channel.excitationLambdaNm)
        v=frames[:,ci]
        assert v.shape==(13,512,512) and v.dtype==np.uint16
        raw=np.asarray(v,dtype="<u2",order="C").tobytes()
        digest=sha256(raw).hexdigest()
        p=f"nsparc-{wave}.bin.gz"
        (out/p).write_bytes(gzip.compress(raw,compresslevel=3,mtime=0))
        channels[str(wave)]={"file":p,"rawSha256":digest,"display":{"black":0,"white":max(64,int(round(np.percentile(v,99.5)))),"gamma":1.4}}
    fields={"zs":zs,"xyUm":f.voxel_size().x,"channels":channels}
    (out/"data.json").write_text(json.dumps({"series":{"nsparc":fields}},indent=2),encoding="utf8")
    print(src.name,fields["zs"][0],fields["zs"][-1],len(channels),"verified native channels")
