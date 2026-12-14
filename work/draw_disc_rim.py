"""Stage-register the Fi3 mosaic and the 4× transmitted-detector field near the left rim."""
from pathlib import Path
import csv

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import nd2
import numpy as np
from scipy.ndimage import gaussian_filter


ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "outputs"
AUDIT = ROOT / "work" / "rim-audit"
AUDIT.mkdir(exist_ok=True)


def geometry(file, index):
    channel = file.frame_metadata(index).channels[0]
    center = np.asarray(channel.position.stagePositionUm[:2])
    sample = file.unstructured_metadata()["ImageMetadataSeqLV|0"]["SLxPictureMetadata"]["PicturePlanes"]["SampleSetting"]["0"]
    device = sample["DeviceSetting"]
    orientation = np.diag([device["XOrientation0"], device["YOrientation0"]])
    matrix = orientation @ np.asarray(channel.volume.cameraTransformationMatrix).reshape(2, 2)
    return center, matrix * file.voxel_size().x


with nd2.ND2File(OUT / "AX_surface_stack.nd2") as file:
    ids = [i for i, index in enumerate(file.loop_indices) if index["P"] == 3]
    seq = ids[1]
    assert file.loop_indices[seq]["Z"] == 1
    chan = [c.channel.name for c in file.metadata.channels].index("TD")
    counts = file.read_frame(seq)[chan].copy()
    scale = file.voxel_size().x
    center, matrix = geometry(file, seq)
    events = file.events(orient="records")
    zkey = next(k for k in events[seq] if k.startswith("Ti2 ZDrive"))
    recorded_z = [events[i][zkey] for i in ids]
    shape = np.array(counts.shape[::-1])

with nd2.ND2File(r"D:\dougfeducials\scan3-ho_0002.nd2") as file:
    w, h = file.sizes["X"], file.sizes["Y"]
    overview_center, overview_matrix = geometry(file, 0)
    raw = cv2.resize(file.asarray(), (2650, 2622), interpolation=cv2.INTER_AREA)

grid = np.indices(counts.shape)[::-1].reshape(2, -1).T
stage = (grid - shape / 2 + 0.5) @ matrix.T + center
coords = np.linalg.solve(overview_matrix, (stage - overview_center).T).T + [w / 2, h / 2]
coords = coords * [raw.shape[1] / w, raw.shape[0] / h] - 0.5
mx, my = coords.T.reshape(2, *counts.shape).astype("f4")
sampled = cv2.remap(raw, mx, my, cv2.INTER_LINEAR)
color = cv2.cvtColor(sampled, cv2.COLOR_BGR2RGB)

# Compare lateral gradient maxima within a 36-pixel band around the lower visible arc.
# The search band leaves the bright adjacent strip out of the measurement.
bf_grad = gaussian_filter(color.mean(2), (4, 2), order=(0, 1))
td_grad = gaussian_filter(counts.astype(float), (4, 2), order=(0, 1))
records = []
for y in range(342, 483, 10):
    prior = 68 + 0.0019 * (y - 330) ** 2
    lo, hi = max(10, int(prior - 18)), min(135, int(prior + 18))
    bf_x = lo + np.argmax(-bf_grad[y, lo:hi])
    td_x = lo + np.argmax(td_grad[y, lo:hi])
    records.append([y, bf_x, td_x, td_x - bf_x])
with (AUDIT / "4x-P4-checked-rim.csv").open("w", newline="") as fp:
    writer = csv.writer(fp)
    writer.writerow(["row", "registered_fi3_rim_x", "ax_td_rim_x", "difference_pixels"])
    writer.writerows(records)
print("Offsets in 4x AX pixels", [r[3] for r in records], "Z", recorded_z)

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11})
fig = plt.figure(figsize=(11, 7.45), facecolor="#ffffff")
fig.text(.065, .947, "Where the disc ends", weight="bold", fontsize=23, color="#173336")
fig.text(.065, .903, "Point 4 · Graffiti green · 4× objective · same 4.44 mm field in both images", fontsize=12, color="#455c5d")
fig.text(.065, .835, "Brightfield overview crop", fontsize=15, weight="bold", color="#173336")
fig.text(.525, .835, "AX transmitted-light plane", fontsize=15, weight="bold", color="#173336")
ax_bf = fig.add_axes([.065, .163, .422, .635])
ax_td = fig.add_axes([.525, .163, .422, .635])
ax_bf.imshow(color, interpolation="nearest")
ax_td.imshow(counts, cmap="gray", vmin=65, vmax=160, interpolation="nearest")
for ax in (ax_bf, ax_td):
    ax.axis("off")
    ax.set_xlim(-.5, 511.5)
    ax.set_ylim(511.5, -.5)
    ax.annotate("Rim", xy=(88, 432), xytext=(142, 404), va="center", ha="left",
                color="white", fontsize=11, weight="bold",
                bbox=dict(boxstyle="round,pad=.20", fc="#0d4a50", ec="white", lw=.75),
                arrowprops=dict(arrowstyle="-|>", color="#61f6ed", lw=2.2, shrinkA=2, shrinkB=1))
    ax.plot([478 - 1000 / scale, 478], [477, 477], color="black", lw=5, solid_capstyle="butt")
    ax.plot([478 - 1000 / scale, 478], [477, 477], color="white", lw=3, solid_capstyle="butt")
    ax.text(478, 467, "1 mm", color="white", weight="bold", fontsize=10, ha="right",
            bbox=dict(facecolor="#172424", edgecolor="none", pad=1.4, alpha=.85))
fig.text(.065, .117, "The arrows mark the same curved boundary between the disc and its surroundings.", fontsize=12,
         color="#163737", weight="bold")
fig.text(.065, .075, "The AX image shows plane 2 of 3. The 16 µm scan establishes the lateral edge location only.",
         fontsize=11, color="#455c5d")
fig.savefig(OUT / "Surface-series" / "Disc-rim-4x.png", dpi=150)
