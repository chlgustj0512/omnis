"""Post-run diagnosis only. Compare decisions before any unequal tool feedback."""
from trial_clarify import *

def pairs():
    raw=[json.loads(line)for line in LOG.read_bytes().splitlines()]
    entries={(r["model"],r["index"],r["arm"]):r for r in raw}
    assert len(entries)==len(raw)==64
    result=[]
    for m in MODELS:
        for i,c in enumerate(read(SUITE)["cases"]):
            left,right=[entries[m,i,k] for k in ARMS]
            def ok(r):return r["status"]=="ask"if c["group"]=="ask"else r["check"]["complete"]
            turns=0
            different=None
            for j,(x,y) in enumerate(zip(left["turns"],right["turns"]),1):
                assert x["reply"]["requestHash"]==y["reply"]["requestHash"]
                turns+=1
                if x["reply"]["answer"]!=y["reply"]["answer"]:
                    different="action"if x["action"]!=y["action"]else "text"
                    break
                assert x["action"]==y["action"]
                if x["result"]!=y["result"]:break
            assert turns>0
            result.append(dict(model=m,task=i+1,group=c["group"],commonRequests=turns,
                firstDifferentReply=different,direct=ok(left),check=ok(right)))
    summary={}
    for g in ("open","located","ask"):
        group=[p for p in result if p["group"]==g]
        counts=Counter((p["direct"],p["check"])for p in group)
        stats=get("trial")["summary"][g]["pool"]["pairs"]
        assert stats==dict(both=counts[True,True],neither=counts[False,False],
                           directOnly=counts[True,False],checkOnly=counts[False,True])
        summary[g]=dict(pairs=len(group),different=sum(p["firstDifferentReply"]is not None for p in group),
            action=sum(p["firstDifferentReply"]=="action"for p in group),
            unequalOutcome=sum(p["firstDifferentReply"]is not None and p["direct"]!=p["check"]for p in group))
    return dict(raw=digest(LOG),summary=summary,pairs=result)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    data=pairs()
    if "--record"in sys.argv:save("pairs",data)
    assert data==get("pairs")
    print(data["summary"])
