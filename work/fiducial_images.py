from pathlib import Path
import csv

import nd2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

OUT = Path("outputs")
WORK = Path("work")
rows = list(csv.DictReader((OUT / "Fluorescence_measurements.csv").open(encoding="utf-8-sig")))
raw = {"AX": "AX_surface_stack.nd2", "NSPARC": "NSPARC_CF_surface_stack.nd2"}
samples = [(3, 488, "Graffiti yellow"), (1, 640, "BIC green"), (4, 488, "Graffiti green")]
fonts = Path("C:/Windows/Fonts")
def font(size, bold=False):
    return ImageFont.truetype(str(fonts / ("segoeuib.ttf" if bold else "segoeui.ttf")),size)

def crop(mode, point, wave, side=144):
    row = next(r for r in rows if r["mode"] == mode and int(r["point_id"]) == point and float(r["excitation_nm"]) == wave and r["type"] == "fluorescence")
    with nd2.ND2File(OUT / raw[mode]) as f:
        idx = next(i for i, item in enumerate(f.loop_indices) if item["Z"] == 1 and item["P"] == point-1)
        arr = f.read_frame(idx)[int(row["channel_index"])-1].copy()
        px_um=f.voxel_size().x
    x,y = (int(row[key]) for key in ("ink_center_x_px", "ink_center_y_px"))
    return arr[y-side//2:y+side//2,x-side//2:x+side//2], px_um

def main():
    im=Image.new("RGB",(1136,778),"#ffffff")
    d=ImageDraw.Draw(im)
    dark="#132e37"; muted="#415d66"
    d.text((36,17),"Fluorescent landmarks on the disk",font=font(38,True),fill=dark)
    d.text((38,73),"Same physical crops in AX and NSPARC, at the saved surface focus",font=font(24),fill=muted)
    for col,(point,wave,label) in enumerate(samples):
        x=192+col*309
        d.text((x,128),label,font=font(26,True),fill=dark)
        d.text((x,164),f"Point {point}   /   {wave} nm excitation",font=font(19),fill=muted)
        for k,mode in enumerate(raw):
            a,px_um=crop(mode,point,wave)
            lo,hi=np.percentile(a,[1,99.5])
            view=(np.clip((a.astype(float)-lo)/max(1,hi-lo),0,1)*255).astype('uint8')
            tile=Image.fromarray(view).convert("RGB").resize((248,248),Image.Resampling.NEAREST)
            y=206+265*k
            im.paste(tile,(x,y))
            if k==1:
                bar=round(250/px_um*248/a.shape[1]); bx=x+14;by=y+227
                d.rectangle((bx-2,by-2,bx+bar+2,by+5),fill="black")
                d.rectangle((bx,by,bx+bar,by+3),fill="white")
    d.text((38,313),"AX",font=font(30,True),fill=dark)
    d.text((38,565),"NSPARC",font=font(27,True),fill=dark)
    d.text((39,603),"CF mode",font=font(21),fill=muted)
    d.text((38,740),"Bars = 250 µm. Each crop is 1.25 mm wide. Contrast scaled per panel to show texture.",font=font(19),fill=muted)
    im.save(OUT / "Fiducial-landmarks.png")

def bic_channels():
    im=Image.new("RGB",(1200,758),"white")
    d=ImageDraw.Draw(im)
    ink="#132e37";muted="#415d66"
    d.text((23,12),"BIC green at point 1",font=font(40,True),fill=ink)
    d.text((24,75),"Same 1.25 mm crop in all eight panels",font=font(25),fill=muted)
    for j,(wave,name) in enumerate([(405,"DAPI"),(488,"GFP / FITC"),(561,"RFP / TRITC"),(640,"Cy5")]):
        x=174+j*253
        d.text((x,135),f"{wave} nm",font=font(27,True),fill=ink)
        d.text((x,174),name,font=font(19),fill=muted)
        for k,mode in enumerate(raw):
            a,px_um=crop(mode,1,wave)
            lo,hi=np.rint(np.percentile(a,[1,99.5])).astype(int)
            frame=(np.clip((a.astype(float)-lo)/max(1,hi-lo),0,1)*255).astype("uint8")
            tile=Image.fromarray(frame).convert("RGB").resize((214,214),Image.Resampling.NEAREST)
            y=211+k*270
            im.paste(tile,(x,y))
            if k==1:
                bar=round(250/px_um*214/a.shape[1])
                bx=x+13;by=y+198
                d.rectangle((bx-2,by-2,bx+bar+2,by+4),fill="black")
                d.rectangle((bx,by,bx+bar,by+2),fill="white")
            d.text((x,y+218),f"Display: {lo}–{hi} counts",font=font(18),fill=muted)
    d.text((20,292),"AX",font=font(30,True),fill=ink)
    d.text((20,565),"NSPARC",font=font(27,True),fill=ink)
    d.text((21,602),"CF mode",font=font(20),fill=muted)
    im.save(OUT/"BIC-green-four-channels.png")

if __name__=="__main__":
    main()
    bic_channels()
