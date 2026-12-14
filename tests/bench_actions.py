"""Native discovery and write costs measured apart from model latency.
Keep the actual CLI outputs. The smaller legacy view has no caller graph."""
from item_actions import *
from project_market import inputs as example
from review_fold_file import sample
from statistics import median
from time import perf_counter
def query(arm,n):
    steps=[];size=0
    def ask(cmd,*tail):
        nonlocal size
        code,stdout,stderr,t=sample([BEFORE if arm=="old"else EXE,cmd,*example(),*map(str,tail)])
        assert code==0 and not stderr and stdout
        size+=len(stdout);steps.append(t)
        return json.loads(stdout)
    start=perf_counter()
    if arm=="old":
        table=ask("items")
        rows=[]
        for v in table["rows"][:n]:
            r=ask("items","--session",table["session"],"--read",v["site"],1,128)["row"]
            rows.append(dict(v,values=r["values"]))
    else:
        table=ask("items","--context",1,n)
        assert not any(r["moreValues"]for r in table["rows"])
        rows=[{k:v for k,v in r.items()if k not in ("consumers","moreValues")}for r in table["rows"]]
    return dict(arm=arm,ms=round(1000*(perf_counter()-start),3),steps=steps,bytes=size,
                content=key(wire([table["session"],rows])))
def aggregate(rows):
    assert len(rows)==16 and len({r["content"]for r in rows})==1
    result={}
    for arm in ("old","context"):
        part=[r for r in rows if r["arm"]==arm]
        assert len(part)==8 and sum(1 for r in rows[::2]if r["arm"]==arm)==4
        assert len({r["bytes"]for r in part})==1 and len({len(r["steps"])for r in part})==1
        result[arm]=dict(ms=round(median(r["ms"]for r in part),3),childPeak=max(s["peakWorkingSet"]for r in part for s in r["steps"]),
                         bytes=part[0]["bytes"],commands=len(part[0]["steps"]))
    return result
def measure():
    result={}
    for n in (1,4):
        rows=[query(arm,n)for i in range(8)for arm in (("old","context")if not i%2 else ("context","old"))]
        result[str(n)]=dict(rows=rows,summary=aggregate(rows))
    return dict(binary=digest(EXE),prior=digest(BEFORE),cases=result)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    r=measure()
    if "--record"in sys.argv:save("bench",r)
    for k,v in r["cases"].items():print(k,v["summary"])
