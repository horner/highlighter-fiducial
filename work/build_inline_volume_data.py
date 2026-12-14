"""Package a compact instance of the verified native fluorescence volumes for in-chat use."""
import base64
import gzip
import hashlib
import io
import json
from pathlib import Path

import cv2
import numpy as np
from PIL import Image
from scipy.sparse import csr_matrix

WORK = Path(__file__).resolve().parent
SOURCE = WORK / "channel-volume"
SIDE = 96


def area_weights(n):
    # Integer grid edges give the exact overlap lengths, including at corners.
    out_min = np.arange(SIDE)[:, None] * n
    in_min = np.arange(n)[None, :] * SIDE
    overlap = np.clip(np.minimum(out_min+n, in_min+SIDE) - np.maximum(out_min, in_min), 0, n)
    assert np.all(overlap.sum(1) == n)
    return csr_matrix(overlap / n)


def display(values, settings):
    b, w, g = (settings[k] for k in ["black", "white", "gamma"])
    levels = np.power(np.clip((values-b)/(w-b), 0, 1), 1/g)
    return np.rint(255*levels).astype("uint8")


def main():
    metadata = json.loads((SOURCE/"data.json").read_text(encoding="utf8"))
    result = {"width":SIDE,"height":SIDE,"depth":13,"order":metadata["order"],"series":{}}
    weights = area_weights(512)
    for detector,s in metadata["series"].items():
        assert (s["width"],s["height"],s["depth"]) == (512,512,13)
        record = {
            "xyUm":s["xyUm"]*512/SIDE,"zs":s["zs"],"focusIndex":s["focusIndex"],"channels":{}
        }
        for band in result["order"]:
            c = s["channels"][str(band)]
            raw = gzip.decompress((SOURCE/c["file"]).read_bytes())
            assert hashlib.sha256(raw).hexdigest() == c["rawSha256"]
            volume = np.frombuffer(raw,dtype="<u2").reshape(13,512,512)
            means = np.array([(weights @ (weights @ p).T).T for p in volume])
            check = np.array([cv2.resize(p.astype("float64"),(SIDE,SIDE),
                                interpolation=cv2.INTER_AREA) for p in volume])
            assert np.max(np.abs(means - check)) < 0.001
            assert np.allclose(means.mean(axis=(1,2)), volume.mean(axis=(1,2)))
            data = display(means,c["display"])
            atlas = data.reshape(13*SIDE,SIDE)
            stream = io.BytesIO()
            Image.fromarray(atlas).save(stream,format="PNG",compress_level=9)
            png = stream.getvalue()
            assert np.array_equal(np.asarray(Image.open(io.BytesIO(png))),atlas)
            record["channels"][str(band)] = {"color":c["color"],"png":
                "data:image/png;base64,"+base64.b64encode(png).decode("ascii")}
        result["series"][detector] = record
    dest = WORK/"inline-volume-data.json"
    packed = json.dumps(result,separators=(",",":"))
    assert len(packed)<760_000, len(packed)
    dest.write_text(packed,encoding="ascii")
    print(f"{len(packed):,} JSON bytes · {SIDE} square · 104 planes · area means, PNG round-trip and native checksums verified")


if __name__ == "__main__":
    main()
