"""Assemble report-rendered raw fluorescence projections, with a fixed luminance palette."""
from pathlib import Path
import hashlib
import json
import numpy as np
from PIL import Image,ImageDraw,ImageFont

root=Path(__file__).resolve().parents[1]
qa=root/"work/raw-view-QA/animation"
inputs=sorted((qa/"frames").glob("frame-*.png"))
assert len(inputs)==40
fontdir=Path("C:/Windows/Fonts")
font=ImageFont.truetype(str(fontdir/"segoeui.ttf"),14)
title=ImageFont.truetype(str(fontdir/"segoeuib.ttf"),22)
small=ImageFont.truetype(str(fontdir/"segoeui.ttf"),13)
frames=[]
render=json.loads((qa/"render-details.json").read_text(encoding="utf8"))
w,h=render["width"],render["height"]
header,footer=64,32
palette=[col for val in range(256) for col in (val,val,val)]
energies=[]
for path in inputs:
    with Image.open(path) as im:
        vol=im.convert("L")
    assert vol.size==(w,h)
    a=np.asarray(vol)
    assert a.std()>2.0 and np.count_nonzero(a>96)>10
    energies.append(float(a.std()))
    canvas=Image.new("L",(w,h+header+footer),20)
    canvas.paste(vol,(0,header))
    pen=ImageDraw.Draw(canvas)
    pen.text((14,5),"Graffiti yellow",font=title,fill=247)
    pen.text((15,36),"Point 3   ·   488 nm NSPARC   ·   10×",font=font,fill=211)
    pen.text((15,header+h+5),"Raw fluorescence   ·   13 planes   ·   8× vertical scale",font=font,fill=223)
    pal=Image.frombytes("P",canvas.size,canvas.tobytes())
    pal.putpalette(palette)
    frames.append(pal)
dest=root/"outputs/Surface-series/Graffiti-yellow-488nm-rotation.gif"
frames[0].save(dest,save_all=True,append_images=frames[1:],duration=140,loop=0,optimize=False,disposal=1)
with Image.open(dest) as saved:
    assert saved.is_animated and saved.n_frames==40 and saved.info["loop"]==0 and saved.size==frames[0].size
    seen=set()
    for i in range(saved.n_frames):
        saved.seek(i)
        assert saved.info["duration"]==140
        decoded=saved.convert("L")
        assert decoded.tobytes()==frames[i].convert("L").tobytes()
        seen.add(hashlib.sha256(decoded.tobytes()).digest())
    assert len(seen)>=38
print(f"{dest.name}: {len(frames)} losslessly packaged frames, {w} × {h+header+footer}, 5.60 s, {dest.stat().st_size:,} bytes. Volume luminance SD {min(energies):.1f}…{max(energies):.1f}.")
