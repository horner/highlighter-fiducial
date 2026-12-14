"""Extract and validate original fluorescence voxels for the 10× Graffiti yellow viewer."""
from pathlib import Path
import csv
import gzip
import hashlib
import json
import re
import xml.etree.ElementTree as ET

import nd2
import numpy as np
import tifffile
import matplotlib
matplotlib.use("Agg")
from matplotlib import pyplot as plt
from matplotlib.colors import PowerNorm


ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/"outputs/Surface-series"
WORK=ROOT/"work/raw-ink"
FILES={
    "nsparc": "Runs/20261212_191602_762289_10x_nsparc/10x_nsparc.nd2",
    "ax": "Runs/20261212_192213_249714_10x_ax/10x_ax.nd2",
}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def export_ome(mode, volume, zs, xy, calibration, channel, frames, seqs, channel_index):
    """Store calibrated axes and all stage positions; re-read every TIFF plane against Nikon."""
    file=OUT/f"Graffiti-yellow-488nm-{mode.upper()}.ome.tif"
    m={"axes":"ZYX","Name":f"Graffiti yellow P3 | 10× {mode.upper()} | 488 nm",
       "Description":"Original 12-bit fluorescence counts stored as uint16. Native image row and column order. Plane Z records absolute Ti2 encoder positions.",
       "PhysicalSizeX":calibration,"PhysicalSizeY":calibration,"PhysicalSizeZ":4,
       "PhysicalSizeXUnit":"µm","PhysicalSizeYUnit":"µm","PhysicalSizeZUnit":"µm",
       "Channel":{"Name":channel,"ExcitationWavelength":488,"ExcitationWavelengthUnit":"nm",
                  "ContrastMethod":"Fluorescence"},
       "Plane":[{"PositionX":round(float(x),2),"PositionY":round(float(y),2),"PositionZ":round(float(z),2),
                 "PositionXUnit":"µm","PositionYUnit":"µm","PositionZUnit":"µm"}
                for (x,y),z in zip(xy,zs)]}
    tifffile.imwrite(file,volume,ome=True,metadata=m,compression="deflate",photometric="minisblack")
    with tifffile.TiffFile(file) as tf:
        s=tf.series[0]
        assert s.axes=="ZYX" and s.shape==volume.shape and s.dtype==np.uint16
        pixels=ET.fromstring(tf.ome_metadata).find(".//{*}Pixels")
        assert pixels is not None
        for axis,num in (("X",calibration),("Y",calibration),("Z",4)):
            assert abs(float(pixels.attrib["PhysicalSize"+axis])-num)<1e-8
            assert pixels.attrib["PhysicalSize"+axis+"Unit"]=="µm"
        assert pixels.find("{*}Channel").attrib["Name"]==channel
        assert float(pixels.find("{*}Channel").attrib["ExcitationWavelength"])==488
        planeinfo=pixels.findall("{*}Plane")
        assert len(planeinfo)==len(zs)==len(s.pages)
        for i,(page,info,seq) in enumerate(zip(s.pages,planeinfo,seqs)):
            assert int(info.attrib["TheZ"])==i and int(info.attrib["TheC"])==0 and int(info.attrib["TheT"])==0
            assert all(info.attrib["Position"+coord+"Unit"]=="µm" for coord in "XYZ")
            ref=[*xy[i],zs[i]]
            assert max(abs(float(info.attrib["Position"+coord])-value) for coord,value in zip("XYZ",ref)) <.006
            assert np.array_equal(page.asarray(),frames.read_frame(seq)[channel_index])
    return file.name


