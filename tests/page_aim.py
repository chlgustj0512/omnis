"""Create one offline, filterable results view from the original session histories."""
import json,sys
from trial_aim import HERE,OUT,BASE,LOCK,LOG,SUITE,read,lines,digest,seal
from ledger_aim import REPORT,TITLES,ARMS,METRICS

TEMPLATE=HERE/"aim_view.html"
VIEW=OUT/"OMNIS_목표탐색.html"
def view():
    scores=read(OUT/"scores.json")
    report=read(REPORT)
    cfg=read(LOCK)
    data=dict(summary=report["summary"],arms=ARMS,groups=TITLES,metrics=METRICS,
              seeds=cfg["seeds"],model=cfg["model"],calls=scores["receipts"],
              prior=read(OUT/"overlap.json")["repeatedShapes"],cases=[],sessions=[])
    for n,c in enumerate(read(SUITE)["cases"]):
        data["cases"].append(dict(id=n+1,request=c["steps"][0]["request"],group=c["group"],
            source=(BASE/str(n)/"app.omni").read_text("utf8")))
    for s,detail,run in zip(scores["sessions"],report["details"],lines(LOG),strict=True):
        assert (s["arm"],s["case"],s["seed"])==(run["arm"],run["project"]+1,run["seed"])
        data["sessions"].append(dict(s,diagnosis=detail,history=run["history"],verdict=run["verdict"]))
    return data

def render():
    template=TEMPLATE.read_text("utf8")
    assert template.count("/*DATA*/null")==1
    data=json.dumps(view(),ensure_ascii=False,separators=(",",":"),allow_nan=False).replace("<","\\u003c")
    return template.replace("/*DATA*/null",data).encode()

if __name__=="__main__":
    out=render()
    if "--record" in sys.argv and not VIEW.exists():VIEW.write_bytes(out)
    assert VIEW.read_bytes()==out
    print(VIEW.name,len(out),digest(VIEW))
