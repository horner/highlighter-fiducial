"""Independent whole-field and fixed-patch measurements from a native 40x scan."""
import argparse
import csv
import json
from pathlib import Path

import nd2
import numpy as np


def summarize_curve(z, curve):
    i = int(np.argmax(curve))
    ties = np.flatnonzero(curve==curve[i])
    half=curve[i]/2
    changes=np.flatnonzero((curve[:-1] <= half) != (curve[1:] <= half))
    lower=changes[changes<i]
    upper=changes[changes>=i]
    def interpolate(k):
        return float(z[k]+(half-curve[k])*(z[k+1]-z[k])/(curve[k+1]-curve[k]))
    left=interpolate(lower[-1]) if len(lower) else None
    right=interpolate(upper[0]) if len(upper) else None
    return dict(peak_z_um=float(z[i]), peak=float(curve[i]), low=float(curve[0]),
                high=float(curve[-1]), low_percent_peak=float(100*curve[0]/curve[i]),
                high_percent_peak=float(100*curve[-1]/curve[i]),
                equally_highest_planes_z_um=z[ties].tolist(),
                half_height_lower_z_um=left,half_height_upper_z_um=right,
                apparent_full_width_half_maximum_um=(right-left) if None not in (left,right) else None)


def run(path, dest):
    out = []
    by_band = {}
    with nd2.ND2File(path) as f:
        names = [c.channel.name for c in f.metadata.channels]
        if names == ["GFP"]:
            bands, count, dz = ("GFP",), 121, .5
        else:
            assert names == ["DAPI","FITC","TRITC","Cy5"]
            bands, count, dz = ("FITC","TRITC"), 61, 1
        assert f.sizes["Z"]==count and f.sizes.get("C",1)==len(names)
        assert tuple(f.sizes[v] for v in ("Y","X"))==(512,512)
        assert all(f.sizes.get(v,1)==1 for v in ("P","T","S"))
        assert all(c.microscope.objectiveMagnification==40 for c in f.metadata.channels)
        ev = sorted(f.events(), key=lambda row:int(row["Index"]))
        xyz = np.array([[e[a+" Coord [µm]"] for a in "XYZ"] for e in ev])
        assert len(xyz) == f.sizes["Z"] and np.ptp(xyz[:,:2], axis=0).max() < 1
        order = np.argsort(xyz[:,2])
        z = xyz[order,2]
        assert np.allclose(np.diff(z), dz, atol=.21)
        assert abs(z[0]-2018.5) < .3 and abs(z[-1]-2078.5)<.3
        ceiling = 2**f.attributes.bitsPerComponentSignificant-1
        assert ceiling>0
        for band in bands:
            idx = names.index(band)
            raw, tile_curves, saturated, p99 = [], [], [], []
            for n in order:
                components = np.squeeze(f.read_frame(int(n)))
                image = components if components.ndim==2 and len(names)==1 else components[idx]
                assert image.shape == (512,512)
                raw.append(image.mean())
                p99.append(np.percentile(image,99))
                saturated.append(int(np.count_nonzero(image==ceiling)))
                tile_curves.append(image.reshape(8,64,8,64).mean(axis=(1,3)).ravel())
            raw, p99, patches = np.array(raw), np.array(p99), np.array(tile_curves)
            rank = np.argsort(patches.mean(axis=0))
            dim = patches[:,rank[:16]].mean(axis=1)
            bright = patches[:,rank[-16:]].mean(axis=1)
            net = bright-dim
            peaks = np.argmax(patches[:,rank[-16:]],axis=0)
            net_peaks=np.argmax(patches[:,rank[-16:]]-dim[:,None],axis=0)
            summaries={}
            for key,curve in dict(raw_field_mean=raw,raw_pixel_p99=p99,
                                  bright_patch_mean=bright,dim_patch_mean=dim,
                                  bright_minus_dim=net).items():
                summaries[key]=summarize_curve(z,curve)
            for i, stage_z in enumerate(z):
                out.append(dict(band=band, stage_z_um=round(stage_z,3),
                                raw_field_mean=raw[i],raw_pixel_p99=p99[i],
                                bright_patch_mean=bright[i], dim_patch_mean=dim[i],
                                bright_minus_dim=net[i], pixels_at_ceiling=saturated[i],
                                **{f"raw_tile_{j+1}":v for j,v in enumerate(patches[i])}))
            by_band[band] = dict(curves=summaries,peak_bright_patches_z_um=z[peaks].tolist(),
                                 peak_background_subtracted_bright_patches_z_um=z[net_peaks].tolist(),
                                 bright_tiles_one_based=(rank[-16:]+1).tolist(),
                                 dim_tiles_one_based=(rank[:16]+1).tolist(),raw_detector_ceiling=ceiling,
                                 saturated_pixels_all_planes=sum(saturated),
                                 saturation_fraction_all_planes=sum(saturated)/(len(z)*512**2),
                                 max_plane_saturation_fraction=max(saturated)/512**2,
                                 settings_in_plane_events={s: sorted({float(e[band+" - "+s]) for e in ev})
                                           for s in ["Gain [%]","Laser Power [%]"]
                                           if all(band+" - "+s in e for e in ev)})
    dest.mkdir(exist_ok=True, parents=True)
    with (dest/"field-and-patches.csv").open("w",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=list(out[0]))
        writer.writeheader()
        writer.writerows(out)
    report=dict(source=str(path.resolve()),plane_count=len(z),stage_z_range_um=z[[0,-1]].tolist(),
                stage_xy_um=np.median(xyz[:,:2],axis=0).tolist(),
                method="Equal 8 x 8 grid of 64 x 64 native pixels. Bright and dim groups are separately fixed for each channel as the 16 tiles with highest and lowest Z-averaged raw means, respectively. Local contrasts use the mean of the dim group at each plane. Patches use one-based indices in row-major order. Endpoints are percentages of each curve's measured peak. All source planes and pixels included.",bands=by_band)
    (dest/"field-and-patches.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps({k:v["curves"] for k,v in by_band.items()}))


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source",type=Path)
    p.add_argument("--out",type=Path,required=True)
    a=p.parse_args()
    run(a.source,a.out)
