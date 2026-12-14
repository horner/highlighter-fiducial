"""Continue the same-mount five-point run after the completed NSPARC native file passes verification."""
from pathlib import Path
import sys
import subprocess
import time
import nd2
import numpy as np

root=Path(__file__).resolve().parents[1]
out=root/"outputs/Surface-series"
ns=out/"Runs/20261212_191602_762289_10x_nsparc"
job=out/"Job/run_surface.py"
until=time.monotonic()+550
while not (ns/"recorded-points.xml").is_file():
    if time.monotonic()>until:
        raise RuntimeError("Five-point NSPARC file did not reach verified saved positions.")
    time.sleep(1)
subprocess.run([sys.executable,"-B",str(job),"--verify-stage",str(ns)],check=True)
test=out/"Recovery-10x/P3-AX-gain15.nd2"
if test.exists():
    raise FileExistsError(test)
subprocess.run([sys.executable,"-B",str(root/"work/ax15_reference.py")],check=True)
with nd2.ND2File(test) as f:
    ch=[c.channel.name for c in f.metadata.channels].index("GFP")
    event=f.events()[0]
    image=f.read_frame(0)[ch]
    assert abs(float(event["GFP - Gain [%]"])-15)<.1
    assert abs(float(event["GFP - Laser Power [%]"])-.2)<.01
    assert 4292.4<float(event["Z Coord [µm]"])<4293.6
    clipped=(image>=4095).mean()*100
    print("P3 gain 15%; maximum count",image.max(),"99th percentile",np.percentile(image,99),"clipped percent",clipped,flush=True)
    if clipped>.1 or np.percentile(image,99)<100:
        raise RuntimeError("Review AX reference signal or clipping before the five-field run.")
subprocess.run([sys.executable,"-B",str(job),"--objective","10","--mode","ax","--points",
    str(out/"Recovery-10x/10x-fluorescence-sampling-centers.xml"),"--half-range","24","--step","4",
    "--action","run"],check=True)
