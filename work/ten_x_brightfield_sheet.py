from pathlib import Path

import cv2
import nd2
import numpy as np
from PIL import Image,ImageDraw,ImageFont


source=Path("outputs/Surface-series/Runs/20261212_183551_808329_10x_light/10x_light.nd2")
dest=Path("outputs/Surface-series/10x-brightfield.png")
font_dir=Path("C:/Windows/Fonts")
names=["BIC green","BIC yellow","Graffiti yellow","Graffiti green","Sharpie green"]
ink="#18353C";muted="#4C6268";teal="#14685D"
sheet=Image.new("RGB",(1440,990),"white")
d=ImageDraw.Draw(sheet)


def label(x,y,value,size,color=ink,bold=False):
    font=ImageFont.truetype(str(font_dir/("segoeuib.ttf" if bold else "segoeui.ttf")),size)
    d.text((x,y),value,font=font,fill=color)


with nd2.ND2File(source) as f:
    assert f.sizes.get("P")==5 and f.sizes.get("Z",1)==1 and f.sizes.get("S")==3
    um=f.voxel_size().x
    cam=f.frame_metadata(0).channels[0].microscope
    assert cam.objectiveMagnification==10 and np.isclose(cam.objectiveNumericalAperture,.45)
    label(40,26,"The five ink marks in 10× brightfield",48,ink,True)
    label(43,103,"Hydroxyapatite disk   ·   Nikon DS-Fi3 color camera   ·   10× / 0.45 NA objective",25,muted)
    d.line((41,159,1398,159),fill="#C3D4CF",width=2)
    for seq,idx in enumerate(f.loop_indices):
        p=idx["P"]
        ch=f.frame_metadata(seq).channels[0]
        corrname=ch.position.name.lower().replace("grafitti","graffiti").replace("grafiti","graffiti")
        assert corrname==names[p].lower()
        col=p%3;row=p//3;x=42+col*464;y=184+row*400
        label(x,y,f"{p+1}   {names[p]}",29,ink,True)
        a=f.read_frame(seq)
        assert a.dtype==np.uint8 and a.shape==(2048,2880,3)
        sw=435;sh=round(a.shape[0]/a.shape[1]*sw)
        rgb=cv2.cvtColor(cv2.resize(a,(sw,sh),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2RGB)
        y0=y+57
        sheet.paste(Image.fromarray(rgb),(x,y0))
        scale=round(250/(um*a.shape[1])*sw)
        d.line((x+15,y0+sh-15,x+15+scale,y0+sh-15),fill="#111111",width=9)
        d.line((x+15,y0+sh-15,x+15+scale,y0+sh-15),fill="#FFFFFF",width=4)
    width_um=f.sizes["X"]*um
    height_um=f.sizes["Y"]*f.voxel_size().y
    x=42+2*464;y=584
    label(x,y,"Image scale",29,teal,True)
    label(x,y+64,"Every bar measures 250 µm.",24)
    label(x,y+115,f"Each field spans {width_um/1000:.2f} × {height_um/1000:.2f} mm.",22)
    label(x,y+178,"One optical plane per mark.",22)
    label(x,y+220,"Camera colors are shown at their",22,muted)
    label(x,y+253,"recorded brightness.",22,muted)

sheet.save(dest,dpi=(160,160))
print(dest)
