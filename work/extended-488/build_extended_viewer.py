"""Build a self-contained offline viewer from one 488 nm ND2 and its per-plane QC."""
import argparse
import base64
import csv
import gzip
from html import escape
from io import BytesIO
import json
import math
import os
from pathlib import Path
import re
from urllib.parse import quote

import nd2
import numpy as np
from PIL import Image


def b64(raw):
    return base64.b64encode(raw).decode("ascii")


def png(array):
    encoded = BytesIO()
    Image.fromarray(array).save(encoded, "PNG")
    return "data:image/png;base64," + b64(encoded.getvalue())


def link(path, dest):
    return escape(quote(Path(os.path.relpath(path.resolve(), dest.parent.resolve())).as_posix(), safe="/"), quote=True)


def display(image, black, white):
    scaled = np.clip((image.astype(float) - black) / (white - black), 0, 1)
    return np.rint(255 * scaled ** (1 / 1.4)).astype("uint8")


def number(value):
    n = float(value)
    if not math.isfinite(n):
        raise ValueError("Unavailable numerical fluorescence measurement")
    return n


def scientific_data(path, csv_path):
    with csv_path.open(encoding="utf-8-sig", newline="") as src:
        rows = list(csv.DictReader(src))
    if len(rows) < 3:
        raise ValueError("At least three measured planes required")
    summary_path = csv_path.with_name("extended-488-summary.json")
    summary = json.loads(summary_path.read_text(encoding="utf-8-sig")) if summary_path.is_file() else {}
    planes, raw = [], []
    with nd2.ND2File(path) as f:
        channels = f.metadata.channels
        candidates = [i for i, c in enumerate(channels) if c.channel.excitationLambdaNm == 488
                      and "transmitDetector" not in c.microscope.modalityFlags]
        if len(candidates) != 1:
            raise ValueError("An unambiguous native 488 nm fluorescence channel is required")
        ci = candidates[0]
        detector_modes = set(re.findall(r"Detector mode:\s*([^\r\n]+)", f.text_info.get("capturing", "")))
        detector = "NSPARC" if detector_modes == {"NSPARC"} else "AX" if (
            detector_modes == {"Multi-Channel"} or "gaasp" in channels[ci].microscope.modalityFlags) else None
        if not detector or summary.get("detector", detector) != detector:
            raise ValueError("Detector mismatch between ND2 and QC")
        native = {int(e["Index"]): e for e in f.events() if "Index" in e}
        seen = set()
        for rank, row in enumerate(rows, 1):
            idx = int(row["native_frame_index"])
            z = number(row["ti2_z_um"])
            ev = native[idx]
            if idx in seen or int(row["plane_in_increasing_z"]) != rank or (planes and z <= planes[-1]["z"]):
                raise ValueError("Duplicated or disordered QC planes")
            seen.add(idx)
            for axis, field in (("X", "stage_x_um"), ("Y", "stage_y_um"), ("Z", "ti2_z_um")):
                if abs(number(ev[axis + " Coord [µm]"]) - number(row[field])) > .011:
                    raise ValueError(f"ND2 and QC disagree on plane {rank} {axis}")
            block = f.read_frame(idx)
            image = block if block.ndim == 2 and len(channels) == 1 else block[ci]
            if image.dtype != np.uint16 or image.shape != (512, 512) or int(image.max()) > 4095:
                raise ValueError("Unexpected image dimensions or detector encoding")
            ink = number(row["ink_counts"])
            reference = number(row["reference_counts"])
            net = number(row["net_counts"])
            if max(abs(image[128:384,208:304].mean() - ink), abs(image[128:384,32:128].mean() - reference),
                   abs(ink - reference - net)) > 1e-5:
                raise ValueError(f"Native image and trace disagree at plane {rank}")
            compatible = row["compatible_with_reference"].lower()
            if compatible not in ("true", "false"):
                raise ValueError("Invalid per-plane background flag")
            planes.append(dict(z=z, ink=ink, ref=reference, net=net,
                               compatible=compatible == "true", frame=idx))
            raw.append(image.astype("<u2", copy=True))
        if len(rows) != f.sizes.get("Z", 1):
            raise ValueError("QC does not cover every native Z plane")
        pixel_um = f.voxel_size().x
        objective = channels[ci].microscope.objectiveMagnification
        channel = channels[ci].channel.name
    return planes, raw, detector, channel, pixel_um, objective, summary


