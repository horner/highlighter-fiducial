"""Export the acquired fluorophores of Graffiti yellow to offline viewer buffers and OME-TIFF."""
from pathlib import Path
from hashlib import sha256
import gzip
import json
import re
from xml.etree import ElementTree

import nd2
import numpy as np
import tifffile


WORK = Path(__file__).resolve().parent
DATA = WORK / "channel-volume"
OUT = WORK.parent / "outputs/Surface-series"
WAVES = [405, 488, 561, 640]
COLOR = ["#6094ff", "#53ef81", "#ffab50", "#eb65de"]
BASE = json.loads((WORK / "raw-ink/metadata.json").read_text(encoding="utf8"))["series"]


def display_window(values, black):
    percentiles = dict(zip(("p01","p50","p95","p99","p995","p999"),
                           np.percentile(values,[1,50,95,99,99.5,99.9]).tolist()))
    return percentiles,{"black":black,"white":max(black+64,round(percentiles["p995"])),"gamma":1.4}


def ome_export(key, base, channels, frames, by_sequence, positions):
    # Write each native fluorescence channel as a grayscale OME channel, supporting independent display.
    names=[channels[str(w)]["channel"] for w in WAVES]
    output=OUT/f"Graffiti-yellow-4ch-{key.upper()}.ome.tif"
    metadata={
        "axes":"ZCYX",
        "Name":f"Graffiti yellow P3, {base['detector']}, 10×",
        "Description":"Original 12-bit fluorescence detector counts. Channels in excitation order (405, 488, 561, 640 nm). Plane coordinates are measured stage positions; physical Z step is nominal.",
        "SignificantBits":12,
        "PhysicalSizeX":base["xyUm"],"PhysicalSizeY":base["xyUm"],"PhysicalSizeZ":4.0,
        "PhysicalSizeXUnit":"µm","PhysicalSizeYUnit":"µm","PhysicalSizeZUnit":"µm",
        "Channel":{"Name":names,"ContrastMethod":["Fluorescence"]*4,
                   "ExcitationWavelength":WAVES,"ExcitationWavelengthUnit":["nm"]*4},
        "Plane":[{"PositionX":x,"PositionY":y,"PositionZ":z,"PositionXUnit":"µm","PositionYUnit":"µm","PositionZUnit":"µm"}
                 for x,y,z in positions for _ in WAVES]}
    tifffile.imwrite(output,by_sequence,ome=True,metadata=metadata,compression="deflate",photometric="minisblack")
    with tifffile.TiffFile(output) as t:
        s=t.series[0]
        pix=ElementTree.fromstring(t.ome_metadata).find(".//{*}Pixels")
        assert s.axes=="ZCYX" and s.shape==(13,4,512,512) and s.dtype==np.uint16
        assert pix.get("SignificantBits")=="12"
        for suffix,value in (("X",base["xyUm"]),("Y",base["xyUm"]),("Z",4)):
            assert abs(float(pix.get("PhysicalSize"+suffix))-value)<1e-8
            assert pix.get("PhysicalSize"+suffix+"Unit")=="µm"
        assert [p.get("Name") for p in pix.findall("{*}Channel")]==names
        assert [int(p.get("ExcitationWavelength")) for p in pix.findall("{*}Channel")]==WAVES
        planes=pix.findall("{*}Plane")
        assert len(planes)==len(s.pages)==52
        for iz,seq in enumerate(base["nativeFrameIndices"]):
            ref=frames.read_frame(seq)
            for ci,wave in enumerate(WAVES):
                index=iz*4+ci
                extra=planes[index]
                assert (int(extra.get("TheC")),int(extra.get("TheZ")),int(extra.get("TheT")))==(ci,iz,0)
                assert all(abs(float(extra.get("Position"+a))-v)<.001 for a,v in zip("XYZ",positions[iz]))
                assert np.array_equal(s.pages[index].asarray(),ref[channels[str(wave)]["nativeChannelIndex"]])
    return output.name


