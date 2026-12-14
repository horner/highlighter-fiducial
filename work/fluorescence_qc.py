"""Quantify raw NIS fluorescence planes by position and channel, then render a field matrix."""
from pathlib import Path
import argparse,csv,json,re
import numpy as np
import nd2
from PIL import Image
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

LABELS=['BIC green','BIC yellow','Graffiti yellow','Graffiti green','Sharpie green']
SRC_POINTS=np.array([[1756.737,6324.098],[3339.398,7008.705],[5609.762,5471.814],[8915.776,6562.452],[4723.692,10823.647]])

def read_reference_regions():
    path=Path('outputs/Fi3-reference-regions.csv')
    with path.open(encoding='utf-8-sig',newline='') as file:
        return {(int(r['point']),r['region']):np.array([float(r['stage_x_mm']),float(r['stage_y_mm'])])*1000 for r in csv.DictReader(file)}

def stage_roi(img,center_stage,center_pixel,pix_to_stage,xy_target,px,py):
    # Approximately 219 um square in each frame; aligned with the scan axes.
    x,y=np.round(center_pixel+np.linalg.solve(pix_to_stage,xy_target-center_stage)).astype(int)
    sx=max(1,round(218.5166/px));sy=max(1,round(218.5166/py))
    x0=x-sx//2;y0=y-sy//2
    if x0<0 or y0<0 or x0+sx>img.shape[1] or y0+sy>img.shape[0]:
        return None,x,y
    return img[y0:y0+sy,x0:x0+sx],x,y

