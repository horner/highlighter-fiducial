"""Prepare a separate Nikon AX configuration with reduced GFP gain. File-only."""
from pathlib import Path
from xml.etree import ElementTree as ET
import json
import argparse

args=argparse.ArgumentParser(description=__doc__)
args.add_argument("--gain",type=int,choices=[15,25],default=25)
gain=args.parse_args().gain
source=Path("work/ink_AX_final488.xml")
dest=Path(f"outputs/Surface-series/Configuration/AX-10x-GFP-gain{gain}.xml")
old_name="Nikon AX:Ink_20261212_AX_Final488"
new_name=f"Nikon AX:Ink_20261212_AX_10x_GFP{gain}"
old_gain="&quot;dGain&quot;:[43.1,22.2,50,50]"
new_gain=f"&quot;dGain&quot;:[{gain:.1f},22.2,50,50]"
raw=source.read_bytes().decode("utf-16")
assert raw.count(old_name)==1 and raw.count(old_gain)==1
updated=raw.replace(old_name,new_name).replace(old_gain,new_gain)
t=ET.fromstring(updated).find("./optconf/OpticalConfigs/Opt0")
assert t.find("UseObjective").get("value")=="false"
assert t.find("UseZ").get("value")=="false"
assert t.find("CameraSettingList/Nikon_Confocal_Ax/LightPathUserName").get("value")=="AX"
j=json.loads(t.find(".//PropertiesQuality/Configuration").get("value"))
assert j["sDetector"]["sName"]==["GFP","RFP","DAPI","Cy5"]
assert j["sDetector"]["dLaserPower"]==[.2,1,1,1]
assert j["sDetector"]["dGain"]==[gain,22.2,50,50]
assert j["TDDetector"]["bEnabled"] and j["TDDetector"]["dLaserPower"]==.2
assert updated.replace(new_name,old_name).replace(new_gain,old_gain)==raw
payload=updated.encode("utf-16")
if dest.exists():
    assert dest.read_bytes()==payload, f"An unrelated preset already exists at {dest}"
else:
    dest.write_bytes(payload)
assert ET.parse(dest).find(".//Opt0/Name").get("value")==new_name
print(new_name,dest)
