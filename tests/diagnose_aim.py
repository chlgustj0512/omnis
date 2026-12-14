"""After scoring only. Supply the correct public targets to isolate search coverage.
Never used as inputs, retries, model successes, or costs of the live experiment.
"""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys
from trial_aim import OUT,ROOT,BASE,LOG,LOCK,SUITE,EXE,LIB,WITNESS,judge,adapter,inspect,seal,read,digest
from ledger_aim import values
FILE=OUT/"lookup-check.json"

def check():
    cfg,projects,cases,_=inspect()
    assert read(OUT/"scores.json")["log"]==digest(LOG) and len(read(OUT/"scores.json")["sessions"])==cfg["trials"]
    report=[]
    for i,(p,c) in enumerate(zip(projects,cases,strict=True)):
        if c["group"]=="ask":continue
        goals={}
        for n,v in values(p,c).items():goals.setdefault(v,[]).append(n)
        request=dict(tool="seek",goals=[dict(cases=ids,value=v) for v,ids in goals.items()])
        with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
            d=BASE/str(i)
            editor=adapter.AimReview(EXE,LIB,WITNESS,d/"app.ons",p["revision"],d/"public.examples",
                                     p["files"]["public.examples"],tmp)
            editor.act(dict(tool="list"))
            candidates=[]
            error=None
            try:answer=editor.act(request)
            except adapter.Reject as exc:
                answer={"후보":[]}
                error=str(exc)
            for offer in answer["후보"]:
                # Select no winner. Materialize each validated receipt independently
                # and grade it with the same hidden programs and structural checks.
                plan,proof=editor._choices[offer["candidate"]]
                assert adapter.digest_data(plan)==proof
                dest=Path(tmp)/f"alternative-{offer['candidate']}.ons"
                rev=editor.engine.materialize(dest,plan["receipt"],plan["args"])
                assert rev==plan["revision"] and digest(dest)==plan["proof"]
                v=judge.grade(editor.engine,dest,p,c)
                candidates.append(dict(sites=offer["sites"],revision=rev,behavior=v["behavior"],scope=v["scope"],
                                       passAll=v["complete"]))
                editor.engine.current()
            assert not editor.destination.exists() and not editor.engine.saved
            report.append(dict(case=i+1,group=c["group"],request=request,examined=len(editor.native),
                  error=error,candidates=candidates,anyValid=any(z["passAll"]for z in candidates)))
    return dict(modelCalls=0,afterScoring=True,suite=digest(SUITE),scores=digest(OUT/"scores.json"),rows=report)
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    doc=check()
    if "--record" in sys.argv:seal(FILE,doc)
    assert read(FILE)==doc
    print([(x["case"],x["error"],x["examined"],len(x["candidates"]),x["anyValid"]) for x in doc["rows"]])
