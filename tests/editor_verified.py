"""Replay archived responses on a fresh binary, without re-labelling their historical costs."""
import sys
from contextlib import redirect_stdout
from io import StringIO
from unittest.mock import patch
from build_verified import BASE,BIN,ROOT,digest
from check_frames import read,driver
import trial_condition as t
import count_condition as counts
import check_recall as grading
from count_separate import divide

SOURCE="0071f6197118612fc2c092534297857611e74975d3dab3f16b69460ea1bb8b20"


def audit(replay=False):
    proof=t.OUT/"verification.json"
    assert digest(proof)==SOURCE
    for name,value in read(proof)["files"].items():
        assert digest(ROOT/name)==value,name
    assert divide({"input":42,"ms":78},0) is None
    original=counts.count()
    assert original==read(t.OUT/"accounting.json")
    assert len(original["sessions"])==128 and original["responses"]==257
    controls=read(t.OUT/"controls.json")
    if replay:
        inputs=t.inspect()
        with patch.object(t,"inspect",return_value=inputs),patch.object(grading,"t",t),\
             patch.multiple(t.f,EXE=BIN,BEFORE=BIN),patch.object(t.meter,"capture",side_effect=AssertionError):
            with redirect_stdout(StringIO()) as log:
                t.play(False)
            assert len(log.getvalue().splitlines())==128
            assert grading.controls()==controls
    groups={}
    for name in ("open","located","ask"):
        groups[name]={}
        for arm in t.ARMS:
            rows=[r for r in original["sessions"] if r["group"]==name and r["arm"]==arm]
            g=original["groups"][name][arm]
            n=sum(r["ok"] for r in rows)
            assert len(rows)==g["count"] and n==g["done"]
            for k in ("input","output","tools","modelCalls","builds","native","ms","denied","retries"):
                total=round(sum(r["stats"][k] for r in rows),3)
                assert total==g["totals"][k]
                assert g["perSuccess"][k]==round(total/n,4)
            groups[name][arm]={k:g[k] for k in ("done","count","wrong","totals","failed","perSuccess","byTask")}
    return dict(binary=digest(BIN),originalRun=SOURCE,replaySessions=128,recordedResponses=257,newModelCalls=0,
                controls={k:controls[k] for k in ("allowed","wrongRole","contractTests")},
                historicalCostsOnly=True,groups=groups)


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    result=audit(True)
    path=BASE/"editor.json"
    if "--record" in sys.argv:
        driver.sealed(path,result)
    assert read(path)==result
    print("PASS",result["replaySessions"],result["controls"])
