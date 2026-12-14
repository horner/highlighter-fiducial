"""Offline fixed-field QC of a Nikon Fi3 brightfield or single-band AX Z series."""
import argparse
import csv
import json
from pathlib import Path

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import Normalize
from matplotlib.patches import Rectangle
import nd2
import numpy as np
from scipy.signal import find_peaks


def inspect_tile(curve, z, floor):
    best = int(np.argmax(curve))
    peak = float(curve[best])
    if peak <= floor or np.ptp(curve) <= 1e-9:
        return best, "low signal"
    if best in (0, len(z) - 1):
        return best, "boundary"
    # Require both endpoints to fall at least 15% and the interior rise to exceed
    # three robust noise estimates from the curve's second differences.
    diff2 = np.diff(curve, n=2)
    noise = 1.4826 * np.median(abs(diff2 - np.median(diff2))) / np.sqrt(6)
    prominence = max(0.15 * peak, 3 * noise, 1e-9)
    if peak - max(curve[0], curve[-1]) < prominence:
        return best, "unbracketed"
    peaks, _ = find_peaks(curve, prominence=prominence)
    if sum(curve[peaks] >= 0.85 * peak) > 1:
        return best, "multiple peaks"
    return best, "bracketed"


def write_csv(path, rows):
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows(rows)


def sample(path, position, objective, grid, band):
    thumbs, raw, tiles, native, xyz, settings = [], [], [], [], [], []
    with nd2.ND2File(path) as f:
        info = f.metadata.channels
        camera = "ds-fi3" in f.text_info.get("capturing", "").lower()
        if f.sizes.get("S", 1) == 3 and not camera:
            raise ValueError("RGB image with unverified Fi3 camera metadata")
        if camera:
            if len(info) != 1 or band:
                raise ValueError("Fi3 brightfield requires one native camera channel")
            ci = 0
        else:
            ids = [i for i, ch in enumerate(info)
                   if "transmitDetector" not in ch.microscope.modalityFlags
                   and (not band or band.lower() == ch.channel.name.lower())]
            if len(ids) != 1:
                raise ValueError("Select one native fluorescence band by name with --band")
            ci = ids[0]
        ch = info[ci]
        mag = float(ch.microscope.objectiveMagnification or 0)
        if abs(mag - objective) > 0.1:
            raise ValueError(f"Native objective {mag:g}× differs from requested {objective:g}×")
        if f.sizes.get("T", 1) != 1 or not 1 <= position <= f.sizes.get("P", 1):
            raise ValueError("Expected one timepoint and a valid native point index")
        source_xy = (f.sizes["Y"], f.sizes["X"])
        if min(source_xy) < 16 * grid:
            raise ValueError("Tiles must each contain at least 16×16 native pixels")
        y, x = [np.linspace(0, n, grid + 1).astype(int) for n in source_xy]
        box = [(int(y[i]), int(y[i+1]), int(x[j]), int(x[j+1]))
               for i in range(grid) for j in range(grid)]
        events = {int(e["Index"]): e for e in f.events() if str(e.get("Index", "")).isdigit()}
        pxy = f.voxel_size()
        bits = int(f.attributes.bitsPerComponentSignificant)
        rec = dict(source=str(path.resolve()), detector="Fi3" if camera else "Nikon fluorescence",
                   channel=ch.channel.name, bit_depth=bits, objective_x=mag,
                   image_native_yx=source_xy, pixel_xy_um=[pxy.x, pxy.y], point_index=position,
                   na=ch.microscope.objectiveNumericalAperture)
        for i, loop in enumerate(f.loop_indices):
            if loop.get("P", 0) != position - 1:
                continue
            ev = events[i]
            xyz.append([float(ev[a + " Coord [µm]"]) for a in "XYZ"])
            native.append(i)
            settings.append({k: v for k, v in ev.items()
                             if any(s in k for s in ("Exposure Time", "Gain [%]", "Laser Power [%]"))})
            frame = np.squeeze(f.read_frame(i))
            if camera:
                mono = frame[..., 1] if frame.ndim == 3 and frame.shape[-1] == 3 else frame
            else:
                mono = frame[ci] if frame.ndim == 3 and frame.shape[0] == len(info) else frame
            if mono.shape != source_xy:
                raise ValueError(f"Unexpected raw component arrangement {frame.shape}")
            scale = min(1, 720 / max(source_xy))
            small = cv2.resize(mono, (round(source_xy[1]*scale), round(source_xy[0]*scale)),
                               interpolation=cv2.INTER_AREA)
            thumbs.append(small)
            raw.append([float(np.mean(mono)), float(np.mean(mono == 2**bits - 1))])
            scores = []
            for ya, yb, xa, xb in box:
                patch = mono[ya:yb, xa:xb]
                if camera:
                    # The halo preserves native-image gradients at tile borders
                    # without making four full camera-size floating buffers.
                    y0, x0 = max(0, ya-8), max(0, xa-8)
                    padded = mono[y0:yb+8, x0:xb+8].astype(np.float32)
                    smooth = cv2.GaussianBlur(padded, (0, 0), 1.4)
                    gx = cv2.Sobel(smooth, cv2.CV_32F, 1, 0, ksize=3, scale=1/8)
                    gy = cv2.Sobel(smooth, cv2.CV_32F, 0, 1, ksize=3, scale=1/8)
                    grad = (gx*gx + gy*gy)[ya-y0:yb-y0, xa-x0:xb-x0]
                    score = np.mean(grad, dtype=float) / max(float(patch.mean()), 1)**2
                else:
                    score = patch.mean(dtype=float)
                scores.append(score)
            tiles.append(scores)
        if len(native) != f.sizes.get("Z", 1) or len(native) < 3:
            raise ValueError("A complete series of at least three native Z planes is required")
    xyz = np.array(xyz)
    if not np.isfinite(xyz).all() or max(np.ptp(xyz[:, :2], axis=0)) > 1:
        raise ValueError("Incomplete encoder XYZ or >1 µm lateral displacement in the selected field")
    delta = np.diff(xyz[:, 2])
    if not (np.all(delta > 0) or np.all(delta < 0)):
        raise ValueError("Native stage Z is repeated or nonmonotonic")
    rec["varying_capture_settings"] = {k: sorted({str(s.get(k)) for s in settings})
        for k in sorted(set().union(*settings)) if len({str(s.get(k)) for s in settings}) > 1}
    order = np.argsort(xyz[:, 2])
    return (rec, box, *[np.asarray(a)[order] for a in (xyz, native, thumbs, raw, tiles)])