def inspect_input(path,mode,roi_um):
    records=[]; fields={}; summaries={}; refs=read_reference_regions()
    with nd2.ND2File(path) as f:
        shape=f.sizes; npts=shape.get('P',1); nchan=shape.get('C',1); nz=shape.get('Z',1)
        if npts != 5 or shape.get('T',1)>1 or shape.get('S',1)>1:
            raise ValueError(f'Unexpected dimensions {shape}; inspect ND2 before analysis.')
        if not all(f.metadata.channels[0].volume.axesCalibrated[:2]):
            raise ValueError('No XY pixel calibration.')
        center_z=nz//2; px,py=f.voxel_size()[:2]
        dx=round(roi_um/px);dy=round(roi_um/py)
        if not (0<dx<=shape['X'] and 0<dy<=shape['Y']): raise ValueError(f'ROI does not fit in {shape}')
        indices=[i for i,idx in enumerate(f.loop_indices) if idx.get('Z',0)==center_z]
        points=next(e.parameters.points for e in f.experiment if e.type=='XYPosLoop')
        h,w=shape['Y'],shape['X'];x0=(w-dx)//2;y0=(h-dy)//2
        if len(indices)!=5: raise ValueError(f'Unexpected central plane count: {len(indices)}')
        desc=f.text_info.get('description','')
        summaries['acquisition_text']=desc.split('Plane #2:')[0]
        setting=f.unstructured_metadata()['ImageMetadataSeqLV|0']['SLxPictureMetadata']['PicturePlanes']['SampleSetting']['0']['DeviceSetting']
        stage_orient=np.diag([setting['XOrientation0'],setting['YOrientation0']])
        frame_events={r['Index']:r for r in f.events() if 'Index' in r}
        summaries['sizes']=dict(shape); summaries['voxel_um']=f.voxel_size()._asdict()
        for seq in indices:
            pidx=f.loop_indices[seq]['P']
            pos=points[pidx]
            stage=np.array([pos.stagePositionUm.x,pos.stagePositionUm.y])
            inkindex=np.argmin(np.linalg.norm(SRC_POINTS-stage,axis=1))
            if np.linalg.norm(SRC_POINTS[inkindex]-stage)>8:
                raise ValueError(f'Cannot match ND position {pidx} at {stage}')
            a=f.read_frame(seq)
            if nchan==1 and a.ndim==2:a=a[None,...]
            if a.shape!=(nchan,h,w):raise ValueError(f'Unexpected frame shape {a.shape}')
            met=f.frame_metadata(seq)
            for ci,ch in enumerate(met.channels):
                b=a[ci];region=b[y0:y0+dy,x0:x0+dx]
                bits=ch.volume.bitsPerComponentSignificant;cap=2**bits-1
                defined=bool(np.issubdtype(b.dtype,np.unsignedinteger) and int(b.max())<=cap)
                def frac(test):return round(float(test.mean())*100,5)
                name=ch.channel.name
                rec={'mode':mode,'point_id':int(inkindex+1),'ink':LABELS[inkindex],'nis_position':pos.name,
                    'channel_index':ci+1,'nis_channel':name,'excitation_nm':ch.channel.excitationLambdaNm,
                    'nis_emission_metadata_nm':ch.channel.emissionLambdaNm,'source':Path(path).name,'z_index_1_based':center_z+1,
                    'z_count':nz,'x_um':stage[0],'y_um':stage[1],'z_um':frame_events.get(seq,{}).get('Z Coord [\u00b5m]',ch.position.stagePositionUm.z),
                    'native_bits':bits,'native_unsigned_ceiling':cap if defined else '',
                    'um_per_px_x':px,'um_per_px_y':py,'field_width_um':round(w*px,3),'field_height_um':round(h*py,3),
                    'roi_width_um':round(dx*px,3),'roi_height_um':round(dy*py,3),
                    'field_min':float(b.min()),'field_median':float(np.median(b)),'field_p99':float(np.percentile(b,99)),'field_max':float(b.max()),
                    'field_zero_pct':frac(b==0),'field_at_or_below_1pct_fs_pct':frac(b<=.01*cap) if defined else '',
                    'field_upper_clipping_pct':frac(b==cap) if defined else '',
                    'roi_median':float(np.median(region)),'roi_mean':round(float(region.mean()),3),
                    'roi_p10':float(np.percentile(region,10)),'roi_p90':float(np.percentile(region,90)),
                    'roi_upper_clipping_pct':frac(region==cap) if defined else ''}
                actual=np.array([frame_events.get(seq,{}).get('X Coord [\u00b5m]',ch.position.stagePositionUm.x),frame_events.get(seq,{}).get('Y Coord [\u00b5m]',ch.position.stagePositionUm.y)])
                transform=stage_orient @ np.array(ch.volume.cameraTransformationMatrix).reshape(2,2) @ np.diag([px,py])
                rec['stage_error_from_saved_um']=round(float(np.linalg.norm(actual-stage)),3)
                rec['type']='transmitted light' if 'transmitDetector' in ch.microscope.modalityFlags else 'fluorescence'
                rec['recorded_laser_power_percent']=frame_events.get(seq,{}).get(f'{name} - Laser Power [%]','')
                rec['recorded_gain_percent']=frame_events.get(seq,{}).get(f'{name} - Gain [%]','')
                window=re.search(r'Component '+re.escape(name)+r':.{0,160}?Emission Range: (\d+) nm - (\d+) nm',desc,re.S)
                rec['emission_low_nm']=int(window.group(1)) if window else ''
                rec['emission_high_nm']=int(window.group(2)) if window else ''
                for key,label in [('ink','visible ink'),('blank','visually unmarked')]:
                    v,cx,cy=stage_roi(b,actual,np.array([w/2,h/2]),transform,refs[int(inkindex+1),label],px,py)
                    rec[f'{key}_center_x_px']=int(cx);rec[f'{key}_center_y_px']=int(cy)
                    rec[f'{key}_roi_median']=float(np.median(v)) if v is not None else ''
                    rec[f'{key}_roi_p10']=float(np.percentile(v,10)) if v is not None else ''
                    rec[f'{key}_roi_p90']=float(np.percentile(v,90)) if v is not None else ''
                    rec[f'{key}_upper_clipping_pct']=frac(v==cap) if v is not None and defined else ''
                ink=rec['ink_roi_median'];blank=rec['blank_roi_median']
                rec['ink_minus_blank_median']=round(ink-blank,3) if ink!='' and blank!='' else ''
                rec['center_minus_blank_median']=round(rec['roi_median']-blank,3) if blank!='' else ''
                if rec['ink_roi_p10']!='' and rec['blank_roi_p90']!='':
                    rec['local_intensity_separation']=('ink P10 > blank P90' if rec['ink_roi_p10']>rec['blank_roi_p90'] else
                        'ink P90 < blank P10' if rec['ink_roi_p90']<rec['blank_roi_p10'] else 'overlap')
                else:
                    rec['local_intensity_separation']='ROI outside imaged field'
                records.append(rec)
                fields[(int(inkindex),ci)]=np.array(Image.fromarray(b.astype('float32')).resize((min(520,w),max(1,round(h/w*min(520,w)))),Image.Resampling.BOX))
        summaries['stage_point_names']=[p.name for p in points]
    return records,fields,summaries

def channels_for_plot(datasets):
    columns=[]
    for order,(records,pics,_) in enumerate(datasets):
        ids=sorted({r['channel_index'] for r in records if r['type']=='fluorescence'})
        for ci in ids:
            group=[r for r in records if r['channel_index']==ci]
            columns.append((group[0]['excitation_nm'],order,ci,group,pics))
    return sorted(columns,key=lambda v:v[:2])

