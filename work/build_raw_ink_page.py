"""Package the eight verified native fluorescence stacks into an offline HTML viewer."""
import base64
import hashlib
import json
from pathlib import Path
from dropoff_report import section as dropoff_section

WORK = Path(__file__).resolve().parent
OUT = WORK.parent / "outputs" / "Surface-series"
DATA = WORK / "channel-volume"
COLORS = {405:"#6094ff", 488:"#53ef81", 561:"#ffab50", 640:"#eb65de"}
meta = json.loads((DATA / "data.json").read_text(encoding="utf8"))
assert meta["order"] == list(COLORS)
meta["colors"] = {b:list(bytes.fromhex(hex_color[1:])) for b,hex_color in COLORS.items()}
blocks = []
for key, s in meta["series"].items():
    assert (s["width"],s["height"],s["depth"]) == (512,512,13)
    assert len(s["zs"]) == 13 and (OUT / s["source"]).is_file()
    assert (OUT / f"Graffiti-yellow-4ch-{key.upper()}.ome.tif").is_file()
    for band in meta["order"]:
        c = s["channels"][str(band)]
        payload = (DATA / c["file"]).read_bytes()
        assert hashlib.sha256(payload).hexdigest() == c["gzipSha256"]
        encoded = base64.b64encode(payload).decode("ascii")
        blocks.append(f'<script type="application/octet-stream" id="data-{key}-{band}">{encoded}</script>')
controls = []
for band, color in COLORS.items():
    controls.append(f'<span class="channel" style="--swatch:{color}">'
                    f'<label><input type="checkbox" id="band-{band}" value="{band}" checked>'
                    f'<span class="swatch" aria-hidden="true"></span>{band} nm</label>'
                    f'<button type="button" data-solo="{band}" aria-label="Show only {band} nm">Solo</button></span>')
preview = base64.b64encode((OUT / "Graffiti-yellow-four-channel-volume.png").read_bytes()).decode("ascii")
content = {
    "DROPOFF":dropoff_section(),
    "PREVIEW":"data:image/png;base64," + preview,
    "METADATA":json.dumps(meta,separators=(",",":")).replace("<","\\u003c"),
    "NSND2":meta["series"]["nsparc"]["source"], "AXND2":meta["series"]["ax"]["source"],
    "CHANNEL_CONTROLS":"\n".join(controls), "PAYLOADS":"\n".join(blocks),
    "ENGINE":(WORK / "multi_volume_engine.js").read_text(encoding="utf8"),
    "CONTROL":(WORK / "multi_view_controls.js").read_text(encoding="utf8")
}
page = (WORK / "raw_ink_page.html").read_text(encoding="utf8")
for key, value in content.items():
    assert f"@@{key}@@" in page
    page = page.replace(f"@@{key}@@", value)
assert "@@" not in page
destination = OUT / "Raw-fluorescence.html"
temp = WORK / "raw-fluorescence-ready.html"
temp.write_text(page, encoding="utf8")
temp.replace(destination)
