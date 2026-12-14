"""Post-trial fault isolation. Supply the correct intent, never add this to edit scores."""
from trial_intent import *

def check():
    trial=read(OUT/"trial.json");assert trial["raw"]==digest(LOG)
    _,cases=inspect_suite()
    outcomes=[]
    for i,c in enumerate(cases):
        if c["group"]=="ask":continue
        p=BASE/str(i);a=flags(p);meta=ui.read(p/"goals.json")
        role=meta["roles"][c["side"]];old_n=c["amount"];new_n=c["new"]
        spec=ui.checks(meta,role,c["index"]+1,new_n-old_n)
        g=go("goals",*a,*spec)
        hits=lab.find(a,spec,g,old_n,new_n)
        # Complete enumeration over every old constant in both units.
        count=counts(c)*2+int(c["shared"])
        assert len(hits["candidates"])==count
        accepted=[]
        for cand in hits["candidates"]:
            if not cand["pass"]:continue
            args=lab.command(a,g,cand,old_n,new_n)
            plan=go("preview-goals",*args,*spec)
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as f:
                folder=Path(f)
                receipt=go("save-goals",*args,"--expect",plan["ticket"],"--out",folder/"result",*spec)
                assert receipt==plan
                outcome=oracle(c,folder,receipt,lambda *args,exe:call(*map(str,args),exe=exe))
                assert outcome["complete"]
                accepted.append(outcome)
        assert len(accepted)==hits["matches"]==1+int(c["index"]==c["equal"])
        if len(accepted)==2:
            x,y=accepted
            assert x["observed"]==y["observed"]and x["hashes"]!=y["hashes"]and x["diff"]!=y["diff"]
        assert signature(p)==c["files"]
        outcomes.append(dict(index=i,group=c["group"],tested=count,solutions=accepted))
    return dict(heldOut=False,hasAnswer=True,trial=digest(OUT/"trial.json"),cases=outcomes,
                totals={g:dict(tested=sum(t["tested"]for t in outcomes if t["group"]==g),
                    unique=sum(len(t["solutions"])==1 for t in outcomes if t["group"]==g),
                    multiple=sum(len(t["solutions"])>1 for t in outcomes if t["group"]==g))
                    for g in ("open","located")})
if __name__=="__main__":
    assert __debug__
    test=check()
    if "--record"in sys.argv:save("ceiling",test)
    assert test==read(OUT/"ceiling.json")
    print(test["totals"])
