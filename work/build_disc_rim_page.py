"""Build the offline rim comparison from the original 4× AX stack and registered figures."""
import base64
from io import BytesIO
from pathlib import Path
import json

import nd2
import numpy as np
from PIL import Image

WORK = Path(__file__).resolve().parent
OUT = WORK.parent / "outputs"
REPORT = OUT / "Surface-series"


def data_uri(png):
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


with nd2.ND2File(OUT / "AX_surface_stack.nd2") as f:
    channels = [c.channel.name for c in f.metadata.channels]
    assert f.sizes["X"] == f.sizes["Y"] == 512 and f.sizes["Z"] == 3
    assert f.metadata.channels[0].microscope.objectiveMagnification == 4
    records = {ev["Index"]: ev for ev in f.events() if "Index" in ev}
    stage_z = []
    planes = []
    for k, idx in enumerate(f.loop_indices):
        if idx["P"] == 3:
            ev = records[k]
            assert ev["Position Name"] == "grafitti green"
            z = float(ev["Z Coord [µm]"])
            stage_z.append(z)
            planes.append(f.read_frame(k)[[channels.index("TD"), channels.index("GFP")]])
    assert np.allclose(stage_z, [4357.16, 4365.12, 4373.20], atol=0.01, rtol=0)
    assert abs(f.voxel_size().x - 8.676439) < 0.00001

data = np.stack(planes)
images = {}
for ci, key in enumerate(("td", "gfp")):
    stack = data[:, ci].astype(float)
    low, high = np.percentile(stack, [0.2, 99.8])
    # One monotone display transform per channel, held fixed across acquired planes.
    display = np.arcsinh(12 * np.clip((stack-low) / (high-low), 0, 1)) / np.arcsinh(12)
    images[key] = []
    for frame in np.rint(display * 255).astype(np.uint8):
        buf = BytesIO()
        Image.fromarray(frame).save(buf, format="PNG")
        images[key].append(data_uri(buf.getvalue()))

template = (WORK / "disc_rim_page.html").read_text(encoding="utf8")
items = {
    "RIM_FIGURE": data_uri((REPORT / "Disc-rim-4x.png").read_bytes()),
    "SECTION_FIGURE": data_uri((REPORT / "Disc-boundary-evidence.png").read_bytes()),
    "TD_MIDDLE": images["td"][1],
    "GFP_MIDDLE": images["gfp"][1],
    "PLANES": json.dumps({"images": images, "z": stage_z}, separators=(",", ":"))
}
for key, value in items.items():
    assert "@@" + key + "@@" in template
    template = template.replace("@@" + key + "@@", value)
assert "@@" not in template
(REPORT / "Disc-rim-and-thickness.html").write_text(template, encoding="utf8")
