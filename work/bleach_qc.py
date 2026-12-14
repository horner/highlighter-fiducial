"""Compare the later AX 488-nm observation to the middle plane of the AX stack."""
from pathlib import Path
import sys
import pandas as pd
from fluorescence_qc import inspect_input
before=Path('outputs/AX_surface_stack.nd2')
after=Path(sys.argv[1])
d1=pd.DataFrame(inspect_input(before,'AX baseline',100)[0])
d2=pd.DataFrame(inspect_input(after,'AX repeat',100)[0])
keys=['point_id','ink','nis_channel']
df=d1.merge(d2,on=keys,suffixes=('_baseline','_repeat'),validate='one_to_one')
result=[]
for _,r in df[df['type_baseline']=='fluorescence'].iterrows():
    if r['recorded_laser_power_percent_baseline']!=r['recorded_laser_power_percent_repeat'] or r['recorded_gain_percent_baseline']!=r['recorded_gain_percent_repeat']:
        raise RuntimeError('Acquisition settings differ.')
    a=r['ink_minus_blank_median_baseline'];b=r['ink_minus_blank_median_repeat']
    ar=r['roi_median_baseline'];br=r['roi_median_repeat']
    result.append({**{k:r[k] for k in keys},'ink_minus_blank_before_AU':a,'ink_minus_blank_after_AU':b,'change_AU':b-a,'percent_change_when_baseline_at_least_20_AU':round((b-a)*100/a,2) if a>=20 else '',
                   'center_median_before_AU':ar,'center_median_after_AU':br,'z_readback_change_um':round(r['z_um_repeat']-r['z_um_baseline'],3),
                   'clipped_ink_pct_before':r['ink_upper_clipping_pct_baseline'],'clipped_ink_pct_after':r['ink_upper_clipping_pct_repeat']})
out=pd.DataFrame(result);out.to_csv('outputs/AX_repeat_check.csv',index=False,encoding='utf-8-sig')
print(out[out.nis_channel.isin(['GFP','Cy5'])].to_string(index=False))
