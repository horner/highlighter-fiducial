"""Measure the P3 fluorescence signal in fixed ink and same-plane off-ink strips."""
import csv
from pathlib import Path

import nd2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent / "outputs" / "Surface-series"
RUNS = {
    "Final NSPARC": "Runs/20261212_191602_762289_10x_nsparc/10x_nsparc.nd2",
    "Final AX": "Runs/20261212_192213_249714_10x_ax/10x_ax.nd2",
    "Earlier NSPARC near focus": "Runs/20261212_190354_563385_10x_nsparc_pilot/10x_nsparc_pilot.nd2",
    "Earlier NSPARC high Z": "Runs/20261212_185315_819341_10x_nsparc_pilot/10x_nsparc_pilot.nd2",
    "Earlier NSPARC single high-Z frame": "Recovery-10x/P3-NSPARC-at-recovery-Z.nd2",
    "Earlier AX near focus (higher gain)": "Runs/20261212_190603_133267_10x_ax_pilot/10x_ax_pilot.nd2",
}


def extract(run, path):
    rows = []
    with nd2.ND2File(ROOT / path) as f:
        channel, = [i for i, c in enumerate(f.metadata.channels)
                    if c.channel.excitationLambdaNm == 488 and "transmitDetector" not in c.microscope.modalityFlags]
        assert f.sizes["Y"] == f.sizes["X"] == 512
        assert abs(f.voxel_size().x - 3.43632) < 0.001
        events = {r["Index"]: r for r in f.events() if "Index" in r}
        for i, ix in enumerate(f.loop_indices):
            if "P" in ix and ix["P"] != 2:
                continue
            ev = events[i]
            x,y = ev["X Coord [µm]"], ev["Y Coord [µm]"]
            assert abs(x-5468.9)<1 and abs(y-5014.4)<1
            image = f.read_frame(i)[channel]
            stripe = image[128:384, 208:304]
            off = image[128:384, 32:128]
            block = off.reshape(8,32,3,32).mean(axis=(1,3))
            rows.append(dict(run=run, source_file=path, plane=len(rows)+1, native_frame_index=i,
                             ti2_z_um=round(float(ev["Z Coord [µm]"]),2),
                             ink_mean_counts=float(stripe.mean()), off_ink_mean_counts=float(off.mean()),
                             net_counts=float(stripe.mean()-off.mean()),
                             off_ink_32px_block_p95_counts=float(np.percentile(block,95)),
                             off_ink_32px_block_max_counts=float(block.max()),
                             ink_saturated_fraction=float((stripe==4095).mean()),
                             percent_of_own_final_net_peak=""))
    assert rows and all(a["ti2_z_um"]<b["ti2_z_um"] for a,b in zip(rows,rows[1:]))
    return rows


def half_max(rows):
    z = np.array([r["ti2_z_um"] for r in rows])
    net = np.array([r["net_counts"] for r in rows])
    peak = int(net.argmax())
    h = net[peak]/2
    left = int(np.where(net[:peak] < h)[0][-1])
    right = peak + int(np.where(net[peak:] < h)[0][0])
    def cross(lo,hi):
        return z[lo]+(z[hi]-z[lo])*(h-net[lo])/(net[hi]-net[lo])
    return peak,cross(left,left+1),cross(right-1,right)


def main():
    table = []
    for run,path in RUNS.items():
        rows = extract(run,path)
        if run.startswith("Final "):
            peak,left,right = half_max(rows)
            for row in rows:
                row["percent_of_own_final_net_peak"] = round(100*row["net_counts"]/rows[peak]["net_counts"],3)
            assert all(r["ink_mean_counts"] > r["off_ink_32px_block_max_counts"] for r in rows)
            print(run, "peak plane", peak+1, "half maximum",round(left,2),round(right,2), "width", round(right-left,2))
        for r in rows:
            table.append({k:round(v,6) if isinstance(v,float) else v for k,v in r.items()})
    with (ROOT / "Graffiti-yellow-488nm-axial-profile.csv").open("w",encoding="utf8",newline="") as fp:
        w = csv.DictWriter(fp,fieldnames=list(table[0])); w.writeheader(); w.writerows(table)
    print(len(table),"native frames")


if __name__ == "__main__":
    main()
