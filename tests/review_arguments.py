"""The same trusted positions and final files. Compare one-at-a-time with one atomic batch."""
from test_argument_edits import (ROOT,TOOL,read,save,digest,tools,wire,Counts,Path,tempfile,sha,packed,
                                json,uid,source,DEMO,CALL,CHANGES,independent,i,rel)
from review_fold_file import sample
from statistics import median
ROUNDS=6

def fixtures():
    for n,m,op in ((3,2,"task.start"),(24,3,"task.scope"),(97,4,"작업.시작")):
        tag=f"list{n}";stmt=uid("2-2",tag)
        changes=[[stmt,"left",str(k+1),"a","integer","3",str(8+k)] for k in range(m)]
        yield tag,source(n,m,op),changes,read("arguments")["taskCases"][f"{n}-batch"]
    yield "orders",DEMO.read_text(encoding="utf8"),[CHANGES[i:i+7] for i in range(0,len(CHANGES),7)],read("arguments")["demo"]

def run(w,initial,changes,grouped,ref):
    trace=[];costs=[]
    def measure(*args):
        rc,out,err,cost=sample([TOOL,*args])
        assert not rc and not err,(args,err)
        costs.append(dict(name=args[0],**cost))
        # Use exact request fields and responses, with relative file names in both conditions.
        names=[a.name if isinstance(a,Path) else a for a in args]
        reply=out.decode().strip()
        trace.append(dict(command=names,result=reply))
        return reply
    p=w/"base.ons";p.write_bytes(initial);rev=json.loads(initial)["revision"]
    assert digest(p)==ref["source"]
    for k,chunk in enumerate([sum(changes,[])] if grouped else changes):
        q=w/("candidate.ons" if grouped or k+1==len(changes) else "step"+str(k+1)+".ons")
        original=p.read_bytes()
        plan=json.loads(measure("plan-args",p,rev,*chunk))
        expected=ref["plan"]["plan"]["changes"] if grouped else ref["plan"]["plan"]["changes"][k:k+1]
        assert plan["plan"]["changes"]==expected
        assert plan["plan"]["revision"]==rev
        args=[p,rev,q,plan["ticket"],*chunk]
        nextrev=measure("edit-args",*args)
        assert json.loads(measure("verify-args",*args))==dict(verified=True,count=len(chunk)//7,revision=nextrev)
        assert p.read_bytes()==original
        p=q;rev=nextrev
    assert rev==ref["revision"] and digest(p)==ref["candidate"]
    b=w/"output.obc"
    measure("build",p,b)
    assert digest(b)==ref["image"]
    return trace,dict(ms=round(sum(c["ms"] for c in costs),3),peakChild=max(c["peakWorkingSet"] for c in costs),calls=costs)

def collect(w):
    out={};count=Counts()
    for tag,src,changes,ref in fixtures():
        d=w/tag;d.mkdir()
        raw=packed(d,tag,src).read_bytes()
        groups=out[tag]={}
        for j in range(ROUNDS):
            for mode in (("separate","batch") if j%2==0 else ("batch","separate")):
                wd=d/(mode+str(j));wd.mkdir()
                trace,usage=run(wd,raw,changes,mode=="batch",ref)
                if j==0:
                    groups[mode]=dict(trace=trace,tokens=count(wire(trace)),candidate=ref["candidate"],samples=[])
                assert groups[mode]["trace"]==trace
                groups[mode]["samples"].append(usage)
        for group in groups.values():
            for k in ("ms","peakChild"):
                group[k]=round(median(r[k] for r in group["samples"]),3)
        print(tag,[(g["tokens"]["o200k_base"],g["ms"],g["peakChild"]) for g in groups.values()],flush=True)
    return dict(toolSha256=tools(),rounds=ROUNDS,modelCalls=0,retries=0,cases=out)

def verify():
    count=Counts()
    result=read("argument-cost")
    calls=0
    assert set(result["cases"])=={t[0] for t in fixtures()}
    for tag,_,changes,ref in fixtures():
        for mode,g in result["cases"][tag].items():
            assert g["tokens"]==count(wire(g["trace"]))
            assert len(g["samples"])==ROUNDS and g["candidate"]==ref["candidate"]
            actions=["plan-args","edit-args","verify-args"]*(1 if mode=="batch" else len(changes))+["build"]
            assert [row["command"][0] for row in g["trace"]]==actions
            rows=[]
            for idx in range(0,len(actions)-1,3):
                item=json.loads(g["trace"][idx]["result"])
                assert item["ticket"]==sha(json.dumps(item["plan"],ensure_ascii=False,separators=(",",":")).encode())
                assert item["ticket"]==g["trace"][idx+1]["command"][4]
                assert g["trace"][idx+1]["command"][1:]==g["trace"][idx+2]["command"][1:]
                assert json.loads(g["trace"][idx+2]["result"])["revision"]==g["trace"][idx+1]["result"]
                rows.extend(item["plan"]["changes"])
            assert rows==ref["plan"]["plan"]["changes"] and g["trace"][-3]["result"]==ref["revision"]
            for row in g["samples"]:
                assert [c["name"] for c in row["calls"]]==actions
                assert all(v["ms"]>0 and v["peakWorkingSet"]>0 for v in row["calls"])
                assert row["ms"]==round(sum(c["ms"] for c in row["calls"]),3)
                assert row["peakChild"]==max(c["peakWorkingSet"] for c in row["calls"])
                calls+=len(actions)
            for k in ("ms","peakChild"):assert round(median(x[k] for x in g["samples"]),3)==g[k]
    return calls

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as f:
        save("argument-cost",collect(Path(f)))
        print("PASS",verify(),"tool commands")
