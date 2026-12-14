"""Add the dated remount result to both original reports and their local templates."""
from pathlib import Path
from urllib.parse import quote
from html.parser import HTMLParser

HERE=Path(__file__).resolve().parent
WORK=HERE.parent
BASE=WORK.parent/"outputs"/"Surface-series"
run=Path((HERE/"current.txt").read_text(encoding="utf-8-sig").strip())
destination=run/"40x-results.html"
assert destination.is_file()
href=quote(destination.relative_to(BASE).as_posix())
dated=f'<p><a href="{href}"><strong>14 December 2026 · Remounted disc at 40×</strong></a> · Brightfield, NSPARC and AX Z-stacks from the remounted field.</p>'.encode("utf8")
anchor=b'<p><a href="#dropoff-488">'

class Anchor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls=[]
    def handle_starttag(self,t,a):
        if t=="a":self.urls.append(dict(a).get("href"))

for p in (WORK/"raw_ink_page.html",WORK/"surface_run_record.py",BASE/"Run-record.html",BASE/"Raw-fluorescence.html"):
    original=p.read_bytes()
    if dated not in original:
        assert original.count(anchor)==1,p.name
        newline=b"\r\n" if b"\r\n" in original[:2000] else b"\n"
        updated=original.replace(anchor, dated+newline+anchor)
        assert updated.replace(dated+newline,b"",1)==original
        tmp=HERE/(p.name+".link-tmp")
        tmp.write_bytes(updated)
        tmp.replace(p)
    assert p.read_bytes().count(dated)==1
    if p.parent==BASE:
        parser=Anchor();parser.feed(p.read_text(encoding="utf8"))
        assert parser.urls.count(href)==1 and (BASE/href).samefile(destination)
    print(p.name,"dated link verified")
