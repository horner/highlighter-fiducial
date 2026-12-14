"""Recheck the 43 preselected P3 samples in an independent reverse-direction camera series."""
from pathlib import Path
import cv2
import nd2
import numpy as np
import pandas as pd

HERE=Path(__file__).resolve().parent
OUT=HERE.parents[1]/"outputs/Surface-series"
src=OUT/"Recovery-10x"
paths=[src/"P3-Fi3-at-recovery-Z.nd2",*sorted((src/"P3-Fi3-withdraw-185916").glob("*.nd2"))]
accepted=pd.read_csv(OUT/"Disc-face-heights.csv").query("point==3").copy()
z=[];score=[]
for path in paths:
    with nd2.ND2File(path) as f:
        m=f.frame_metadata(0).channels[0]
        ev=f.events()[0]
        assert np.allclose([ev["X Coord [µm]"],ev["Y Coord [µm]"]],[5468.90,5014.40],atol=.18,rtol=0)
        assert f.sizes=={"Y":2048,"X":2880,"S":3}
        assert abs(f.voxel_size().x-.43350)<.0001
        z.append(ev["Z Coord [µm]"])
        plane=cv2.cvtColor(cv2.resize(f.read_frame(0),None,fx=.5,fy=.5,interpolation=cv2.INTER_AREA),cv2.COLOR_BGR2GRAY)
        smooth=cv2.GaussianBlur(plane.astype('f'),(0,0),1.)
        dx=cv2.Sobel(smooth,cv2.CV_32F,1,0,ksize=3)
        dy=cv2.Sobel(smooth,cv2.CV_32F,0,1,ksize=3)
        def tile(v):
            return v[:,16:16+64*22].reshape(16,64,22,64).mean((1,3))
        s=tile(dx*dx+dy*dy)/np.maximum(tile(plane),1)**2
        score.append(s[accepted.row,accepted.col])
z=np.array(z);score=np.array(score)
assert len(z)==25 and np.max(np.diff(z))<0
best=score.argmax(axis=0)
accepted["reverseFocusZUm"]=z[best]
accepted["reverseEndToPeak"]=np.maximum(score[0],score[-1])/np.max(score,axis=0)
accepted["differenceUm"]=accepted.reverseFocusZUm-accepted.zUm
accepted.to_csv(HERE/"independent-P3-patches.csv",index=False)
np.savez_compressed(HERE/"independent-P3-curves.npz",z=z,score=score)
print(accepted[["reverseFocusZUm","reverseEndToPeak","differenceUm"]].quantile([0,.1,.5,.9,1]))
print(accepted.reverseFocusZUm.value_counts())
