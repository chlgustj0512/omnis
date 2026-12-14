"""Two executable versions crossed with two real checker images.
Both generator images are identical. Do not set --generator or --using here.
"""
from test_operand import (EXE,BEFORE,OLD_BUILD,ROOT,OUT,Path,digest,get,save,perf,json,tempfile,sys)
from review_fold_file import sample
from statistics import median
HOSTS={"old":BEFORE,"new":EXE}
RULES={"old":OLD_BUILD.parent/"contracts.obc","new":EXE.parent/"contracts.obc"}
def summarize(rows):
    result={}
    for h in HOSTS:
        result[h]={}
        for v in RULES:
            group=[r for r in rows if r["host"]==h and r["checker"]==v]
            assert len(group)==8 and sorted(r["index"]for r in group)==[0,0,1,1,2,2,3,3]
            result[h][v]=dict(ms=round(median(r["ms"]for r in group),3),
                                 maxBytes=max(r["peakWorkingSet"]for r in group))
    return result
def run(w):
    pinned=get("performance")["files"]["numbers"]
    path=dict(perf.jobs())["numbers"]
    assert digest(path)==pinned["source"]
    assert digest(OLD_BUILD.parent/"generator.obc")==digest(EXE.parent/"generator.obc")
    trials=[]
    arms=[("old","old"),("old","new"),("new","new"),("new","old")]
    for i in range(8):
        order=arms if i<4 else arms[::-1]
        j=i%4
        for ix,(h,v) in enumerate(order[j:]+order[:j]):
            dest=w/f"test{i}-{ix}.obc"
            code,out,err,usage=sample([HOSTS[h],"build",path,dest,"--checker",RULES[v],"--stats"])
            assert code==0 and not err and digest(dest)==pinned["image"],(h,v,err)
            stats=json.loads(out)
            assert stats["instructions"]=="omnis"
            if h=="new":assert stats["operands"]==("omnis"if v=="new"else "legacy")
            trials.append(dict(round=i,index=ix,host=h,checker=v,**usage))
    return dict(binary=digest(EXE),before=digest(BEFORE),rules={k:digest(p)for k,p in RULES.items()},
                program=pinned,rows=trials,summary=summarize(trials))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:result=run(Path(d))
    if "--record"in sys.argv:save("cross",result)
    print(result["summary"])
