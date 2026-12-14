"""Compare the original transfer and the lossless local check, with pinned views loaded."""
import review_slot_local as r
from review_slot_local import (ROOT,read,tools,Path,save,digest,json,wire,LocalReview,Review,panel,
                               open_case,source,Selection,select,TOOL,tempfile)
import time,tracemalloc
from statistics import median

def external():
    fresh=r.controls.controls()
    ref=json.loads((r.old.RESULT/"controls.json").read_bytes())
    assert wire(fresh["cases"])==wire(ref["cases"])
    assert read("slots")["cases"]==r.rel.prior("slots")["cases"]
    return dict(toolSha256=tools(),reference=digest(r.old.RESULT/"controls.json"),
                source=digest(r.rel.OUT/"slots.json"),modelCalls=0,cases=fresh["cases"])

def collect(w):
    table=read("slots")["cases"];records=read("local")
    rows=[]
    for n,m,op in ((3,2,"task.start"),(24,3,"task.scope"),(97,4,"작업.시작")):
        tag=f"list{n}"
        p,_,log,_,_=open_case(w/tag,tag,source(n,m,op))
        tabs=[]
        for i in range(1,m+1):
            opts=table[f"{n}-{i}"]["traces"]["direct"][0]["open"].copy()
            del opts["scope"];opts["selection"]=Selection(**opts["selection"])
            tabs.append(select(TOOL,p,log,**opts))
        views=tuple(tabs);key=panel(views).key
        for t in records["trials"]:
            if records["questions"][t["question"]][0]!=n:continue
            v=Review(views,key,t["reply"]["answer"]);local=LocalReview(v)
            assert key==t["trace"][0]["open"]["key"]
            def full():
                card=v.preview()
                parts=([dict(key=key,slot=card["site"]["slot"])] if "site" in card else [])+[dict(review=card)]
                return json.loads(wire(parts))
            def short():
                return local.expand(wire(local.receipt()))
            assert full()==short()==t["details"]
            timing={}
            for name,fn in (("full",full),("local",short)):
                tracemalloc.start()
                try:
                    assert fn()==t["details"]
                    peak=tracemalloc.get_traced_memory()[1]
                finally:tracemalloc.stop()
                timing[name]=dict(peakPythonBytes=peak,ns=[])
            for j in range(8):
                for name,fn in ((("full",full),("local",short)) if j%2==0 else (("local",short),("full",full))):
                    a=time.perf_counter_ns();got=fn();dt=time.perf_counter_ns()-a
                    assert got==t["details"]
                    timing[name]["ns"].append(dt)
            rows.append(dict(model=t["model"],seed=t["seed"],question=t["question"],arm=t["arm"],**timing))
    assert len(rows)==96
    return dict(toolSha256=tools(),samples=rows)
if __name__=="__main__":
    save("external",external())
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        data=collect(Path(d))
        save("restore-cost",data)
        for key in ("full","local"):
            print(key,median(ns for r in data["samples"] for ns in r[key]["ns"]),max(r[key]["peakPythonBytes"] for r in data["samples"]))
