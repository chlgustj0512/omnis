"""Replay the explicit one-observer restriction off-line. This is not an AI trial."""
from pathlib import Path
from tempfile import TemporaryDirectory
import sys,json
import trial_compare as t
from trial_compare import ROOT,OUT,read,seal,digest,lines,cli

RULE=ROOT/"src/values/관찰범위.omni"
IMAGE=OUT/"관찰범위.obc"
ENTRY="관찰범위::확인"

def compact(value):
    return json.dumps(value,separators=(",",":"),ensure_ascii=False)

def check(record=False):
    with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        image=Path(tmp)/"temp.obc"
        cli("build",RULE,image)
        if record and not IMAGE.exists():
            with IMAGE.open("xb") as f:f.write(image.read_bytes())
        assert IMAGE.read_bytes()==image.read_bytes()
    tasks=[
        (["x","y","x"],[True,False,True],1,"성공(1)"),
        (["x","x","y"],[False,True,True],2,"성공(2)"),
        (["x","y"],[False,False],0,"성공(0)"),
        (["x","x"],[True,True],2,'실패("E_BAD_REQUIREMENT")'),
        (["x"],[False],1,'실패("E_CHANGED_COUNT")'),
        (["x"],[True],0,'실패("E_CHANGED_COUNT")'),
        (["x"],[False],-1,'실패("E_BAD_REQUIREMENT")'),
        ([""],[True],1,'실패("E_EMPTY_ID")'),
        ([],[],0,'실패("E_OBSERVATIONS")'),
        (["x"],[],1,'실패("E_OBSERVATIONS")'),
        (["x"]*129,[True]*129,1,'실패("E_OBSERVATIONS")')]
    rows=[]
    for record_index,session in enumerate(lines(t.LOG)):
        # Neither the natural language nor the intended target is used to choose IDs.
        # One change is the common explicit condition of all clear tasks in this suite.
        if session["group"]=="ask" or not session["verdict"]["saved"]:continue
        i=session["project"]
        observations=t.api.public_calls(read(t.BASE/str(i)/"app.ons"))
        v=session["verdict"]
        assert v["observed"]==v["compiled"]
        assert len(v["original"])==len(v["compiled"])==len(observations)+1
        ids=[identity for label,identity in observations]
        changed=[a!=b for a,b in zip(v["original"][1:],v["observed"][1:],strict=True)]
        index=len(tasks)
        tasks.append((ids,changed,1,"성공(1)" if sum(changed)==1 else '실패("E_CHANGED_COUNT")'))
        rows.append(dict(index=record_index,task=index,case=i+1,arm=session["arm"],seed=session["seed"],
                         group=session["group"],correct=v["complete"],changed=changed))
    assert len(tasks)<=128
    args=[]
    for names,bits,count,want in tasks:
        args.extend(["--case",ENTRY,"--arg",compact(names),"--arg",compact(bits),"--arg",str(count)])
    results=json.loads(cli("run-many",IMAGE,"--expect",digest(IMAGE),*args))["results"]
    assert [r["value"] for r in results]==[x[-1] for x in tasks]
    summary={g:{arm:dict(saved=0,correctHeld=0,wrongHeld=0,wrongPassed=0,correctPassed=0)
                for arm in t.ARMS} for g in ("open","located")}
    for row in rows:
        counters=summary[row["group"]][row["arm"]]
        counters["saved"]+=1
        row["held"]=results[row["task"]]["value"]!="성공(1)"
        counters[("correct" if row["correct"] else "wrong")+("Held" if row["held"] else "Passed")]+=1
    return dict(format="omnis-observed-count/1",modelCalls=0,afterTrial=True,input=digest(t.LOG),
                rule=digest(RULE),image=digest(IMAGE),checks=len(tasks)-len(rows),groups=summary,rows=rows)
if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    record="--record" in sys.argv
    data=check(record)
    p=OUT/"scope.json"
    if record and not p.exists():seal(p,data)
    assert read(p)==data
    print("PASS",data["groups"])
