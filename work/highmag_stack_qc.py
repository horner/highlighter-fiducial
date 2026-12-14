"""Read a finished NIS-Elements stack. Writes per-plane and per-point QC CSVs."""
import argparse
import csv
from collections import defaultdict
from pathlib import Path

import cv2
import nd2
import numpy as np


def sharpness(image):
    """Gradient energy of smoothed, square-root intensity, within central 80%."""
    height, width = image.shape
    y0, x0 = height // 10, width // 10
    region = image[y0:height-y0, x0:width-x0].astype(np.float32)
    smooth = cv2.GaussianBlur(np.sqrt(np.maximum(region, 0) + 0.375), (0, 0), 1.5)
    dx = cv2.Sobel(smooth, cv2.CV_32F, 1, 0, ksize=3)
    dy = cv2.Sobel(smooth, cv2.CV_32F, 0, 1, ksize=3)
    return float(np.mean(dx*dx + dy*dy))


def read_stack(path):
    rows = []
    with nd2.ND2File(path) as f:
        sizes = f.sizes
        if sizes.get("T", 1) != 1 or sizes.get("S", 1) != 1:
            raise ValueError(f"Expected grayscale channels and one timepoint: {sizes}")
        event = {e["Index"]: e for e in f.events() if "Index" in e}
        for seq, idx in enumerate(f.loop_indices):
            frame = f.read_frame(seq)
            if frame.ndim == 2:
                frame = frame[None, ...]
            channels = f.frame_metadata(seq).channels
            if frame.shape != (len(channels), sizes["Y"], sizes["X"]):
                raise ValueError(f"Unexpected frame shape {frame.shape} at {seq}")
            for raw, ch in zip(frame, channels):
                e = event.get(seq, {})
                xyz = ch.position.stagePositionUm
                bits = ch.volume.bitsPerComponentSignificant
                cap = (1 << bits) - 1 if bits and np.issubdtype(raw.dtype,np.unsignedinteger) else None
                maximum = int(raw.max())
                clip = float(100*np.mean(raw == cap)) if cap and maximum <= cap else None
                rows.append(dict(
                    source=path.name, point=idx.get("P", 0)+1, position_name=ch.position.name,
                    z_index=idx.get("Z", 0)+1, planes=sizes.get("Z", 1),
                    channel=ch.channel.name, excitation_nm=ch.channel.excitationLambdaNm,
                    objective=ch.microscope.objectiveName, objective_mag=ch.microscope.objectiveMagnification,
                    na=ch.microscope.objectiveNumericalAperture, zoom=ch.microscope.zoomMagnification,
                    width_px=sizes["X"], height_px=sizes["Y"],
                    um_per_px=ch.volume.axesCalibration[0] if ch.volume.axesCalibrated[0] else None,
                    x_um=e.get("X Coord [µm]",xyz.x), y_um=e.get("Y Coord [µm]",xyz.y),
                    z_um=e.get("Z Coord [µm]",xyz.z), z_series_um=e.get("Z-Series"),
                    laser_pct=e.get(ch.channel.name + " - Laser Power [%]"),
                    gain_pct=e.get(ch.channel.name + " - Gain [%]"), bits=bits,
                    max_raw=maximum, raw_median=float(np.median(raw)), raw_p99=float(np.percentile(raw,99)),
                    ceiling_clip_pct=clip, zero_pct=float(100*np.mean(raw == 0)), focus_energy=sharpness(raw)
                ))
        expected=sizes.get("P",1)*sizes.get("Z",1)*sizes.get("C",1)
        if len(rows) != expected:
            raise ValueError(f"Expected {expected} point/plane/channel rows, read {len(rows)}")
    return rows


def summarize(rows):
    profiles=defaultdict(list)
    for row in rows:
        profiles[row["point"], row["channel"]].append(row)
    for (point,channel),planes in profiles.items():
        planes.sort(key=lambda p:p["z_index"])
        if [p["z_index"] for p in planes] != list(range(1,planes[0]["planes"]+1)):
            raise ValueError(f"Incomplete Z series at {point} {channel}")
        energy=np.array([p["focus_energy"] for p in planes])
        i=int(np.argmax(energy))
        peak=planes[i]
        z = [p["z_um"] for p in planes]
        clips = [p["ceiling_clip_pct"] for p in planes]
        ratio = max(energy[0],energy[-1])/energy[i] if energy[i] > 0 else None
        if len(planes)<3:
            location = "too few planes"
        elif energy.min()==energy.max():
            location = "flat profile"
        elif i in (0,len(planes)-1):
            location = "peak at stack end"
        else:
            location = "interior peak"
        yield dict(source=peak["source"],point=point,name=peak["position_name"],channel=channel,
              nm=peak["excitation_nm"],mag=peak["objective_mag"],z_count=len(planes),
              x_um=peak["x_um"],y_um=peak["y_um"],z_first_um=z[0],z_last_um=z[-1],
              z_step_median_um=float(np.median(np.abs(np.diff(z)))) if len(z)>1 and all(v is not None for v in z) else None,
              focus_peak_plane=peak["z_index"],focus_peak_z_um=peak["z_um"],peak_location=location,
              stronger_end_to_peak_energy_ratio=ratio,
              max_ceiling_clip_pct=max(clips) if all(v is not None for v in clips) else None)


def write_csv(rows,path):
    with path.open("w",newline="",encoding="utf-8-sig") as stream:
        w=csv.DictWriter(stream,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def main():
    arg=argparse.ArgumentParser(description=__doc__)
    arg.add_argument("files",nargs="+",type=Path)
    arg.add_argument("--out",type=Path,required=True)
    args=arg.parse_args()
    args.out.mkdir(exist_ok=True,parents=True)
    for path in args.files:
        rows=read_stack(path)
        summary=list(summarize(rows))
        write_csv(rows,args.out/(path.stem+"-planes.csv"))
        write_csv(summary,args.out/(path.stem+"-focus.csv"))
        print(path.name, "objective", rows[0]["objective_mag"], "x; planes per channel",rows[0]["planes"])
        print("488 nm focus peaks (P, one-based plane, position of peak, stronger end / peak energy):")
        for r in summary:
            if r["nm"] and abs(r["nm"]-488)<2:
                ratio=r["stronger_end_to_peak_energy_ratio"]
                print(r["point"],r["focus_peak_plane"],r["peak_location"],round(ratio,3) if ratio is not None else None)


if __name__=="__main__":
    main()
