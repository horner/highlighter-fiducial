"""Measure apparent widths in fixed, pixel-matched, independently acquired 488 nm regions."""
from pathlib import Path
import csv
import gzip
import json
import hashlib
import numpy as np

here = Path(__file__).resolve().parent
source = here.parent / "channel-volume"
meta = json.loads((source / "data.json").read_text(encoding="utf8"))
size = 32


def block_means(volume, start):
    strip = volume[:,128:384,start:start+96]
    return strip.reshape(13,8,size,3,size).mean(axis=(2,4))


def crossings(signal,z):
    peak = np.argmax(signal)
    level = signal[peak]/2
    edges = np.flatnonzero(np.diff(signal>level))
    below = edges[edges < peak]
    above = edges[edges >= peak]
    def interpolate(k):
        return z[k]+(level-signal[k])*(z[k+1]-z[k])/(signal[k+1]-signal[k])
    left = np.nan if not len(below) else interpolate(below[-1])
    right = np.nan if not len(above) else interpolate(above[0])
    return peak,left,right


def save_csv(name,rows):
    with (here / name).open("w",newline="",encoding="utf8") as out:
        wr=csv.DictWriter(out,fieldnames=list(rows[0]))
        wr.writeheader()
        wr.writerows(rows)


result,aggregate=[],[]
for key,s in meta["series"].items():
    c=s["channels"]["488"]
    b=gzip.decompress((source/c["file"]).read_bytes())
    assert hashlib.sha256(b).hexdigest()==c["rawSha256"]
    vol=np.frombuffer(b,dtype="<u2").reshape(13,512,512)
    z=np.array(s["zs"])
    fg=block_means(vol,208)
    bg=block_means(vol,32)
    avgbg=bg.mean(axis=(1,2))
    avgfg=fg.mean(axis=(1,2))
    bgmax=bg.max(axis=(1,2))
    delta=avgfg-avgbg
    pk,lo,hi=crossings(delta,z)
    print(key,"strip",z[pk],lo,hi,hi-lo,"endpoints",(delta[[0,-1]]/delta[pk]).round(3))
    for i in range(len(z)):
        aggregate.append(dict(detector=key,plane=i+1,z_um=z[i],strip=avgfg[i],reference=avgbg[i],strip_excess=delta[i],fraction_peak=delta[i]/delta[pk],maximum_reference_block=bgmax[i]))
    for row,col in np.ndindex(8,3):
        signal=fg[:,row,col]-avgbg
        peak,left,right=crossings(signal,z)
        result.append(dict(detector=key,x=208+size*col,y=128+size*row,
                           low_fraction=signal[0]/signal[peak],high_fraction=signal[-1]/signal[peak],
                           lowest_excess=signal.min(),peak_excess=signal[peak],peak_um=z[peak],
                           half_lo_um=left,half_hi_um=right,width_um=right-left,
                           low_over_max_bg=bool(fg[0,row,col]>bgmax[0]),high_over_max_bg=bool(fg[-1,row,col]>bgmax[-1])))
save_csv("patches.csv",result)
save_csv("strip-profile.csv",aggregate)
common={}
for key in meta["series"]:
    report=[r for r in result if r["detector"]==key]
    valid={(r["x"],r["y"]):r for r in report if np.isfinite(r["width_um"])}
    common[key]=valid
    print(key,"field valid",len(valid), "FWHM quartiles", np.percentile([r["width_um"] for r in valid.values()],[25,50,75]))
    print("exceeds maximum local bg block at both ends",sum(r["low_over_max_bg"] and r["high_over_max_bg"] for r in report))
    print("unbracketed",[(r["x"],r["y"]) for r in report if not np.isfinite(r["width_um"])])
shared=sorted(set(common["nsparc"])&set(common["ax"]))
for key in meta["series"]:
    print(key,"paired bracketed",len(shared),"FWHM quartiles", np.percentile([common[key][k]["width_um"] for k in shared],[25,50,75]))
