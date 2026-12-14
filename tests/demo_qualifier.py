"""Off-trial demo. Evaluate two real copies on the exact same input grid."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import trial_qualifier as trial
from trial_qualifier import ROOT,BUILD,OUT,digest,driver,read
from test_basis import command
from check_batch import many

DEMO=trial.previous.previous.BASE/"0"
QUESTIONS=["녹음은 대여 일수와 관계없이 마이크 한 대당 1010원에서 970원으로 내려 줘.",
           "녹음은 마이크 한 대당 하루마다 1010원에서 970원으로 내려 줘."]
FN=["앱::녹음견적","앱::방송견적"]
DEST=OUT/"demo.json"


def collect(source,kit,tmp):
    exe=kit/"omnis.exe"
    original=tmp/"original.obc"
    params=trial.run.anchor.core.flags(source)
    proc=subprocess.run([exe,"build",params[0],original,*params[1:]],capture_output=True,
                        stdin=subprocess.DEVNULL,timeout=40,env=dict(os.environ,PATH=""))
    assert proc.returncode==0 and not proc.stderr,proc.stderr
    images=[original]
    changes=[]
    for j,q in enumerate(QUESTIONS):
        before=command(source,q,kit=kit)
        assert before["status"]=="review" and before["intent"]["rule"]==[2,4][j]
        if j==0:
            cond=before["evidence"]["condition"]
            assert (cond["active"],cond["ignored"])==("마이크 한 대당","대여 일수와 관계없이")
            bad=tmp/"거절"
            wrong=command(source,QUESTIONS[1],"--expect",before["proof"]["key"],"--out",bad,kit=kit)
            assert wrong["status"]=="error" and not bad.exists()
        dest=tmp/f"copy{j}"
        saved=command(source,q,"--expect",before["proof"]["key"],"--out",dest,kit=kit)
        assert saved["status"]=="saved" and saved["review"]==before["review"]
        assert saved["review"]["checksPassed"] and saved["evidence"]==before["evidence"]
        change,=saved["review"]["plan"]["changes"]
        assert change["alias"]=="달빛" and change["function"]=="집계"
        assert change["old"]=="1010" and change["new"]=="970"
        changes.append(change["literalPath"])
        images.append(dest/"program.obc")
    assert changes[0]!=changes[1]
    cases=[(name,[str(x),str(y)]) for x in range(1,6) for y in range(1,6) for name in FN]
    runs=[many(image,cases,exe=exe) for image in images]
    table=[]
    for i,(name,inputs) in enumerate(cases):
        x,y=map(int,inputs)
        values=[int(run[i]["value"]) for run in runs]
        n=1010*(2+x+y+x*y)
        if name==FN[0]:
            assert values==[n,n-40*x,n-40*x*y]
            table.append(dict(x=x,y=y,amount=values))
        else:
            assert values==[n,n,n]
    return dict(grid=table,questions=QUESTIONS,images=[digest(p) for p in images],
                changes=changes,protected=FN[1],evaluations=sum(map(len,runs)))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        value=collect(DEMO,BUILD,Path(d))
    if "--record" in sys.argv:
        driver.sealed(DEST,value)
    assert read(DEST)==value
    print("PASS",value["evaluations"],value["grid"][7])
