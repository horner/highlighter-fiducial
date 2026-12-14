from pathlib import Path
from datetime import datetime,timezone
import csv, nd2
from fluorescence_qc import inspect_input

base=Path("outputs")
early=base/"AX_surface_stack.nd2"
late=base/"AX_postcheck.nd2"
def get_times(path):
    out={}
    with nd2.ND2File(path) as f:
        for seq,inds in enumerate(f.loop_indices):
            if inds.get("Z",0)!=f.sizes.get("Z",1)//2:continue
            c=f.frame_metadata(seq).channels[0]
            t=(c.time.absoluteJulianDayNumber-2440587.5)*86400
            out[c.position.name]=(datetime.fromtimestamp(t,timezone.utc).astimezone().isoformat(timespec="milliseconds"),t)
    return out
def get_values(path):
    rows,_,_=inspect_input(path,'AX',100)
    return {(r['point_id'],r['nis_channel']):r for r in rows if r['type']=='fluorescence'}
a=get_values(early); b=get_values(late)
if a.keys()!=b.keys() or len(a)!=20:raise ValueError("Incomplete or mismatched point/channels")
ta=get_times(early); tb=get_times(late)
records=[]
for key in sorted(a):
    x,y=a[key],b[key]
    for k in ['x_um','y_um','recorded_laser_power_percent','recorded_gain_percent','emission_low_nm','emission_high_nm','field_width_um','field_height_um','native_bits','um_per_px_x','um_per_px_y']:
        if x[k]=='' or x[k]!=y[k]: raise ValueError(f'{key}: comparability mismatch: {k}, {x[k]}, {y[k]}')
    t1,s1=ta[x['nis_position']];t2,s2=tb[y['nis_position']]
    a1=x['ink_minus_blank_median']; a2=y['ink_minus_blank_median'];delta=a2-a1
    good=(a1>=20 and x['local_intensity_separation']=='ink P10 > blank P90')
    records.append({'point_id':key[0],'ink':x['ink'],'nis_channel':key[1],'excitation_nm':x['excitation_nm'],'before_local':t1,'after_local':t2,'elapsed_minutes':round((s2-s1)/60,3),
            'ink_raw_before_AU':x['ink_roi_median'],'blank_raw_before_AU':x['blank_roi_median'],'ink_raw_after_AU':y['ink_roi_median'],'blank_raw_after_AU':y['blank_roi_median'],
            'ink_minus_blank_before_AU':a1,'ink_minus_blank_after_AU':a2,'change_AU':delta,'percent_change_when_baseline_at_least_20_AU':round(100*delta/a1,2) if good else '',
            'criteria':'baseline corrected median >=20 AU and baseline ink P10 > blank P90' if good else 'Weak or overlapping baseline; see raw medians and absolute change.',
            'separation_before':x['local_intensity_separation'],'separation_after':y['local_intensity_separation'],'recorded_laser_percent':x['recorded_laser_power_percent'],'recorded_gain_percent':x['recorded_gain_percent'],
            'z_before_um':x['z_um'],'z_after_um':y['z_um'],'z_readback_change_um':round(y['z_um']-x['z_um'],3),'ink_clipped_before_percent':x['ink_upper_clipping_pct'],'ink_clipped_after_percent':y['ink_upper_clipping_pct']})
with (base/'AX_repeat_check.csv').open('w',newline='',encoding='utf-8-sig') as file:
    wr=csv.DictWriter(file,fieldnames=records[0]);wr.writeheader();wr.writerows(records)
for row in records:
    print(row["point_id"],row["nis_channel"],row["ink_minus_blank_before_AU"],row["ink_minus_blank_after_AU"],row["percent_change_when_baseline_at_least_20_AU"],row["elapsed_minutes"])
