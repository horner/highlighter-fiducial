from pathlib import Path
import csv
from shutil import copyfile

from PIL import Image
from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas
from reportlab.platypus import Paragraph

out, work = Path("outputs"), Path("work")
copyfile(work / "local_registration.csv", out / "Fiducial-registration-scores.csv")
measurements = list(csv.DictReader((work / "local_registration.csv").open(encoding="utf-8-sig")))
for name, file in [("Segoe", "segoeui.ttf"), ("SegoeBold", "segoeuib.ttf")]:
    pdfmetrics.registerFont(TTFont(name, str(Path("C:/Windows/Fonts") / file)))
pdfmetrics.registerFontFamily("Segoe", normal="Segoe", bold="SegoeBold")
c = canvas.Canvas(str(out / "Fiducial-registration.pdf"), pagesize=letter)
c.setTitle("Fiducial registration on the hydroxyapatite disk")
c.setSubject("Paired Nikon AX and NSPARC imaging of five ink marks")
W, H = letter
M, R = 41, W - 41
ink, textcol, muted = "#132F39", "#243F47", "#4B6269"
teal, pale, line = "#0B675E", "#DDEFE9", "#CDDAD9"

def text(x, y, s, size=11, color=textcol, bold=False):
    c.setFont("SegoeBold" if bold else "Segoe", size)
    c.setFillColor(colors.HexColor(color))
    c.drawString(x, H-y, s)

def rule(y):
    c.setStrokeColor(colors.HexColor(line))
    c.line(M,H-y,R,H-y)

def rect(x,y,w,h,col):
    c.setFillColor(colors.HexColor(col))
    c.rect(x,H-y-h,w,h,fill=1,stroke=0)

def para(x,y,w,s,size=11,lead=16,color=textcol):
    p = Paragraph(s, ParagraphStyle("p",fontName="Segoe",fontSize=size,
                  leading=lead,textColor=colors.HexColor(color),spaceBefore=0,spaceAfter=0))
    _,h = p.wrap(w,720)
    p.drawOn(c,x,H-y-h)
    return y+h

def picture(path,x,y,w):
    with Image.open(path) as img:
        h=w*img.height/img.width
        c.drawImage(ImageReader(img),x,H-y-h,w,h)
    return y+h

def header(k,title):
    text(M,33,"HYDROXYAPATITE DISK    /    OPTICAL REGISTRATION",9,teal,True)
    rule(44)
    text(M,84,title,25,ink,True)
    rule(746)
    text(M,766,"Nikon AX and NSPARC CF   ·   Five saved positions   ·   12 December 2026",9,muted)
    text(R-24,766,f"{k} / 4",9,muted)

def section(y,s):
    text(M,y,s,15,ink,True)

header(1,"Start with Graffiti yellow at 488 nm")
para(M,100,R-M,"The branching texture at point 3 produced the closest AX–NSPARC match on this disk. All four highlighters gave repeatable texture in the green fluorescence channel.",13,19)
picture(out/"Fiducial-landmarks.png",M,157,R-M)
rule(532)
section(561,"To align AX with NSPARC")
para(M,572,R-M,"Use 488 nm excitation (AX GFP / NSPARC FITC). Start with a recognizable branch or corner at point 3, then use point 4, Graffiti green, as a second spatially separated mark. Their local correlation scores were <b>0.99</b> and <b>0.95</b>.",11.3,16.5)
section(648,"To find one mark in several colors")
para(M,659,R-M,"Use <b>BIC green at point 1</b>. Its texture recurs at 405, 488 and 640 nm in both detectors. No ink gave a repeatable AX–NSPARC match at 561 nm. Use brightfield to relocate the Sharpie mark.",11.3,16.5)
c.showPage()

header(2,"Which channels matched?")
para(M,100,R-M,"Each score compares AX and NSPARC texture at the same point and excitation. A value near 1 indicates a close local match. <b>Bold, shaded cells</b> passed all repeatability checks described on page 4.",11.5,17)
names=["BIC green","BIC yellow","Graffiti yellow","Graffiti green","Sharpie green"]
left=188
cw=(R-M-left)/4
for j,label in enumerate(["405 nm","488 nm","561 nm","640 nm"]):
    text(M+left+j*cw+7,179,label,11,ink,True)
text(M,179,"Saved point and ink",11,ink,True)
for i,name in enumerate(names):
    y=191+i*32
    text(M,y+20,f"{i+1}    {name}",11.5,ink)
    for j,wave in enumerate([405,488,561,640]):
        row=next(r for r in measurements if int(r["point"])==i+1 and int(r["excitation_nm"])==wave)
        passed=row["empirical_alignment_supported"]=="True"
        x=M+left+j*cw
        if passed: rect(x,y,cw-3,27,pale)
        text(x+11,y+19,f'{float(row["ncc_best_local"]):.2f}',12,teal if passed else muted,passed)
    rule(y+30)
