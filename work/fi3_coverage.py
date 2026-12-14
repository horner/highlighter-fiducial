from pathlib import Path
import csv, cv2, nd2
import numpy as np

base=Path("outputs")
regions=list(csv.DictReader((base/"Fi3-reference-regions.csv").open()))
with nd2.ND2File(base/"Optical_Fi3.nd2") as f, (base/"Fi3-visible-color-coverage.csv").open("w",newline="") as out:
    w=csv.writer(out)
    w.writerow(["point","ink_label","contour_pct_of_eligible_disk","eligible_disk_pixels","contour_pixels_in_eligible_disk","eligible_pct_of_frame","score_threshold","pct_at_lower_score_cutoff","pct_at_higher_score_cutoff","reference_99th_percentile","disk_eligibility","interpretation"])
    for i in range(5):
        marked=cv2.imread(str(Path("work/Fi3_masks")/f"P{i+1}-visible-ink.png"),cv2.IMREAD_GRAYSCALE)>0
        rgb=f.read_frame(i)[:,:,::-1].copy()
        smooth=cv2.GaussianBlur(rgb,(0,0),4).astype(np.float32)
        level=smooth.mean(axis=2)
        valid=(level>=65)&(level<245)
        rule="RGB mean intensity 65 to <245 after Gaussian smoothing (sigma 4 px); full disk field"
        if i==4:
            # In narrow X strips locate the edge of the dark holder, then back off into the disk.
            centers=[]; stops=[]
            for x in range(0,level.shape[1],60):
                profile=np.median(level[:,x:x+60],axis=1)
                centers.append(x+29.5)
                stops.append(np.flatnonzero(profile>=30)[-1])
            edge=np.interp(np.arange(level.shape[1]),centers,stops)
            valid&=(np.arange(level.shape[0])[:,None]<edge[None,:]-125)
            rule+="; disk ends 125 px above last median intensity >=30 along Y in 60-px X strips, linearly interpolated"
            print('P5 edge range',min(stops),max(stops))
        total=np.maximum(smooth.sum(axis=2),1)
        chrom=np.stack(((smooth[:,:,1]-smooth[:,:,2])/total,(smooth[:,:,1]-smooth[:,:,0])/total),axis=2)
        def patch(a,row):
            x,y=int(row["center_x_px"]),int(row["center_y_px"])
            return a[y-100:y+100,x-100:x+100]
        b,s=regions[2*i:2*i+2]
        bmed=np.median(patch(chrom,b),axis=(0,1))
        direction=np.median(patch(chrom,s),axis=(0,1))-bmed
        score=((chrom-bmed)@direction)/(direction@direction)
        floor=np.quantile(patch(score,b),.99)
        rates=[]
        for basecut in [.25,.30,.35]:
            threshold=max(basecut,floor)
            m=np.uint8((level>=65)&(score>threshold))
            _,labels,stats,_=cv2.connectedComponentsWithStats(m)
            keep=stats[:,cv2.CC_STAT_AREA]*f.voxel_size().x**2>=625
            keep[0]=False
            res=keep[labels]
            if basecut==.30: assert np.array_equal(res,marked)
            rates.append(100*(res&valid).sum()/valid.sum())
        n=int((marked&valid).sum())
        print('P'+str(i+1),np.round(rates,2),'eligible%',round(valid.mean()*100,2),'cut',round(max(.3,floor),3))
        w.writerow([i+1,b["ink_label"],round(rates[1],2),int(valid.sum()),n,round(valid.mean()*100,2),round(max(.3,floor),6),round(rates[0],2),round(rates[2],2),round(floor,6),rule,"Color coordinates = ((G-B),(G-R))/(R+G+B). Subtract the median of the local bare reference and project onto the bare-to-marked-reference direction (scaled to 1 at the marked median). Keep scores above max(0.30, bare 99th percentile) and components of at least 625 um2. Includes similar colors from other marks; faint ink may be missed. Alternate score cutoffs are 0.25 or 0.35 with the same bare-site floor. Reference coordinates in Fi3-reference-regions.csv."])

