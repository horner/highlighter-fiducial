"""Pack the native four-band render into a short, globally quantized, captioned loop."""
from pathlib import Path
import hashlib, json, math
import numpy as np
from PIL import Image, ImageDraw, ImageFont

work=Path(__file__).resolve().parent
raw=work/"multichannel-animation"
meta=json.loads((raw/"frames.json").read_text(encoding="utf8"))
w,h=meta["width"],meta["height"]
head,foot=58,42
fonts=Path("C:/Windows/Fonts")
font=ImageFont.truetype(str(fonts/"segoeui.ttf"),15)
small=ImageFont.truetype(str(fonts/"segoeui.ttf"),14)
title=ImageFont.truetype(str(fonts/"segoeuib.ttf"),22)
colors={405:"#6094ff",488:"#53ef81",561:"#ffab50",640:"#eb65de"}
frames=[]
for i,m in enumerate(meta["frames"]):
    vol=Image.frombytes("RGB",(w,h),(raw/f"frame-{i:02d}.rgb").read_bytes())
    canvas=Image.new("RGB",(w,h+head+foot),"#101b22")
    canvas.paste(vol,(0,head))
    pen=ImageDraw.Draw(canvas)
    pen.text((14,3),"Graffiti yellow",fill="#f2f7f4",font=title)
    pen.text((15,33),"Point 3  ·  NSPARC  ·  13 Z planes  ·  8× vertical scale",fill="#c7dedb",font=small)
    for n,(wave,col) in enumerate(colors.items()):
        x=16+n*118;y=h+head+14
        pen.rounded_rectangle((x,y,x+11,y+11),3,fill=col)
        pen.text((x+19,y-5),f"{wave} nm",fill="#e4eeec",font=font)
    for j,(x0,y0) in enumerate(m["hull"]):
        x1,y1=m["hull"][(j+1)%len(m["hull"])]
        length=math.hypot(x1-x0,y1-y0)
        if length<2:
            continue
        for st in range(0,math.floor(length),8):
            t=st/length;s=min(1,(st+3)/length)
            pen.line([x0+(x1-x0)*t,head+y0+(y1-y0)*t,x0+(x1-x0)*s,head+y0+(y1-y0)*s],fill="#528886")
    frames.append(canvas)

# A shared adaptive palette avoids changes in color while the field rotates.
sample_w,sample_h=w//4,(h+head+foot)//4
sheet=Image.new("RGB",(sample_w*7,sample_h*6))
for i,frame in enumerate(frames):
    tile=frame.resize((sample_w,sample_h),Image.Resampling.NEAREST)
    sheet.paste(tile,(i%7*sample_w,i//7*sample_h))
palette=sheet.quantize(colors=256,method=Image.Quantize.MEDIANCUT,dither=Image.Dither.NONE)
indexed=[im.quantize(palette=palette,dither=Image.Dither.NONE) for im in frames]
out=work.parent/"outputs/Surface-series/Graffiti-yellow-four-channel-rotation.gif"
indexed[0].save(out,save_all=True,append_images=indexed[1:],duration=120,disposal=1,loop=0,optimize=False)
with Image.open(out) as saved:
    assert saved.n_frames==len(indexed)==42 and saved.size==frames[0].size and saved.info["loop"]==0
    digests=[];movement=[];previous=None;first=None
    for i,ref in enumerate(indexed):
        saved.seek(i)
        assert saved.info["duration"]==120
        rendered=saved.convert("RGB")
        assert rendered.tobytes()==ref.convert("RGB").tobytes()
        region=np.array(rendered.crop((0,head,w,head+h)),dtype=np.int16)
        if i==0:first=region
        if previous is not None:movement.append(np.abs(region-previous).mean())
        previous=region
        digests.append(hashlib.sha256(region.tobytes()).hexdigest())
    assert len(set(digests))==42
    seam=np.abs(previous-first).mean()
    assert seam<np.quantile(movement,.98)*1.25 and min(movement)>0
frames[0].save(raw/"first.png")
print(f"{out.name}: {len(frames)} distinct frames, {out.stat().st_size:,} bytes, {saved.size} px, loop 5.04 s.")
print(f"Image change on loop seam {seam:.2f}; successive frames span {min(movement):.2f} to {max(movement):.2f}.")
