"""Diagnostic only. Pure rule selection without a model or any access to answer keys.
Run once per project. The paired experiment's denominators are deliberately separate.
"""
from trial_behavior import *

def choose(actor,request):
    start=actor.catalog()
    assert isinstance(start,list)
    try:
        role,kind,*_=app.evidence(request,actor.forms)
        choice=role+" | "+kind
        selected=actor.propose(request,choice)
        return dict(status=selected["status"],turns=[dict(action=actor.committed,result=selected)],choice=choice)
    except app.Unsupported as e:
        return dict(status="unsupported",turns=[],reason=str(e))

def one(folder,w,case):
    started=perf_counter()
    src,lock,*libs=paths(folder)
    actor=Trial(src,lock,libs)
    actor.p=folder;actor.snapshot=files(folder);actor.w=w
    with patch.multiple(last,EXE=EXE,BEFORE=prev.EXE):
        result=choose(actor,case["request"])
        verdict=last.grade(actor,case,result)
    assert verdict["saved"]==(result["status"]=="saved")
    return dict(result,check=verdict,nativeCalls=len(actor.log),checks=len(getattr(actor,'proof',[])),ms=round((perf_counter()-started)*1000,3))

def diagnostic():
    cfg,cases=inspect_suite()
    rows=[]
    for i,c in enumerate(cases):
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
            r=one(BASE/str(i),Path(d),c)
            if (OUT/'rules.json').exists():
                assert r['ms']>0
                r['ms']=get('rules')['rows'][i]['ms']
            rows.append(dict(r,index=i,group=c["group"]))
    groups={}
    for g,n in cfg["groups"].items():
        subset=[r for r in rows if r["group"]==g]
        assert len(subset)==n
        groups[g]=dict(tasks=n,complete=sum(r["check"]["complete"]for r in subset),
                       unsupported=sum(r["status"]=="unsupported"for r in subset),
                       wrongSaved=sum(r["check"]["saved"]and not r["check"]["complete"]for r in subset))
        times=round(sum(r["ms"]for r in subset),3);calls=sum(r["nativeCalls"]for r in subset)
        hits=groups[g]["complete"]
        groups[g].update(nativeCalls=calls,ms=times,msPerSuccess=round(times/hits,3)if hits else None,
                         nativePerSuccess=round(calls/hits,3)if hits else None)
    return dict(suite=digest(SUITE),rows=rows,groups=groups)

def pair():
    diagnostic=get("rules")
    results=[json.loads(row)for row in LOG.read_bytes().splitlines()]
    overlap=Counter()
    for r in results:
        if r["arm"]!="behavior"or r["group"]!="open":continue
        check=diagnostic["rows"][r["index"]]["check"]
        if r["check"]["saved"]:assert check==r["check"]
        overlap["both"if r["check"]["complete"]and check["complete"]else
                "modelOnly"if r["check"]["complete"]else "rulesOnly"if check["complete"]else "neither"]+=1
    assert sum(overlap.values())==16
    return dict(overlap)

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    result=diagnostic()
    if "--record"in sys.argv:save("rules",result)
    assert result==get("rules")
    print("PASS",result["groups"])
    if (OUT/"trial.json").exists():print("paired",pair())