def trace(planes, peak):
    left, top, width, height = 64, 15, 608, 139
    zs = [r["z"] for r in planes]
    vals = [r["net"] for r in planes]
    rough = (max(vals + [0]) - min(vals + [0])) / 4 or 1
    power = 10 ** math.floor(math.log10(rough))
    tick = min(k for k in (1, 2, 2.5, 5, 10) if k * power >= rough) * power
    ymin = math.floor(min(vals + [0]) / tick) * tick
    ymax = max(ymin + tick, math.ceil(max(vals + [0]) / tick) * tick)
    sx = lambda v: left + (v - zs[0]) / (zs[-1] - zs[0]) * width
    sy = lambda v: top + (ymax - v) / (ymax - ymin) * height
    out = []
    for k in range(round((ymax - ymin) / tick) + 1):
        v = ymin + k * tick
        y = sy(v)
        out.append(f'<line x1="{left}" x2="{left+width}" y1="{y:.2f}" y2="{y:.2f}" class="grid"/>'
                   f'<text x="{left-9}" y="{y+4:.2f}" text-anchor="end">{v:g}</text>')
    for k in range(5):
        z = zs[0] + (zs[-1] - zs[0]) * k / 4
        x = sx(z)
        out.append(f'<text x="{x:.2f}" y="172" text-anchor="middle">{z:.1f}</text>')
    coords = [(round(sx(r["z"]), 2), round(sy(r["net"]), 2)) for r in planes]
    points = " ".join(f"{x},{y}" for x, y in coords)
    out.append(f'<polyline points="{points}" fill="none" stroke="#096b66" stroke-width="2"/>')
    for x, y in coords:
        out.append(f'<circle cx="{x}" cy="{y}" r="1.9" fill="#096b66"/>')
    px, py = coords[peak]
    out.append(f'<line id="cursor" x1="{px}" x2="{px}" y1="{top}" y2="{top+height}" stroke="#ad6c28" stroke-dasharray="4 3"/>'
               f'<circle id="cursor-dot" cx="{px}" cy="{py}" r="5" fill="#ad6c28" stroke="white" stroke-width="2"/>')
    return "".join(out), coords


def result_text(summary):
    parts = []
    reference = summary.get("peak_reference")
    if reference:
        parts.append(f'<p>The near-focus stack peaked at {reference["peak_z_um"]:.2f} µm '
                     f'({reference["peak_net_counts"]:.1f} counts above reference). This scan samples its {reference["measured_side"]}-Z tail.</p>')
    for key, name in (("lower", "Lower Z"), ("upper", "Higher Z")):
        if key not in summary or (reference and key != reference["measured_side"]):
            continue
        run = summary[key]["background_run"]
        if run:
            r = run["three_z_um"]
            sentence = f"{name}: three consecutive planes matched the off-ink reference starting at {r[0]:.2f} µm."
            if run.get("any_farther_plane_above_rule"):
                sentence += " Signal exceeded the criterion again farther out."
        else:
            sentence = f"{name}: the scan did not show three consecutive planes matching the off-ink reference."
        parts.append("<p>" + escape(sentence) + "</p>")
    fwhm = summary.get("apparent_fwhm_um")
    if fwhm is not None:
        parts.append(f"<p>Apparent full width at half maximum of the ink fluorescence: <strong>{fwhm:.1f} µm</strong>.</p>")
    return "".join(parts)


