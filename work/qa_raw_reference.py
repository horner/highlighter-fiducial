"""Generate truth checks directly from native frames of the 10x P3 field."""
from pathlib import Path
import hashlib
import json

import numpy as np
import nd2

root=Path(__file__).resolve().parents[1]
runs=root/"outputs/Surface-series/Runs"
series={
    "nsparc":runs/"20261212_191602_762289_10x_nsparc/10x_nsparc.nd2",
    "ax":runs/"20261212_192213_249714_10x_ax/10x_ax.nd2",
}
expected={}
for name,path in series.items():
    with nd2.ND2File(path) as f:
        ch,=[i for i,c in enumerate(f.metadata.channels) if c.channel.excitationLambdaNm==488 and
             "transmitDetector" not in c.microscope.modalityFlags]
        events={e["Index"]:e for e in f.events() if "Index" in e}
        planes=[]
        for seq,ix in enumerate(f.loop_indices):
            if ix["P"]==2:
                z=events[seq]["Z Coord [µm]"]
                planes.append((float(z),f.read_frame(seq)[ch].astype("<u2",copy=True)))
    planes.sort(key=lambda pair:pair[0])
    zvals,frames=zip(*planes)
    raw=np.stack(frames)
    assert raw.shape==(13,512,512) and np.all(np.diff(zvals)>0)
    samples=[[int(x) for x in raw[:,y,x].tolist()] for y,x in [(256,256),(255,255),(0,0),(160,350)]]
    expected[name]={"sha256":hashlib.sha256(raw.tobytes()).hexdigest(),"stageZ":zvals,
                    "planeSha256":[hashlib.sha256(frame.tobytes()).hexdigest() for frame in frames],
                    "center256":samples[0],"center255":samples[1],"origin":samples[2],"point350x160":samples[3]}
path=root/"work/raw-view-QA/reference.json"
path.parent.mkdir(exist_ok=True)
path.write_text(json.dumps(expected,indent=2),encoding="utf-8")
print({k:(r["sha256"][:16],r["stageZ"][0],r["stageZ"][-1],r["center256"][6]) for k,r in expected.items()})
