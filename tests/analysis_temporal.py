"""Distinguish route changes from post-lookup decisions. Keep all cases paired."""
from collections import Counter
from types import SimpleNamespace
from unittest.mock import patch
import sys
import analysis_clauses as shared
import trial_temporal as t


def inspect():
    proxy=SimpleNamespace(**vars(t))
    proxy.prior=SimpleNamespace(focus=t.old.phrases)
    proxy.phrases=t.revised
    with patch.object(shared,"t",proxy):
        data=shared.inspect()
    diag={}
    traces={}
    for r,s in zip(t.lines(t.LOG),data["sessions"],strict=True):
        first=next((i for i,x in enumerate(r["turns"]) if "편집후보" in x["result"]),None)
        after=first is not None and any((x["action"] or {}).get("tool")=="source" for x in r["turns"][first+1:])
        s["sourceAfterOffer"]=after
        k=r["reason"]+"/"+s["arm"]
        info=diag.setdefault(k,Counter())
        info["total"]+=1
        info["complete"]+=s["outcome"]=="complete"
        info["exactOffer"]+=s["exact"]
        info["readMore"]+=after
        info["finishedAfterReading"]+=after and s["outcome"]=="complete"
        info["unnecessaryQuestion"]+=r["group"]!="ask" and r["verdict"]["asked"]
        if r["group"]=="ask":
            info["asked"]+=r["verdict"]["asked"]
        traces[s["case"],s["seed"],s["arm"]]=(r,s)
    paired=Counter()
    for pair in t.read(t.OUT/"accounting.json")["paired"]:
        (x,a),(y,b)=[traces[pair["case"],pair["seed"],arm] for arm in t.ARMS]
        if pair["group"]=="ask":
            continue
        if a["exact"]==b["exact"]:
            kind="sameOffer"
        else:
            kind="newOffer" if b["exact"] else "lostOffer"
        paired[kind]+=1
        if x["verdict"]["complete"]!=y["verdict"]["complete"]:
            paired[kind+("Win" if y["verdict"]["complete"] else "Loss")]+=1
    return dict(data,byType=diag,change=paired)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=inspect()
    if "--record" in sys.argv:
        t.seal(t.OUT/"analysis.json",data)
    assert data==t.read(t.OUT/"analysis.json")
    print(data["summary"],data["change"])
