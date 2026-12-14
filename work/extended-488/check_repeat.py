import importlib.util
import os
from pathlib import Path
import tempfile
from unittest.mock import patch
folder=Path(Path("work/extended-488/this-run.txt").read_text())
src=folder.parents[1]/"Job/Repeat-P3-488.py"
spec=importlib.util.spec_from_file_location("repeat",src);m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
class Dummy:
    def poll(self): return 0
submitted=[]
def emulate(args):
    path=Path(args[-1]); macro=path.read_text(); out=path.parent
    assert folder.as_posix() not in macro and out.as_posix() in macro
    if path.stem.startswith("01-"):
        assert "RestoreOptConfEx(" not in macro and 'SelectOptConf("Nikon AX:P3_488only_' in macro
        os.link(folder/"P3-registration-488.nd2",out/"P3-registration-488.nd2")
    elif path.stem.startswith("P3-"):
        assert 'ND_RunExperiment(0);' in macro and 'Ti2 ZDrive' in macro
    submitted.append(path.stem)
    (out/(path.stem+"-status.txt")).write_bytes("OK simulated".encode("utf-16-le"))
    return Dummy()
with tempfile.TemporaryDirectory(dir="work") as td:
    tmp=Path(td).resolve()
    ap=Path("Runs/20261212_192213_249714_10x_ax/10x_ax.nd2")
    (tmp/ap.parent).mkdir(parents=True)
    os.link(m.OUT/ap,tmp/ap)
    m.OUT=tmp
    with patch.object(m.subprocess,"run"),patch.object(m.subprocess,"Popen",side_effect=emulate):
        m.main()
assert len(submitted)==5 and submitted[1:4]==["P3-488-Z4052-4372-step2","P3-488-Z2052-4052-step25","P3-488-Z2162-2262-step2"]
print("Offline repeat verification complete; three exact previously run native experiments in chronological order.")