def extract(mode, path, focus_z):
    with nd2.ND2File(path) as stack:
        ci,=[j for j,item in enumerate(stack.metadata.channels)
             if item.channel.excitationLambdaNm == 488 and
             "transmitDetector" not in item.microscope.modalityFlags]
        ch=stack.metadata.channels[ci]
        detector_names={t.strip() for t in re.findall(r"Detector mode:\s*([^\r\n]+)",stack.text_info["capturing"],re.I)}
        assert detector_names==({"NSPARC"} if mode=="nsparc" else {"Multi-Channel"})
        assert ch.channel.name==("FITC" if mode=="nsparc" else "GFP")
        assert stack.sizes["P"]==5 and ch.microscope.objectiveMagnification==10
        events={int(r["Index"]):r for r in stack.events() if "Index" in r}
        sequences=[(i,int(iz["Z"])) for i,iz in enumerate(stack.loop_indices) if iz["P"]==2]
        rec=[]
        for seq, iz in sequences:
            r=events[seq]
            cm=stack.frame_metadata(seq).channels[ci]
            assert cm.position.name.strip().lower() == "grafitti yellow"
            rec.append((float(r["Z Coord [µm]"]),seq,iz,r,stack.read_frame(seq)[ci].copy()))
        rec.sort(key=lambda row:row[0])
        volume=np.stack([row[-1] for row in rec])
        zs=np.array([r[0] for r in rec])
        assert volume.shape == (13,512,512) and volume.dtype == np.uint16
        assert np.max(np.abs(np.diff(zs)-4))<.3
        assert [row[2] for row in rec]==list(range(len(zs)))
        xyum=float(stack.voxel_size().x)
        assert abs(xyum-stack.voxel_size().y)<1e-8
        xy=np.array([[r[3]["X Coord [µm]"],r[3]["Y Coord [µm]"]] for r in rec],dtype=float)
        assert np.max(np.ptp(xy,axis=0))<.3 and np.max(np.abs(np.median(xy,axis=0)-[5468.9,5014.4]))<1.
        bits=int(ch.volume.bitsPerComponentSignificant)
        native=np.ascontiguousarray(volume,dtype="<u2").tobytes(order="C")
        payload=gzip.compress(native,compresslevel=7,mtime=0)
        outfile=WORK/(mode+".bin.gz"); outfile.write_bytes(payload)
        decoded=np.frombuffer(gzip.decompress(outfile.read_bytes()),dtype="<u2").reshape(volume.shape)
        for k,row in enumerate(rec):
            assert np.array_equal(stack.read_frame(row[1])[ci],decoded[k]),f"{mode}, plane {k+1}"
        image_percentiles=dict(zip(["p01","p50","p95","p99","p995","p999"],np.percentile(volume,[1,50,95,99,99.5,99.9]).tolist()))
        focus_index=int(np.argmin(abs(zs-focus_z)))
        assert abs(zs[focus_index]-focus_z)<.11
        black=0
        white=max(black+1,int(round(image_percentiles["p995"])))
        stage=list(np.round(np.median(xy,axis=0),3))
        s={
            "file":outfile.name,"source":FILES[mode],"sourceND2Sha256":sha(path.read_bytes()),
            "detector":"NSPARC CF" if mode=="nsparc" else "AX multi-channel",
            "channel":ch.channel.name,"excitationNm":488,"point":3,"mark":"Graffiti yellow",
            "nativePositionName":stack.frame_metadata(sequences[0][0]).channels[ci].position.name,
            "objective":ch.microscope.objectiveName,"objectiveMagnification":10,"objectiveNA":ch.microscope.objectiveNumericalAperture,
            "width":512,"height":512,"depth":13,"xyUm":xyum,"zs":[round(float(z),2) for z in zs],
            "nominalZStepUm":4,"stageXY":stage,"positionLoopIndex":2,"nativeChannelIndex":ci,
            "nativeFrameIndices":[row[1] for row in rec],"nativeZIndices":[row[2] for row in rec],
            "significantBits":bits,"bitMax":2**bits-1,"storage":"little-endian uint16; C order (Z, Y, X); index ((Z * height) + Y) * width + X",
            "rawMin":int(volume.min()),"rawMax":int(volume.max()),"rawVoxelCount":int(volume.size),
            "rawByteCount":len(native),"compressedBytes":len(payload),"rawSha256":sha(native),"gzipSha256":sha(payload),
            "percentiles":image_percentiles,"nonzeroPercentiles":dict(zip(["p50","p95","p99"],np.percentile(volume[volume>0],[50,95,99]).tolist())),
            "display":{"black":black,"white":white,"gamma":1.4,"transfer":"clip((count-black)/(white-black),0,1)^(1/gamma)"},
            "focusIndex":focus_index,"focusZ":round(float(zs[focus_index]),2),
            "laserPowerPct":rec[0][3].get(ch.channel.name+" - Laser Power [%]"),
            "gainPct":rec[0][3].get(ch.channel.name+" - Gain [%]"),
            "encoderZSource":"Per-frame ND2 event, Z Coord [µm]",
        }
        s["omeTiff"]=export_ome(mode,volume,zs,xy,xyum,ch.channel.name,stack,[row[1] for row in rec],ci)
    return s,volume


