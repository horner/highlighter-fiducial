"""Select an imaging path at the fixed, optically located P3 dry 10x field."""
from pathlib import Path
import sys
import xml.etree.ElementTree as ET
from recovery_cmd import send

mode = sys.argv[1]
old, new = {"nsparc": ("Fi3", "AX NSPARC"), "ax": ("AX NSPARC", "AX")}[mode]
template = Path("outputs/Surface-series/Job/10x-marks-initial-Z.xml")
points = ET.parse(template)
points.find(".//Point00002/dZPosition").set("value", "4304.92")
points.write("work/P3-10x-brightfield-center.xml", encoding="utf-16", xml_declaration=True)

lines = [
    "char msg[512];", "char route[256];", "double x;", "double y;", "double z;",
    'strcpy(msg,"P3 lens, idle, route or position check failed.");',
    "if(ND_IsInExperimentCapture() || Get_Info(INFO_LIVESTATUS)) goto done;",
    "if(GetCurrentObjMagnification()!=10) goto done;",
    "GetCurrentLightPathName(route,256);", f'if(strcmp(route,"{old}")!=0) goto done;',
    "if(StgGetPos(&x,&y,&z)!=1 || abs(x-5468.9)>1 || abs(y-5014.4)>1) goto done;",
]
if mode == "nsparc":
    lines += ["if(abs(z-4268.98)>0.5) goto done;", "StgMoveMainZ(4304.92,0);", "Wait(0.2);"]
lines += [
    "if(StgGetPos(&x,&y,&z)!=1 || abs(z-4304.92)>0.5) goto done;",
    f'SelectLightPath("{new}");', "GetCurrentLightPathName(route,256);",
    "if(StgGetPos(&x,&y,&z)!=1 || abs(x-5468.9)>1 || abs(y-5014.4)>1) goto done;",
    f'if(strcmp(route,"{new}")!=0 || GetCurrentObjMagnification()!=10 || abs(z-4304.92)>0.5) goto done;',
    'sprintf(msg,"Verified path %s at 10x P3 and Z %f","route,z");',
    "done:", 'WriteFile("$RESULT",msg,2*strlen(msg));',
]
send("P3_surface_"+mode, "\n".join(lines))
