from pathlib import Path
p=Path('work/fluorescence_qc.py');s=p.read_text(encoding='utf8')
i=s.index('def save_figure');j=s.index("if __name__",i)
s=s[:i]+'''def channels_for_plot(datasets):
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
            if i==0:ax.set_title(f"{r['mode']}  |  {r['nis_channel']}\\n{nm:.0f} nm excitation",fontsize=10)
            if i==4:ax.set_xlabel(f"Display 0–{upper:,.0f} AU\\nField width {r['field_width_um']:,.0f} µm",fontsize=9)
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

''' + s[j:]
s=s.replace("save_figure(datasets,args.out/'Fluorescence_five_fields.png')","save_figure(datasets,args.out/'Fluorescence_five_fields.png')\n    save_profiles(datasets,args.out/'Ink_fluorescence_profiles.csv')")
p.write_text(s,encoding='utf8')
