"""Bundle the calibrated, reduced XY preview for the in-conversation visual."""
from pathlib import Path
from io import BytesIO
import base64
import json
from PIL import Image

work = Path(__file__).resolve().parent
engine = (work / "multi_volume_engine.js").read_text(encoding="utf8")
assert engine.count("window.MultiInkVolume={create,makeLut};") == 1
engine = engine[engine.index("(() => {"):].replace("window.MultiInkVolume={create,makeLut};", "return {create,makeLut};")
engine = engine.rstrip().removesuffix(";")
source = json.loads((work / "inline-volume-data.json").read_text(encoding="utf8"))
assert len(source["series"]) == 2 and source["depth"] == 13
preview = Image.open(work / "channel-preview" / "full-merged.ppm")
preview.thumbnail((560,410))
static = BytesIO()
preview.save(static,format="JPEG",quality=79,optimize=True)
data = {
    "STATIC":"data:image/jpeg;base64," + base64.b64encode(static.getvalue()).decode("ascii"),
    "DATA":json.dumps(source,separators=(",",":")),
    "ENGINE":engine,
}
fragment = (work / "inline-fluorescence-template.html").read_text(encoding="utf8")
for key, replacement in data.items():
    assert fragment.count("@@" + key + "@@") == 1
    fragment = fragment.replace("@@" + key + "@@",replacement)
path = work / "graffiti-yellow-fluorescence.html"
path.write_text(fragment, encoding="utf8")
assert path.stat().st_size < 1_000_000
print("Inline fragment", path.stat().st_size, "bytes")
