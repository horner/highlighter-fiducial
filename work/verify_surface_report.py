from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote,urlparse
import runpy

runpy.run_path("work/surface_run_record.py")
report=Path("outputs/Surface-series/Run-record.html")
class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.targets=[]
    def handle_starttag(self,tag,attrs):
        self.targets.extend(value for key,value in attrs if key in ("src","href"))
for page in (report,report.with_name("Raw-fluorescence.html")):
    links=Links()
    links.feed(page.read_text(encoding="utf-8"))
    missing=[]
    for url in links.targets:
        if not url or url.startswith(("data:", "https:", "http:")):
            continue
        target=urlparse(url)
        if not target.scheme and target.path and not (page.parent/unquote(target.path)).exists():
            missing.append(url)
    print(f"{page.name}: {len(links.targets)} references, {len(missing)} missing")
    if missing:raise ValueError(missing)