def make_figure(series,volumes):
    plt.rcParams.update({"font.family":"DejaVu Sans","axes.titlecolor":"#203b41","text.color":"#203b41","axes.labelcolor":"#365359",
                         "axes.edgecolor":"#7e9698","xtick.color":"#416066","ytick.color":"#416066"})
    fig=plt.figure(figsize=(10.4,6.5),facecolor="white")
    fig.text(.056,.938,"Graffiti yellow through the fluorescence stack",fontsize=23,weight="bold")
    fig.text(.058,.879,"Point 3   ·   488 nm excitation   ·   Dry 10× objective   ·   Three native XY planes and the corresponding XZ section",
             fontsize=10.4,color="#4a696c")
    grid=fig.add_gridspec(2,4,left=.082,right=.940,bottom=.18,top=.795,width_ratios=(1,1,1,1.20),wspace=.15,hspace=.43)
    for row,(key,volume) in enumerate(volumes.items()):
        s=series[key];zs=np.array(s["zs"]); px=s["xyUm"]
        norm=PowerNorm(gamma=1/s["display"]["gamma"],vmin=0,vmax=s["display"]["white"],clip=True)
        sel=[0,s["focusIndex"],12]
        for col,plane in enumerate(sel):
            a=fig.add_subplot(grid[row,col]);a.imshow(volume[plane],cmap="gray",norm=norm,interpolation="nearest",origin="upper")
            a.set_axis_off()
            a.set_title(f"Z {zs[plane]:,.2f} µm",fontsize=9.5,loc="left",pad=5)
            if col==0:
                a.text(-.16,.5,"NSPARC" if key=="nsparc" else "AX",fontsize=12,weight="bold",rotation=90,va="center",ha="center",transform=a.transAxes)
            if col==1:
                a.plot([0,511],[256,256],color="#65e0c4",linewidth=.62,alpha=.86,ls=(0,(5,4)))
                a.plot([22,22+250/px],[480,480],color="black",lw=3.4,solid_capstyle="butt")
                a.plot([22,22+250/px],[480,480],color="white",lw=1.8,solid_capstyle="butt")
        a=fig.add_subplot(grid[row,3])
        ex=np.arange(s["width"]+1)*px;ez=np.r_[zs[0]-(zs[1]-zs[0])/2,(zs[1:]+zs[:-1])/2,zs[-1]+(zs[-1]-zs[-2])/2]
        a.pcolormesh(ex,ez,volume[:,256,:],cmap="gray",norm=norm,shading="flat",rasterized=True)
        a.set_xticks([0,800,1600]);a.set_yticks([4280,4300]);a.yaxis.tick_right()
        a.tick_params(length=2.5,labelsize=7.5,pad=2)
        a.set_title("XZ at image row 257",loc="left",fontsize=9.5,pad=5)
        a.text(.03,.91,"Z (µm)",transform=a.transAxes,fontsize=8,color="white")
        if row==1:a.set_xlabel("Image X (µm)",fontsize=8)
    fig.text(.058,.10,"XY scale bars are 250 µm. Dashed lines locate the single raw image row used for XZ. Its vertical axis is enlarged for visibility.",fontsize=9.2,color="#49656a")
    fig.text(.058,.051,f'Fixed display windows are 0–{series["nsparc"]["display"]["white"]:,} counts for NSPARC and 0–{series["ax"]["display"]["white"]:,} for AX. Display gamma is 1.4 (exponent 1/1.4).',fontsize=9.1,color="#49656a")
    fig.savefig(OUT/"Graffiti-yellow-raw-stack.png",dpi=160,facecolor="white");plt.close(fig)


def main():
    WORK.mkdir(exist_ok=True)
    with (OUT/"10x-native-channel-measurements.csv").open(encoding="utf-8-sig") as f:
        row,=[r for r in csv.DictReader(f) if int(r["point"])==3 and int(r["excitation_nm"])==488]
    volumes={};series={}
    for mode in FILES:
        series[mode],volumes[mode]=extract(mode,OUT/FILES[mode],float(row[("NSPARC" if mode=="nsparc" else "AX")+"_peak_z_um"]))
        print(mode,series[mode]["rawMin"],series[mode]["rawMax"],series[mode]["percentiles"],series[mode]["focusIndex"],series[mode]["compressedBytes"])
    (WORK/"metadata.json").write_text(json.dumps({"series":series},ensure_ascii=False,allow_nan=False,indent=2),encoding="utf8")
    make_figure(series,volumes)

if __name__=="__main__":
    main()