def save_figure(datasets,path):
    from matplotlib.patches import Rectangle
    cols=channels_for_plot(datasets);ncols=len(cols)
    fig,axs=plt.subplots(5,ncols,figsize=(2.05*ncols+1.8,10.8),squeeze=False)
    for j,(nm,mo,ci,group,pics) in enumerate(cols):
        r=group[0]
        upper=max(max(v['field_p99'] for v in group),1)
        for i in range(5):
            ax=axs[i,j];pic=pics[i,ci-1]
            ax.imshow(pic,vmin=0,vmax=upper,cmap='gray',interpolation='nearest',aspect='equal')
            rr=next(v for v in group if v['point_id']==i+1)
            fac=pic.shape[1]*rr['um_per_px_x']/rr['field_width_um']
            for prefix,color in [('ink','#ff3bbd'),('blank','#37d7da')]:
                if rr[f'{prefix}_roi_median']=='':
                    continue
                rad=218.5166/rr['um_per_px_x']*.5
                ax.add_patch(Rectangle(((rr[f'{prefix}_center_x_px']-rad)*fac,(rr[f'{prefix}_center_y_px']-rad)*fac),2*rad*fac,2*rad*fac,fill=False,ec=color,lw=1))
            ax.set_xticks([]);ax.set_yticks([])
            for sp in ax.spines.values():sp.set_visible(False)
            if j==0:ax.set_ylabel(f'P{i+1}  {LABELS[i]}',fontsize=10,labelpad=12,rotation=0,ha='right',va='center')
            if i==0:ax.set_title(f"{r['mode']}  |  {r['nis_channel']}\n{nm:.0f} nm excitation",fontsize=10)
            if i==4:ax.set_xlabel(f"Display 0–{upper:,.0f} AU\nField width {r['field_width_um']:,.0f} µm",fontsize=9)
    fig.suptitle('Fluorescence at five marked positions',fontsize=21,x=.02,y=.98,ha='left',fontweight='bold')
    fig.text(.02,.93,'Common linear scale down each column. Magenta boxes mark the optical ink patches; cyan boxes mark visually unmarked disk.',fontsize=11)
    fig.subplots_adjust(left=1.4/(2.05*ncols+1.8),right=.986,top=.86,bottom=.075,wspace=.06,hspace=.12)
    fig.savefig(path,dpi=160,bbox_inches='tight',facecolor='white');plt.close(fig)

def save_profiles(datasets,target):
    cols=channels_for_plot(datasets)
    rows=[]
    for i,name in enumerate(LABELS):
        line={'point_id':i+1,'ink':name}
        for nm,mo,ci,group,_ in cols:
            r=next(row for row in group if row['point_id']==i+1)
            key=f"{r['mode']} {nm:.0f} nm {r['nis_channel']} (ink minus blank, AU)"
            line[key]=r['ink_minus_blank_median']
        rows.append(line)
    with target.open('w',newline='',encoding='utf-8-sig') as out:
        writer=csv.DictWriter(out,fieldnames=rows[0].keys());writer.writeheader();writer.writerows(rows)

if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--input',action='append',nargs=2,metavar=('MODE','PATH'),required=True)
    parser.add_argument('--out',type=Path,required=True)
    parser.add_argument('--roi',type=float,default=100)
    args=parser.parse_args();args.out.mkdir(exist_ok=True,parents=True)
    datasets=[];all_rows=[];meta={}
    for mode,path in args.input:
        result=inspect_input(path,mode,args.roi);datasets.append(result);all_rows.extend(result[0]);meta[mode]=result[2]
    cols=list(all_rows[0]);all_rows.sort(key=lambda r:(r['mode'],r['point_id'],r['channel_index']))
    with (args.out/'Fluorescence_measurements.csv').open('w',newline='',encoding='utf-8-sig') as out:
        writer=csv.DictWriter(out,fieldnames=cols);writer.writeheader();writer.writerows(all_rows)
    (args.out/'fluorescence_acquisition_metadata.json').write_text(json.dumps(meta,indent=2,ensure_ascii=False),encoding='utf8')
    save_figure(datasets,args.out/'Fluorescence_five_fields.png')
    save_profiles(datasets,args.out/'Ink_fluorescence_profiles.csv')
    for r in all_rows:
        print(r['mode'],r['point_id'],ascii(r['nis_channel']),r['roi_median'],r['field_p99'],r['field_max'],r['field_upper_clipping_pct'],r['field_at_or_below_1pct_fs_pct'])
