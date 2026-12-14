"""Distinguish a tool producing evidence from a model actually receiving it."""
from collections import Counter
from types import SimpleNamespace
from unittest.mock import patch
import json,sys
import analysis_clauses as shared
import trial_recall as t


def inspect():
    proxy=SimpleNamespace(**vars(t))
    proxy.prior=SimpleNamespace(focus=t.revised)
    proxy.phrases=t.revised
    with patch.object(shared,"t",proxy):
        data=shared.inspect()
    costs=t.read(t.OUT/"accounting.json")
    raw=t.lines(t.RESPONSES)
    traces={(r["project"],r["seed"],r["arm"],r["turn"]):r for r in raw}
    assert len(traces)==len(raw)
    records={}
    diag={}
    projects=t.read(t.PROJECTS)["projects"]
    for row,s in zip(t.lines(t.LOG),data["sessions"],strict=True):
        i,seed,arm=row["project"],row["seed"],row["arm"]
        p=projects[i]
        stats=diag.setdefault(row["group"]+"/"+arm,Counter())
        sent=[]
        offered=[]
        source=[]
        attached=[]
        for j,x in enumerate(row["turns"]):
            out=x["result"]
            if (x["action"] or {}).get("tool")=="list":
                offered=out.get("편집후보",[])
            if "program" in out:
                assert {"식","직접호출표"}<=out.keys()
                source.append(j)
            given="앞서확인한후보" in out
            eligible="program" in out and bool(offered)
            assert given==(arm=="split" and eligible)
            if given:
                attached.append(j)
                expected=[dict(target=r["target"],함수=r["함수"],연결된공개함수="규정::"+p["func"],values=r["values"]) for r in offered]
                assert out["앞서확인한후보"]==expected
                following=traces.get((i,seed,arm,j+1))
                if following:
                    assert json.loads(following["messages"][-1]["content"])==out
                    sent.append(j+1)
        s.update(read=source,attached=attached,delivered=sent)
        stats.update(total=1,read=bool(source),attached=bool(attached),received=bool(sent),
                     receivedTurns=len(sent),readComplete=bool(source) and s["outcome"]=="complete",
                     receivedComplete=bool(sent) and s["outcome"]=="complete",
                     repeated=bool(sent) and s["outcome"]=="afterOffer")
        records[i,seed,arm]=row,s
    comparisons=[]
    for pair in costs["paired"]:
        i,seed=pair["case"]-1,pair["seed"]
        (a,x),(b,y)=[records[i,seed,k] for k in t.ARMS]
        first=next(iter(y["delivered"]),None)
        xs,ys=a["turns"],b["turns"]
        common=min(len(xs),len(ys)) if first is None else first
        matched=len(xs)>=common and all(
            traces[i,seed,"focus",j]["messages"]==traces[i,seed,"split",j]["messages"]
            and xs[j]["action"]==ys[j]["action"] for j in range(common))
        extra=None
        if first is not None and matched and first<len(xs):
            baseline=traces[i,seed,"focus",first]
            augmented=traces[i,seed,"split",first]
            plain=json.loads(augmented["messages"][-1]["content"])
            del plain["앞서확인한후보"],plain["확인"]
            matched=baseline["messages"][:-1]==augmented["messages"][:-1] and json.loads(baseline["messages"][-1]["content"])==plain
            if matched:
                extra=augmented["reply"]["input"]-baseline["reply"]["input"]
        comparisons.append(dict(case=i+1,seed=seed,group=pair["group"],received=bool(y["delivered"]),
                                matched=matched,firstExtraTokens=extra,ok=pair["completed"],
                                firstDifference=pair["firstDifference"]))
    return dict(data,byArm=diag,pairs=comparisons)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=inspect()
    if "--record" in sys.argv:
        t.seal(t.OUT/"analysis.json",data)
    assert data==t.read(t.OUT/"analysis.json")
    print(data["summary"],data["byArm"])