def extract(key):
    base=BASE[key]
    common_keys=("detector","source","sourceND2Sha256","point","mark","nativePositionName","objective",
                 "objectiveMagnification","objectiveNA","width","height","depth","xyUm","zs","nominalZStepUm",
                 "stageXY","positionLoopIndex","nativeFrameIndices","significantBits","bitMax","storage","focusIndex",
                 "focusZ","encoderZSource")
    summary={k:base[k] for k in common_keys}
    source=OUT/base["source"]
    assert sha256(source.read_bytes()).hexdigest()==base["sourceND2Sha256"]
    with nd2.ND2File(source) as f:
        channel_info=f.metadata.channels
        events={int(ev["Index"]):ev for ev in f.events() if "Index" in ev}
        modes=set(re.findall(r"Detector mode:\s*([^\r\n]+)",f.text_info["capturing"]))
        assert modes==({"NSPARC"} if key=="nsparc" else {"Multi-Channel"})
        order=sorted((int(ix["Z"]),k) for k,ix in enumerate(f.loop_indices) if ix.get("P")==2)
        assert [s for _,s in order]==base["nativeFrameIndices"]
        assert [z for z,_ in order]==list(range(13))
        rows=[events[s] for _,s in order]
        positions=[tuple(float(round(row[axis+" Coord [µm]"],3)) for axis in "XYZ") for row in rows]
        assert all(p[2]==z for p,z in zip(positions,base["zs"]))
        assert all(row["Position Name"].strip().lower()=="grafitti yellow" for row in rows)
        assert np.max(np.ptp(np.array(positions)[:,:2],axis=0))<.3
        ci={int(c.channel.excitationLambdaNm):i for i,c in enumerate(channel_info)
            if "fluorescence" in c.microscope.modalityFlags and "transmitDetector" not in c.microscope.modalityFlags}
        assert sorted(ci)==WAVES
        for wave in WAVES:
            c=channel_info[ci[wave]]
            assert c.volume.bitsPerComponentSignificant==12 and c.microscope.objectiveMagnification==10
        native=np.stack([f.read_frame(seq)[[ci[w] for w in WAVES]] for _,seq in order])
        assert native.shape==(13,4,512,512) and native.dtype==np.uint16
        channels={}
        emission=dict((name,(int(low),int(high))) for name,low,high in re.findall(
            r"Component (\w+):\s*(?:(?!Component ).)*?Emission Range:\s*(\d+) nm\s*-\s*(\d+) nm",
            f.text_info["capturing"],flags=re.S))
        for wi,wave in enumerate(WAVES):
            idx=ci[wave]
            name=channel_info[idx].channel.name
            channel=native[:,wi]
            black=0 if key=="nsparc" else 50
            percentiles,window=display_window(channel,black)
            raw=np.ascontiguousarray(channel,dtype="<u2").tobytes()
            file=DATA/f"{key}-{wave}.bin.gz"
            packed=gzip.compress(raw,compresslevel=7,mtime=0)
            file.write_bytes(packed)
            decoded=np.frombuffer(gzip.decompress(file.read_bytes()),dtype="<u2").reshape(channel.shape)
            for z,(_,seq) in enumerate(order):
                assert np.array_equal(decoded[z],f.read_frame(seq)[idx]),(key,wave,z)
            fingerprint=sha256(raw).hexdigest()
            if wave==488:
                assert fingerprint==base["rawSha256"]
            chan={"file":file.name,"channel":name,"nativeChannelIndex":idx,"excitationNm":wave,
                  "emissionBandNm":emission[name],"color":COLOR[wi],
                  "rawMin":int(channel.min()),"rawMax":int(channel.max()),"rawVoxelCount":int(channel.size),
                  "rawByteCount":len(raw),"compressedBytes":len(packed),"rawSha256":fingerprint,
                  "gzipSha256":sha256(packed).hexdigest(),"percentiles":percentiles,"display":window,
                  "laserPowerPct":rows[0][name+" - Laser Power [%]"],"gainPct":rows[0][name+" - Gain [%]"]}
            channels[str(wave)]=chan
            print(key,wave,name,window,"emission",emission[name],"verified from ND2",flush=True)
        summary["channels"]=channels
        summary["omeTiff"]=ome_export(key,base,channels,f,native,positions)
        print(key,summary["omeTiff"],"52 pages checked against ND2",flush=True)
    return summary


if __name__=="__main__":
    DATA.mkdir(exist_ok=True)
    data={"order":WAVES,"displayRule":"Apply the same window to all planes of each band. Baseline 0 NSPARC, 50 AX. White is the larger of the 99.5th percentile and baseline + 64 counts. Gamma 1.4 uses exponent 1/1.4. Independent display ranges affect apparent color brightness; counts remain native.",
          "series":{k:extract(k) for k in ("nsparc","ax")}}
    (DATA/"data.json").write_text(json.dumps(data,ensure_ascii=False,allow_nan=False,indent=2),encoding="utf8")
