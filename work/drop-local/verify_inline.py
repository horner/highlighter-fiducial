from pathlib import Path
here=Path(__file__).resolve().parent
common=(here.parent/"inline-volume-qa/check.mjs").read_text(encoding="utf8")
header=common[:common.index(' if(process.argv.includes("--wrapper-only"))')].replace("../graffiti-yellow-fluorescence.html","../graffiti-yellow-488-dropoff.html").replace("#p3-fluorescence-volume","#p3-drop-plane").replace('[data-role=', '[data-ui=')
footer=common[common.index('}catch(e){checks.failure='):]
tests=(here/"verify-body.mjs").read_text(encoding="utf8")
(here/"qa.mjs").write_text(header+tests+"\n"+footer,encoding="utf8")