para(M,362,R-M,"<b>Point 2 at 640 nm.</b> BIC yellow showed a local texture match, but weak ink-to-background contrast. Its field overlaps the BIC green field by about 55%. Use point 1 as the far-red reference.",10.5,15)
para(M,404,R-M,"<b>Point 3 at 561 nm.</b> A score of 0.64 captured some of the outline. The texture failed the adjacent-focus check in NSPARC, so the red channel was unreliable for this mark.",10.5,15)
rule(452)
section(482,"Does BIC green align across wavelengths?")
para(M,495,R-M,"These values compare each wavelength with 488 nm <b>within one detector</b>, at the saved coordinates in a 128 × 128 pixel patch. The 405 and 640 nm patterns both follow the green-channel texture.",11,16)
for j,s in enumerate(["Detector","405 vs 488","561 vs 488","640 vs 488"]):
    text([M,220,345,466][j],577,s,10.5,ink,True)
for i,(nm,vals) in enumerate([("AX",[.744,.688,.816]),("NSPARC CF",[.910,.202,.938])]):
    y=590+32*i
    text(M,y+19,nm,11,ink)
    for k,v in enumerate(vals):
        x=[220,345,466][k]
        if k!=1: rect(x-4,y,77,26,pale)
        text(x+3,y+18,f"{v:.2f}",11,teal if k!=1 else muted,k!=1)
    rule(y+29)
para(M,665,R-M,"Across four subregions of this patch, 405 and 640 nm retained a common pattern with 488 nm. For 561 nm, the NSPARC correlation fell to 0.06 in the smaller marked region.",10.5,15)
c.showPage()

header(3,"One mark across four channels")
para(M,100,R-M,"Follow the same central cluster and its diagonal spray of smaller features. These structures recur at 405, 488 and 640 nm. At 561 nm, the NSPARC image shows mostly isolated counts.",12,18)
picture(out/"BIC-green-four-channels.png",M,167,R-M)
rule(505)
section(535,"Reading the images")
para(M,548,R-M,"Each panel uses its own contrast limits, printed in detector counts below the image. The 561 nm NSPARC panel stretches just 0–3 counts across the entire grayscale. Its visible speckle does not form a repeatable landmark. Scale bars are 250 µm.",11,16)
section(622,"Emission windows used for this comparison")
for j,(a,b) in enumerate([("Excitation","Emission in nm, AX / NSPARC CF"),("405 nm","429–474 / 430–475"),("488 nm","500–550 / 502–546"),("561 nm","577–622 / 570–616"),("640 nm","650–850 / 666–732")]):
    text(M,645+18*j,a,10.5,ink,j==0)
    text(M+123,645+18*j,b,10.5,ink,j==0)
c.showPage()

header(4,"How to use the marks on this disk")
picture(work/"Ink-anchor-geometry.png",M-4,96,R-M+8)
section(348,"A practical alignment sequence")
steps=[
    ("1","Locate the surface in brightfield. Switch to 488 nm and identify the same branch or edge at point 3 in AX and NSPARC. Use the stage coordinates to find the field."),
    ("2","Use separated, recognizable features around points 3 and 4 to fit an in-plane translation and rotation. Check the alignment on an unused, physically distinct patch, for example at point 2. Record its residual displacement."),
    ("3","For cross-color alignment, follow the BIC green texture at point 1 from 488 nm to 405 and 640 nm. Four-color calibration would require a feature that can also be localized reproducibly at 561 nm.")
]
y=361
for num,s in steps:
    text(M,y+12,num,11,teal,True)
    y=para(M+21,y,R-M-21,s,10.8,15)+9
rule(y)
section(y+24,"How the local matches were tested")
y=para(M,y+33,R-M,"The final AX and NSPARC CF stacks used a 4×/0.20 objective, 512 × 512 pixels at 8.68 µm/pixel, and three focus planes 8 µm apart. An 81 × 81 pixel patch around each brightfield-selected ink region was compared in the middle planes. The normalized correlation used square-root intensity and a difference of Gaussian filters (σ 1.2 and 7 pixels).",9.6,13.4)+6
y=para(M,y,R-M,"An accepted peak lay inside a ±12 pixel search and exceeded the 99th percentile of distant-offset controls by more than 0.08. Peak, held-out and adjacent-focus correlations each had to reach 0.45. Independent checkerboard fits had to agree within 2 pixels. These tests establish local pattern repeatability. Absolute registration error and disk-wide residuals were not measured.",9.6,13.4)+6
y=para(M,y,R-M,"<b>Source images</b>  ·  AX_surface_stack.nd2, NSPARC_CF_surface_stack.nd2 and Optical_Fi3.nd2. The companion CSV contains the full local scores and control measurements.",9,12.5,muted)
if y>737:
    raise ValueError(f"Page 3 exceeds footer: {y}")
c.showPage()
c.save()
