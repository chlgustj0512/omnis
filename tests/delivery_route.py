"""Correct the non-scoring trace exposure annotation using actual model requests.

The frozen counter used j+1<len with a one-based j. It missed a list immediately
before the last turn. Never rewrite the lock, history, receipts or original score.
"""
from copy import deepcopy
from collections import defaultdict
import json,sys
from trial_route import OUT,LOG,RESPONSES,lines,read,digest,seal

PATH=OUT/"delivery.json"

def corrected(record=False):
    original=read(OUT/"scores.json")
    scores=deepcopy(original)
    requests=defaultdict(list)
    for call in lines(RESPONSES):
        requests[call["project"],call["arm"],call["seed"]].append(call)
    details=[]
    for i,(run,row) in enumerate(zip(lines(LOG),scores["sessions"],strict=True),1):
        key=run["project"],run["arm"],run["seed"]
        assert key==(row["case"]-1,row["arm"],row["seed"])
        calls=requests[key]
        steps=run["history"]
        assert len(calls)==len(steps)
        turns=[]
        for j,(call,step) in enumerate(zip(calls,steps,strict=True)):
            assert call["turn"]==j
            if not j:continue
            last=call["messages"][-1]
            assert last["role"]=="user"
            received=json.loads(last["content"])
            assert received==steps[j-1]["response"]
            if "문장별예시" in received:turns.append(j+1)
        before=row["tracesDelivered"]
        assert before==sum("문장별예시" in s.get("response",{}) for s in steps[:-2])
        assert len(turns)==sum("문장별예시" in s.get("response",{}) for s in steps[:-1])
        assert (len(turns)-before)==int(len(calls) in turns)
        row["tracesDelivered"]=len(turns)
        if before!=len(turns):
            details.append(dict(session=i,case=row["case"],seed=run["seed"],arm=row["arm"],group=row["group"],
                                recorded=before,delivered=len(turns),receivedTurns=turns))
    difference={"tracesDelivered"}
    assert all({k for k in a if a[k]!=b[k]}<=difference for a,b in zip(original["sessions"],scores["sessions"],strict=True))
    assert scores["groups"]==original["groups"] and scores["native"]==original["native"]
    proof=dict(log=digest(LOG),requests=digest(RESPONSES),frozenScores=digest(OUT/"scores.json"),
               corrections=details,original=sum(r["tracesDelivered"] for r in original["sessions"]),
               actual=sum(r["tracesDelivered"] for r in scores["sessions"]),costAndVerdictChanged=False)
    if record and not PATH.exists():seal(PATH,proof)
    assert read(PATH)==proof
    return scores

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    corrected("--record" in sys.argv)
    print("PASS",read(PATH))
