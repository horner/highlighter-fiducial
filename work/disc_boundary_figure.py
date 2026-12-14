from pathlib import Path
import json
import struct
import xml.etree.ElementTree as ET

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import PowerNorm
from matplotlib.patches import Polygon
import nd2
import numpy as np
import tifffile
from PIL import Image


root = Path(__file__).resolve().parents[1]
out = root / "outputs" / "Surface-series"
work = root / "work"
meta = json.loads((work / "raw-ink" / "metadata.json").read_text(encoding="utf8"))["series"]["nsparc"]
wide_src = Path(r"D:\dougfeducials\scan3-ho_0002.nd2")
stack_src = out / meta["source"]


def image_to_stage(f):
    setting = f.unstructured_metadata()["ImageMetadataSeqLV|0"]["SLxPictureMetadata"]["PicturePlanes"]["SampleSetting"]["0"]
    orient = setting["DeviceSetting"]
    flip = np.diag([orient["XOrientation0"], orient["YOrientation0"]])
    matrix = np.array(struct.unpack("<4d", bytes(setting["CameraToStage"]["Data"]))).reshape(2, 2)
    return f.voxel_size().x * flip @ matrix


with nd2.ND2File(wide_src) as f:
    wide_mtx = image_to_stage(f)
    wide_center = np.array(f.frame_metadata(0).channels[0].position.stagePositionUm[:2])
    shape = np.array([f.sizes["X"], f.sizes["Y"]])
    wide_um = f.voxel_size().x
    shrink = 1350 / shape[0]
    wide = cv2.cvtColor(cv2.resize(f.asarray(), (1350, round(shape[1]*shrink)), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2RGB)

with nd2.ND2File(stack_src) as f:
    stack_mtx = image_to_stage(f)
    found = next(i for i, index in enumerate(f.loop_indices) if index == {"P": 2, "Z": 6})
    named = f.frame_metadata(found).channels[0].position
    stage = np.array(named.stagePositionUm[:2])
    assert np.max(np.abs(stage-np.array(meta["stageXY"]))) < .05
    halfwidth = np.array([f.sizes["X"], f.sizes["Y"]]) / 2
    unit_square = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]])
    corners = stage + (stack_mtx @ (unit_square * halfwidth).T).T
    poly = (shape / 2 + np.linalg.solve(wide_mtx, (corners - wide_center).T).T) * shrink

with tifffile.TiffFile(out / meta["omeTiff"]) as tiff:
    stack = tiff.asarray()
    px = ET.fromstring(tiff.ome_metadata).find(".//{*}Pixels")
    zs = np.array([float(i.attrib["PositionZ"]) for i in px.findall("{*}Plane")])
    pitch = float(px.attrib["PhysicalSizeX"])
assert stack.shape == (13, 512, 512) and np.allclose(zs, meta["zs"])
z_focus = meta["focusIndex"]
section_row = 256
window = meta["display"]
norm = PowerNorm(1 / window["gamma"], vmin=window["black"], vmax=window["white"], clip=True)

ink, muted, green = "#18353c", "#455b60", "#11685c"
mint = "#55f2dc"
plt.rcParams.update({"font.family":"DejaVu Sans", "text.color":ink, "axes.labelcolor":muted,
                     "xtick.color":muted, "ytick.color":muted, "font.size":10})
fig = plt.figure(figsize=(11.6, 7.4), facecolor="white")
fig.text(.042,.948,"Where the fluorescence stack falls on the disc",fontsize=22,weight="bold",va="top")
fig.text(.043,.89,"Graffiti yellow  ·  Point 3  ·  Hydroxyapatite on glass",fontsize=11.5,color=muted,va="top")
fig.text(.043,.82,"The rim in brightfield",fontsize=14,weight="bold")
fig.text(.564,.82,"The ink inside the field",fontsize=14,weight="bold")
fig.text(.043,.786,"4× stitched overview, viewed from above",fontsize=10,color=muted)
fig.text(.564,.786,"10× NSPARC, 488 nm excitation",fontsize=10,color=muted)

