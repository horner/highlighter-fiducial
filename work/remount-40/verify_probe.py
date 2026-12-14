"""Confirm the native 40x confocal capture before scanning the remounted disc."""
from pathlib import Path
import json
import re
import sys
import nd2
import numpy as np

run = Path(Path(__file__).with_name("current.txt").read_text())
mode = sys.argv[1]
with nd2.ND2File(run/(mode+"-stationary.nd2")) as f:
    channels=f.metadata.channels
    frame=f.read_frame(0)
    band=next(i for i,c in enumerate(channels) if c.channel.excitationLambdaNm==488 and "transmitDetector" not in c.microscope.modalityFlags)
    ch=channels[band]
    assert ch.microscope.objectiveMagnification==40 and ch.volume.bitsPerComponentSignificant==12
    assert .15 < f.voxel_size().x < 1.5 and np.isclose(f.voxel_size().x,f.voxel_size().y)
    capture=f.text_info.get("capturing","")
    assert ("Detector mode: NSPARC" if mode=="NSPARC" else "Detector mode: Multi-Channel") in capture
    expected=["DAPI","FITC","TRITC","Cy5"] if mode=="NSPARC" else ["GFP"]
    assert [c.channel.name for c in channels]==expected
    ev=next(e for e in f.events() if "Index" in e)
    xyz=[ev[k+" Coord [µm]"] for k in "XYZ"]
    assert np.max(np.abs(np.array(xyz)-[6137.8,4845,2079.04]))<.5
    im=(frame if frame.ndim==2 else frame[band]).reshape(f.sizes["Y"],f.sizes["X"])
    assert np.max(im)>0 and np.max(im)<=4095
    power=ev.get(ch.channel.name+" - Laser Power [%]")
    assert power is not None and abs(power-.2)<.02
    stats={"mode":mode,"channels":expected,"z_um":xyz[2],"xy_um":xyz[:2],"pixel_um":f.voxel_size().x,"excitation_nm":488,"power_pct":power,"events_gain_pct":ev.get(ch.channel.name+" - Gain [%]"),"raw_p50_p95_p99_max":np.percentile(im,[50,95,99,100]).tolist(),"saturated_fraction":float(np.mean(im==4095))}
    if stats["saturated_fraction"]>.015:raise ValueError(f"Substantial clipping in stationary test: {stats}")
    print(json.dumps(stats))
    (run/(mode+"-probe-verified.txt")).write_text(json.dumps(stats,indent=2),encoding="utf8")
