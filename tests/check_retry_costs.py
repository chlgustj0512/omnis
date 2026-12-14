"""Recalculate trial 150's paired counts and costs; no private logs or inference."""
from collections import Counter
from itertools import product
import json
from verify_shared import ROOT, amount, digest, read, FIELDS

RECEIPTS = ROOT/"docs/implementation/RETRY-150.json"
COSTS = RECEIPTS.with_name("RETRY-COSTS.json")
METRICS = [*FIELDS,"modelCalls","native","validationRuns","edits"]
GROUPS = ["open"]*4+["located","ask"]
ARMS = ["keep","bound"]


def reconcile(doc):
    freeze=RECEIPTS.with_name("RETRY-PROTOCOL.json")
    config=read(freeze)
    assert doc["source"]==config["source"]==digest(ROOT/"tests/compare_retry.py")
    assert doc["protocol"]==digest(freeze) and config["models"]==doc["models"]
    assert config["groups"]==GROUPS and config["factor"]==ARMS and config["exe"]==doc["runner"]
    assert config["previous"]==digest(ROOT/"output/guard-0.23/trial/protocol.json")
    assert config["extension"]==digest(ROOT/"src/tools/bound_review.py")
    assert doc["controls"]["suite"]==doc["suite"] and doc["replayModelCalls"]==0
    assert len(doc["models"])==2 and len(set(doc["tasks"]))==len(GROUPS)
    rows=doc["rows"]
    expected=list(product(doc["models"],range(len(GROUPS)),ARMS))
    assert sorted((x["model"],x["case"],x["arm"]) for x in rows)==sorted(expected)
    for r in rows:
        assert r["group"]==GROUPS[r["case"]]
        stats=r["stats"]
        assert set(stats)==set(METRICS) and all(amount(n)>=0 for n in stats.values())
        calls=Counter(r["commands"])
        tokens=r["tokens"]
        assert all(len(t)==2 and all(type(n) is int and n>0 for n in t) for t in tokens)
        assert stats["input"]==sum(t[0] for t in tokens)
        assert stats["output"]==sum(t[1] for t in tokens)
        assert stats["tools"]==stats["modelCalls"]==len(tokens)==len(r["tools"])<=5
        assert stats["lookups"]==sum(k in ("source","list") for k in r["tools"])
        assert stats["edits"]==sum(k in ("edit","seek") for k in r["tools"])<=2
        assert stats["retries"]==max(0,stats["edits"]-1)
        assert stats["native"]==sum(calls.values())
        assert stats["builds"]==calls["build"]+calls["run-examples"]+2*calls["compare-examples"]
        assert stats["validationRuns"]==calls["run-many"]+calls["run-examples"]+calls["compare-examples"]
        assert r["complete"]==(r["group"]!="ask" and r["status"]=="saved" and r["scope"] and r["behavior"])
        if r["complete"]: assert r["publicMatch"]
        assert r["goalBlocks"]==int("rejectedEdit" in r)
    result={}
    for group,arm in product(dict.fromkeys(GROUPS),ARMS):
        batch=[r for r in rows if (r["group"],r["arm"])==(group,arm)]
        good=sum(r["complete"] for r in batch)
        sums={k:sum(amount(x["stats"][k]) for x in batch) for k in METRICS}
        result[group+"-"+arm]=dict(requests=len(set(r["case"] for r in batch)),runs=len(batch),
            complete=good if group!="ask" else None,asked=sum(r["status"]=="ask" for r in batch),
            wrongCopies=sum(r["status"]=="saved" and not r["complete"] for r in batch),
            total={k:float(v) if k=="ms" else int(v) for k,v in sums.items()},
            perSuccess={k:float(v/good) for k,v in sums.items()} if good else None)
    return dict(receipts=digest(RECEIPTS),currency=None,groups=result,
                sessions=len(rows),modelCalls=sum(x["stats"]["modelCalls"] for x in rows))


def audit():
    if not __debug__:raise ValueError("Assertions required")
    result=reconcile(read(RECEIPTS))
    assert result==read(COSTS)
    return result


if __name__=="__main__":
    print(json.dumps(audit(),indent=2,ensure_ascii=False))