def report(args):
    rec, box, xyz, native, thumbs, raw, values = sample(
        args.source, args.position, args.objective, args.grid, args.band)
    z, camera = xyz[:, 2], rec["detector"] == "Fi3"
    quiet = []
    floor = 0.0
    if not camera:
        # A single fixed set of dim tiles is used across planes. This is a
        # same-field comparison and can include defocused dye or substrate.
        quiet = np.argsort(np.median(values, axis=0))[:max(3, len(box)//4)]
        baseline = np.median(values[:, quiet], axis=1)
        values = values - baseline[:, None]
        floor = max(0.5, 3 * 1.4826 * float(np.median(abs(values[:, quiet]))))
    desc = "Relative squared gradient, Fi3 green" if camera else "Tile mean above fixed local reference (counts)"
    picks = [inspect_tile(v, z, floor) for v in values.T]
    good = [i for i, (_, label) in enumerate(picks) if label == "bracketed"]
    # Select the most prominent fully bracketed tile for a representative view;
    # when none qualifies, show the strongest observed tile, including boundaries.
    representative = max(good or range(len(box)), key=lambda i: float(np.ptp(values[:, i])))
    ip, label = picks[representative]
    planes = []
    for k in range(len(z)):
        row = dict(native_frame=int(native[k]), stage_x_um=xyz[k, 0], stage_y_um=xyz[k, 1],
                   stage_z_um=z[k], field_mean=raw[k, 0], selected_component_ceiling_fraction=raw[k, 1])
        if not camera:
            row["same_field_ref_counts"] = baseline[k]
        row.update({f"tile_{i+1}": s for i, s in enumerate(values[k])})
        planes.append(row)
    tile_rows = []
    for i, ((yp, yq, xp, xq), (k, status)) in enumerate(zip(box, picks)):
        tile_rows.append(dict(tile=i+1, x0=xp, x1_exclusive=xq, y0=yp, y1_exclusive=yq,
                              peak_stage_z_um=z[k], peak_metric=values[k, i], status=status))
    good_z = [float(z[picks[i][0]]) for i in good]
    distribution = {"min": min(good_z), "median": float(np.median(good_z)),
                    "max": max(good_z)} if good_z else None
    rec.update(plane_count=len(z), z_range_um=[z[0], z[-1]], median_step_um=float(np.median(np.diff(z))),
               median_stage_xy_um=np.median(xyz[:, :2], axis=0).tolist(), metric=desc,
               status_counts={s: sum(label==s for _, label in picks) for s in sorted(set(l for _,l in picks))},
               bracketed_peak_stage_z_um=good_z, bracketed_peak_distribution_um=distribution,
               displayed_tile=representative+1, displayed_peak_stage_z_um=float(z[ip]), displayed_status=label,
               reference_tiles=[int(i+1) for i in quiet], fluorescence_min_peak_counts_above_ref=floor if not camera else None,
               interpretation="Tile maxima describe optical features. Assigning a mineral interface requires independent identification of that surface.")
    args.out.mkdir(parents=True, exist_ok=True)
    write_csv(args.out / "planes.csv", planes)
    write_csv(args.out / "tiles.csv", tile_rows)
    (args.out / "summary.json").write_text(json.dumps(rec, indent=2), encoding="utf-8")
    # Every thumbnail uses the same intensity limits. Show the full field and
    # overlay the identical native tile at the low endpoint, selected peak and high endpoint.
    middle = ip
    center_title = f"Tile {representative+1} peak"
    if ip in (0, len(z)-1):
        scaled = values / np.maximum(np.abs(values).max(axis=0), 1e-12)
        middle = 1 + int(np.argmax(np.median(scaled[1:-1], axis=1)))
        center_title = "Interior comparison"
    lo, hi = np.percentile(thumbs[[0, middle, -1]], [0.4, 99.8])
    norm = Normalize(lo, max(lo + 1, hi), clip=True)
    fig, axes = plt.subplots(2, 3, figsize=(12, 6.8), constrained_layout=True)
    yp, yq, xp, xq = box[representative]
    ny, nx = rec["image_native_yx"]
    for ax, k, title in zip(axes[0], [0, middle, len(z)-1], ["Low endpoint", center_title, "High endpoint"]):
        ax.imshow(thumbs[k], cmap="gray", norm=norm, extent=(0,nx,ny,0))
        ax.add_patch(Rectangle((xp, yp), xq-xp, yq-yp, fill=False, ec="#fba733", lw=1.6))
        ax.set_title(f"{title} · {z[k]:.2f} µm")
        ax.axis("off")
    ax=axes[1,0]
    ax.plot(z, values, color="#929eaa", alpha=.28, lw=.8)
    ax.plot(z, values[:, representative], color="#c56e11", lw=2)
    ax.set_xlabel("Measured stage Z (µm)")
    ax.set_ylabel(desc)
    ax.set_title("Fixed-tile profiles")
    ax=axes[1,1]
    mapped=np.array([z[k] if status=="bracketed" else np.nan for k,status in picks]).reshape(args.grid,args.grid)
    heat=ax.imshow(mapped, cmap="viridis", vmin=z[0], vmax=z[-1])
    ax.set_facecolor("#d9dee1")
    ax.set_xticks([]); ax.set_yticks([])
    ax.set_title("Bracketed tile peaks (stage µm)")
    fig.colorbar(heat, ax=ax, shrink=.75)
    ax=axes[1,2]
    ax.axis("off")
    lines = [f"{rec['objective_x']:g}×  ·  {rec['channel']}", f"{len(z)} measured planes", "",
             f"Displayed tile {representative+1}: {label}", f"Stage Z {z[ip]:.2f} µm", ""]
    lines.extend(f"{count} tiles: {s}" for s,count in rec["status_counts"].items())
    if distribution:
        lines.extend(["", f"Bracketed peaks: {min(good_z):.2f}–{max(good_z):.2f} µm"])
    if rec["varying_capture_settings"]:
        lines.append("Capture settings varied during stack")
    ax.text(.03,.95,"\n".join(lines),ha="left",va="top",transform=ax.transAxes)
    fig.savefig(args.out / "focus.png", dpi=150)
    plt.close(fig)
    print(json.dumps({k:rec[k] for k in ("channel","plane_count","z_range_um","status_counts",
                    "displayed_tile","displayed_peak_stage_z_um","displayed_status","varying_capture_settings")}))


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--objective", type=float, default=40)
    p.add_argument("--position", type=int, default=1, help="One-based ND2 point index")
    p.add_argument("--grid", type=int, default=5, choices=range(3,10))
    p.add_argument("--band", help="Exact native fluorescence channel name")
    report(p.parse_args())
