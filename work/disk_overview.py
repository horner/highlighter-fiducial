from pathlib import Path
import struct
import xml.etree.ElementTree as ET

import cv2
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import nd2
import numpy as np
from matplotlib.patches import Circle


src = Path(r"D:\dougfeducials")
rows = []
for entry in ET.parse(src / "multipoints.xml").getroot().find("no_name"):
    if entry.tag.startswith("Point") and entry.find("bChecked").get("value") == "true":
        rows.append([float(entry.find(name).get("value")) for name in ("dXPosition", "dYPosition", "dZPosition")])
points = np.array(rows)
labels = ["BIC green", "BIC yellow", "Graffiti yellow", "Graffiti green", "Sharpie green"]
assert len(labels) == len(points)
with nd2.ND2File(src / "scan3-ho_0002.nd2") as f:
    channel = f.frame_metadata(0).channels[0]
    scale = channel.volume.axesCalibration[0]
    raw = f.unstructured_metadata()["ImageMetadataSeqLV|0"]["SLxPictureMetadata"]
    settings = raw["PicturePlanes"]["SampleSetting"]["0"]
    orient = settings["DeviceSetting"]
    flip = np.diag([orient["XOrientation0"], orient["YOrientation0"]])
    mat = np.array(struct.unpack("<4d", bytes(settings["CameraToStage"]["Data"]))).reshape(2,2)
    width, height = f.sizes["X"], f.sizes["Y"]
    center = np.array(channel.position.stagePositionUm[:2])
    img = cv2.resize(f.asarray(), (1500, round(1500*height/width)), interpolation=cv2.INTER_AREA)
    image_xy = np.array([width/2,height/2]) + np.linalg.solve(scale * flip @ mat, (points[:,:2] - center).T).T
    shrink = 1500 / width
    xy = image_xy * shrink

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "svg.fonttype": "none"})
fig = plt.figure(figsize=(13.3, 9), facecolor="white")
fig.text(.036,.933,"Hydroxyapatite disk",fontsize=23,weight="bold",color="#142a36")
fig.text(.036,.897,"Brightfield overview and five saved ND acquisition positions",fontsize=13,color="#475d64")
ax = fig.add_axes([.035,.10,.59,.755])
ax.imshow(cv2.cvtColor(img, cv2.COLOR_BGR2RGB))
ax.set_axis_off()
for i,(x,y) in enumerate(xy,1):
    ax.add_patch(Circle((x,y),20,fc="none",ec="black",lw=3))
    ax.add_patch(Circle((x,y),20,fc="none",ec="#fff",lw=1.25))
    ax.annotate(str(i),(x,y),xytext=(13,-13),textcoords="offset points",color="white",weight="bold",fontsize=11,
                bbox={"boxstyle":"circle,pad=.22","facecolor":"#164957","edgecolor":"white","linewidth":.8})
bar_x = 48
ax.plot([bar_x,bar_x+1000/scale*shrink],[img.shape[0]-55]*2,color="white",lw=3,solid_capstyle="butt")
ax.text(bar_x,img.shape[0]-82,"1 mm",color="white",fontsize=10)
axr=fig.add_axes([.65,.11,.32,.71]);axr.set_axis_off()
axr.text(0,.99,"Saved points",weight="bold",fontsize=16,color="#142a36",transform=axr.transAxes)
axr.text(0,.935,"Stage X, Y in millimeters",color="#5a6970",fontsize=11,transform=axr.transAxes)
for i, (p, label) in enumerate(zip(points,labels), 1):
    y=.835-(i-1)*.142
    axr.text(.04,y,str(i),fontsize=11,weight="bold",ha="center",va="center",color="white",
             bbox={"boxstyle":"circle,pad=.33","facecolor":"#164957","edgecolor":"none"},transform=axr.transAxes)
    axr.text(.12,y+.004,label,weight="bold",color="#142a36",va="center",transform=axr.transAxes,fontsize=14)
    axr.text(.12,y-.05,f"{p[0]/1000:.3f},  {p[1]/1000:.3f}",color="#536970",fontsize=11,transform=axr.transAxes)
axr.text(0,.027,"Nikon DS-Fi3  ·  4×  ·  1.093 µm/pixel",color="#536970",fontsize=10.5,transform=axr.transAxes)
fig.text(.036,.048,"Circles mark approximate locations projected from the saved stage coordinates. Tile brightness varies across the original mosaic.",color="#475d64",fontsize=10)
fig.savefig(Path("outputs")/"Disk-overview.png",dpi=160)
print(np.round(image_xy))
