"""Check every embedded voxel in each Point 3 viewer against the native files."""
import base64
import gzip
import html
import json
import re
import sys
from pathlib import Path
from urllib.parse import unquote

import nd2
import numpy as np


def check(viewer):
    data = viewer.read_text(encoding="utf8")
    scripts = dict(re.findall(r'<script type="[^"]+" id="([^"]+)">([^<]*)</script>', data))
    meta = json.loads(scripts["data"])
    links = [viewer.parent / unquote(html.unescape(p)) for p in re.findall(r'<a href="([^"]+)"', data)]
    assert len(links) == 4 and all(p.is_file() for p in links)
    native = next(p for p in links if p.suffix == ".nd2")
    rows = meta["planes"]
    volume = np.frombuffer(gzip.decompress(base64.b64decode(scripts["volume-data"])), np.uint8).reshape(len(rows),256,256)
    with nd2.ND2File(native) as f:
        assert len(rows) == f.sizes["Z"]
        for i, r in enumerate(rows):
            actual = f.read_frame(r["frame"]).reshape(512,512)
            pixels = np.frombuffer(gzip.decompress(base64.b64decode(scripts["plane-" + str(i)])), "<u2").reshape(512,512)
            assert np.array_equal(actual, pixels)
            means = actual.reshape(256,2,256,2).mean((1,3))
            expected = np.rint(255 * np.clip((means-meta["black"])/(meta["white"]-meta["black"]),0,1)**(1/1.4))
            assert np.array_equal(expected, volume[i])
    return len(rows)


if __name__ == "__main__":
    found = sorted(Path(sys.argv[1]).glob("P3-488-Z*/extended-488-viewer.html"))
    assert len(found)==3
    print("Full native bit-for-bit checks, volume values and four source/navigation links per file:", [check(p) for p in found])
