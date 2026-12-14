from pathlib import Path
import nd2,numpy as np,cv2
from PIL import Image,ImageDraw
from scipy.stats import pearsonr,spearmanr
modes={}
canvas=Image.new('RGB',(4*260,2*280),'white');dr=ImageDraw.Draw(canvas)
x,y=223,289
for row,(mode,stem) in enumerate([('AX','AX'),('NSPARC','NSPARC_CF')]):
 with nd2.ND2File(Path('outputs')/(stem+'_surface_stack.nd2')) as f:
  seq=next(i for i,it in enumerate(f.loop_indices) if it['P']==0 and it.get('Z',0)==f.sizes.get('Z',1)//2);a=f.read_frame(seq)
  modes[mode]={}
  for j,c in enumerate(f.metadata.channels):
   if c.channel.excitationLambdaNm is None or not c.channel.excitationLambdaNm:continue
   nm=int(c.channel.excitationLambdaNm)
   img=a[j].astype(np.float32)
   # Clip extreme noise/litter before spatial filtering, determined locally over display field.
   crop=img[y-80:y+80,x-80:x+80];lo,hi=np.percentile(crop,[1,99])
   if hi<=lo:hi=lo+1
   rr=np.clip((crop-lo)/(hi-lo)*255,0,255).astype(np.uint8)
   col=[405,488,561,640].index(nm)
   canvas.paste(Image.fromarray(rr).resize((256,256)),(260*col,280*row+20))
   dr.text((260*col+4,280*row+2),f'{mode} {nm} nm  ({lo:.0f}-{hi:.0f})',fill='black')
   # Use unenhanced raw values for correlation; isolate bands above 1 pixel from coarse spatial shading.
   modes[mode][nm]=cv2.GaussianBlur(img,(0,0),1)-cv2.GaussianBlur(img,(0,0),5)
canvas.save('work/bic-local-chromatic-test.jpg')
def corr(a,b):
 a=a.ravel();b=b.ravel()
 if a.std()==0 or b.std()==0:return float('nan')
 return np.corrcoef(a,b)[0,1]
def calc(A,B,cy,cx,h):
 ref=A[cy-h:cy+h,cx-h:cx+h]
 def shift(dx,dy):return corr(ref,B[cy-h+dy:cy+h+dy,cx-h+dx:cx+h+dx])
 control=[shift(dx,dy) for dx in [-48,-32,-16,0,16,32,48] for dy in [-48,-32,-16,0,16,32,48] if 16<=np.hypot(dx,dy)<=68]
 best=max((shift(dx,dy),dx,dy) for dx in range(-5,6) for dy in range(-5,6))
 return np.round([shift(0,0),np.nanmedian(control),np.nanquantile(control,.95),*best],3)
for mode,imgs in modes.items():
 for nm in [405,561,640]:
  print(mode,nm,'64px half',calc(imgs[488],imgs[nm],y,x,64),'inkref',calc(imgs[488],imgs[nm],y,x,13))
  print('quads',[calc(imgs[488],imgs[nm],y+dy,x+dx,32).tolist() for dy in [-32,32] for dx in [-32,32]])
for nm in [405,488,561,640]:
 print('across',nm,calc(modes['AX'][nm],modes['NSPARC'][nm],y,x,64))