mosaic = fig.add_axes([.042,.162,.463,.607])
mosaic.imshow(wide,interpolation="antialiased",origin="upper",aspect="equal")
mosaic.set_axis_off()
mosaic.add_patch(Polygon(poly,closed=True,fill=False,lw=3.0,ec="#102328"))
mosaic.add_patch(Polygon(poly,closed=True,fill=False,lw=1.65,ec=mint))
axlabel = dict(boxstyle="round,pad=.22",fc="#0a2022",ec="none",alpha=.90)
connector = dict(arrowstyle="-|>",color="white",linewidth=1.2,mutation_scale=9)
mosaic.annotate("P3 stack",xy=poly[1],xytext=(.39*wide.shape[1],.22*wide.shape[0]),
                fontsize=10,ha="center",color="white",bbox=axlabel,arrowprops=connector)
mosaic.annotate("Disc rim",xy=(.920*wide.shape[1],.510*wide.shape[0]),
                xytext=(.776*wide.shape[1],.394*wide.shape[0]),fontsize=10,color="white",
                ha="center",bbox=axlabel,arrowprops=connector)
bar0 = 0.055*wide.shape[1]
bary = .952*wide.shape[0]
mosaic.plot([bar0,bar0+2000/wide_um*shrink],[bary,bary],color="white",lw=2.3,solid_capstyle="butt")
mosaic.text(bar0,bary-20,"2 mm",color="white",fontsize=8)
fig.text(.043,.121,"Outline from stage coordinates and camera calibration.",fontsize=9.5,color=muted)
fig.text(.043,.092,"Straight brightness steps follow the tile grid.",fontsize=9.5,color=muted)

plane = fig.add_axes([.565,.465,.18,.28])
plane.imshow(stack[z_focus],cmap="gray",norm=norm,interpolation="nearest",origin="upper")
plane.set_axis_off()
plane.plot([0,511],[section_row,section_row],color=mint,dashes=(4,3),lw=1.0)
plane.plot([20,20+250/pitch],[482,482],color="white",lw=2,solid_capstyle="butt")
plane.text(20,461,"250 µm",fontsize=7.4,color="white")
fig.text(.765,.664,"Recorded XY plane",fontsize=10.7,weight="bold")
fig.text(.765,.63,f"Plane {z_focus+1} of 13",fontsize=9.6,color=muted)
fig.text(.765,.6,f"Z {zs[z_focus]:,.2f} µm",fontsize=9.6,color=muted)
fig.text(.765,.544,"Dashed line marks",fontsize=9.6,color=muted)
fig.text(.765,.514,"the X–Z section below.",fontsize=9.6,color=muted)

fig.text(.565,.415,"X–Z section through the ink",fontsize=11.5,weight="bold")
fig.text(.565,.383,"One image row per plane, with Z enlarged for visibility",fontsize=9.2,color=muted)
section = fig.add_axes([.607,.182,.347,.173])
x_edges = np.arange(513)*pitch/1000
relative_z = zs - zs[0]
z_edges = np.r_[relative_z[0] - (zs[1]-zs[0])/2,
                (relative_z[1:]+relative_z[:-1])/2, relative_z[-1] + (zs[-1]-zs[-2])/2]
section.pcolormesh(x_edges,z_edges,stack[:,section_row,:],shading="flat",cmap="gray",norm=norm,rasterized=True)
section.set(xlim=(0,x_edges[-1]),ylim=(z_edges[0],z_edges[-1]),xticks=[0,.5,1,1.5],
            yticks=[0,24,48],xlabel="Image X (mm)",ylabel="Relative Z (µm)")
section.tick_params(length=2.5,pad=2.5,labelsize=8.5)
section.set_xlabel("Image X (mm)",fontsize=9,labelpad=3)
section.set_ylabel("Relative Z (µm)",fontsize=9,labelpad=4)
for spine in section.spines.values():
    spine.set_color("#879998")
fig.text(.565,.09,"48.02 µm between the first and last recorded plane.",fontsize=9.5,color=muted)
fig.text(.043,.032,"The overview shows the lateral rim. The 13 fluorescence planes do not identify upper and lower mineral faces.",fontsize=10.8,color=green,weight="bold")
figure = out / "Disc-boundary-evidence.png"
fig.savefig(figure,dpi=165)
plt.close(fig)
with Image.open(figure) as im:
    im.thumbnail((1100,900))
    im.save(work/"disc-boundary-figure-preview.png")
print(figure)
print("P3 corners in full-mosaic fractions",np.round(poly/(shape*shrink),5))