def sibling_links(source, output):
    items = []
    for p in sorted(source.parent.parent.glob("P3-488-Z*/extended-488-summary.json")):
        if p.parent.resolve() == source.parent.resolve():
            continue
        summary = json.loads(p.read_text(encoding="utf8"))
        dest = p.parent / "extended-488-viewer.html"
        items.append(f'<a href="{link(dest, output)}">{summary["z_low_um"]:.0f}–{summary["z_high_um"]:.0f} µm '
                     f'({summary["plane_count"]} planes)</a>')
    return '<p class="sources">Other Point 3 stacks · ' + ' '.join(items) + '</p>' if items else ''


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("nd2", type=Path)
    ap.add_argument("--csv", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()
    planes, raw, detector, channel, pixel, objective, summary = scientific_data(args.nd2, args.csv)
    peak = int(np.argmax([p["net"] for p in planes]))
    black, white = (0, 912) if detector == "NSPARC" else (50, 1825)
    diagram, coords = trace(planes, peak)
    data = dict(planes=planes, xy=coords, peak=peak, black=black, white=white,
                width=raw[0].shape[1], height=raw[0].shape[0], pixel_um=pixel)
    width_um = raw[0].shape[1] * pixel
    depth_um = planes[-1]["z"] - planes[0]["z"]
    similar = []
    peak_label = "Brightest in this scan" if summary.get("peak_reference") else "Fluorescence peak"
    for caption, i in (("Lowest Z", 0), (peak_label, peak), ("Highest Z", len(planes)-1)):
        grey = display(raw[i], black, white)
        thumbnail = png(np.asarray(Image.fromarray(grey).resize((256, 256), Image.Resampling.BOX)))
        similar.append(f'<button class="card" data-plane="{i}" type="button"><img src="{thumbnail}" '
                       f'alt="{caption}, plane {i+1}"><span>{caption}</span><small>Plane {i+1} · {planes[i]["z"]:.2f} µm</small></button>')
    template = Path(__file__).with_name("extended_viewer_template.html").read_text(encoding="utf8")
    values = dict(DETECTOR=detector, CHANNEL=escape(channel), COUNT=str(len(planes)), MAX=str(len(planes)-1),
                  PIXEL=f"{pixel:.3f}", OBJECTIVE=f"{objective:g}", BLACK=str(black), WHITE=str(white),
                  INDEX=str(peak), PLANE=str(peak+1), Z=f'{planes[peak]["z"]:.2f}',
                  FIELD=f"{width_um:,.0f}", DEPTH=f"{depth_um:.1f}",
                  PEAK_IMAGE=png(display(raw[peak], black, white)), TRACE=diagram,
                  CARDS="".join(similar), RESULTS=result_text(summary), DATA=json.dumps(data, separators=(",",":"), allow_nan=False),
                  ND2=link(args.nd2, args.output), CSV=link(args.csv, args.output),
                  SIBLINGS=sibling_links(args.csv, args.output),
                  VOLUME_JS=Path(__file__).with_name("extended_volume.js").read_text(encoding="utf8"))
    before, after = template.split("@@RAW_PLANES@@")
    substitute = lambda chunk: re.sub(r"@@([A-Z0-9_]+)@@", lambda m: values[m[1]], chunk)
    args.output.parent.mkdir(exist_ok=True, parents=True)
    temp = args.output.with_suffix(".partial.html")
    with temp.open("w", encoding="utf8", newline="\n") as dest:
        dest.write(substitute(before))
        for i, array in enumerate(raw):
            payload = b64(gzip.compress(array.tobytes(), compresslevel=4, mtime=0))
            dest.write(f'<script type="application/octet-stream" id="plane-{i}">{payload}</script>\n')
        projected = np.empty((len(raw), raw[0].shape[0]//2, raw[0].shape[1]//2), dtype=np.uint8)
        for i, array in enumerate(raw):
            averages = array.reshape(projected.shape[1], 2, projected.shape[2], 2).mean(axis=(1, 3))
            projected[i] = display(averages, black, white)
        volume = b64(gzip.compress(projected.tobytes(), compresslevel=4, mtime=0))
        dest.write(f'<script type="application/octet-stream" id="volume-data">{volume}</script>\n')
        dest.write(substitute(after))
    temp.replace(args.output)
    print(f"{args.output} ({len(planes)} planes, {args.output.stat().st_size/1048576:.1f} MiB)")


if __name__ == "__main__":
    main()
