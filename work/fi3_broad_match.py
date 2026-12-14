"""Find a displaced copy of each acquired Fi3 field in the corresponding original field."""
import sys,csv
from pathlib import Path
import cv2
import nd2
import numpy as np
from PIL import Image,ImageDraw
from fi3_surface_focus import geometry

new=Path(sys.argv[1])
directory=Path(sys.argv[2]); directory.mkdir(parents=True,exist_ok=True)
out=[]; rows=[]
with nd2.ND2File('outputs/Optical_Fi3.nd2') as old,nd2.ND2File(new) as fresh:
    for i in range(fresh.sizes['P']):
        ref=old.read_frame(i).copy()
        frame=fresh.read_frame(i).copy()
        sc=fresh.voxel_size().x / old.voxel_size().x
        current=cv2.resize(frame,None,fx=sc,fy=sc,interpolation=cv2.INTER_AREA)
        xy,refmat,refmid=geometry(old.frame_metadata(i).channels[0],{},ref.shape[1],ref.shape[0])
        survey,mat,mid=geometry(fresh.frame_metadata(i).channels[0],{},frame.shape[1],frame.shape[0])
        center=refmid+np.linalg.solve(refmat,survey-xy)
        h,w=current.shape[:2]
        for sig1,sig2 in [(2,12),(7,35),(15,70)]:
            def feature(a):
                down=cv2.resize(a,None,fx=.5,fy=.5,interpolation=cv2.INTER_AREA).astype('float32')
                # all three camera channels, with a band-pass to exclude gross color shading
                return cv2.GaussianBlur(down,(0,0),sig1*.5)-cv2.GaussianBlur(down,(0,0),sig2*.5)
            ref_feat,query=feature(ref),feature(current)
            # Anchor: central 60% of the field; validate transfer with two side patches.
            offsets=[]
            for off in [[0,0],[-.25,-.19],[.25,.19]]:
                cy,cx=np.array(query.shape[:2])//2 + np.rint(np.array(off)*np.array(query.shape[:2])).astype(int)
                hy,hx=(np.array(query.shape[:2])*np.array([.13,.13])).astype(int)
                templ=query[cy-hy:cy+hy,cx-hx:cx+hx]
                pred=center*.5+np.array([cx,cy])-np.array(query.shape[:2][::-1])*.5
                x0=max(0,int(pred[0])-hx-230); y0=max(0,int(pred[1])-hy-230)
                x1=min(ref_feat.shape[1],int(pred[0])+hx+231); y1=min(ref_feat.shape[0],int(pred[1])+hy+231)
                corr=cv2.matchTemplate(ref_feat[y0:y1,x0:x1],templ,cv2.TM_CCOEFF_NORMED)
                iy,ix=np.unravel_index(corr.argmax(),corr.shape)
                offset=(np.array([ix+x0+hx,iy+y0+hy])-pred)*2.
                offsets.append((offset, float(corr[iy,ix])))
            if sig1==7:
                best=offsets[0]
            for tile,(d,cc) in enumerate(offsets):
                rows.append(dict(point=i+1,bandpass_fine_prior_px=sig1,bandpass_coarse_prior_px=sig2,
                            tile=tile,offset_x_prior_px=round(d[0],2),offset_y_prior_px=round(d[1],2),peak_ncc=round(cc,3)))
            print(i+1,sig1,[(np.round(v,0).tolist(),round(r,2)) for v,r in offsets])
        # Contact sheet shows the actual field, calibrated nominal crop and matching displaced crop.
        panels=[]
        for panel,crop_offset in [('10x',None),('4x expected',[0,0]),('4x texture estimate',best[0])]:
            if crop_offset is None:
                im=current
            else:
                im=cv2.getRectSubPix(ref,(w,h),tuple((center+crop_offset).astype('float32')))
            panels.append((panel,cv2.cvtColor(cv2.resize(im,(216,154),interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2RGB)))
        out.append(panels)
pic=Image.new('RGB',(5*222,3*183),'white')
draw=ImageDraw.Draw(pic)
for i,panels in enumerate(out):
    for k,(label,im) in enumerate(panels):
        x=i*222;y=k*183
        draw.text((x+2,y+2),'P'+str(i+1)+'   '+label,fill='black')
        pic.paste(Image.fromarray(im),(x+2,y+24))
pic.save(directory/'prior-field-comparison.png')
with (directory/'prior-field-broad-matches.csv').open('w',newline='') as f:
    writer=csv.DictWriter(f,fieldnames=rows[0]);writer.writeheader();writer.writerows(rows)
