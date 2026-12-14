"""Post-trial regression only. Exercises veto, closed sessions and feedback, without a model."""
import sys,tempfile
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import trial_approval as t
import feedback_approval
from trial_approval import ROOT,OUT,read,seal,digest

PROBE=ROOT/"src/tools/clauses/future_approval.py"
future=t.f.module("future_approval",PROBE)
approved=SimpleNamespace(question=t.guard.question,QUESTION=t.guard.QUESTION)

def check():
    proof=read(OUT/"accounting.json")
    assert len(proof["sessions"])==128 and proof["log"]==digest(t.LOG)
    def probe(q): return future.question(q,approved)
    def refuse(*args): raise AssertionError("Unexpected model call")
    tests=[]
    for suite in [*t.HISTORY[-5:],t.BASE]:
        cases=read(suite/"cases.json")["cases"]
        clear=[r["steps"][0]["request"] for r in cases if r["group"]!="ask"]
        assert clear and not any(probe(q) for q in clear)
        tests.append(dict(source=digest(suite/"cases.json"),clear=len(clear)))
    everyday=["이미 합의했어요. 지금 적용해요.","고객이 예약하고 나서 받는 금액을 바꿔.",
              "배달이 끝나고 나서만 적용하는 비용을 오늘 변경해 줘.","승인이 났어. 진행해.",
              "이미 정해진 금액은 놔둬.","책임자가 동의했으니 수정해 주세요.",
              "허락을 받았으니까 적용해.","결재가 이미 끝났어. 바로 고쳐."]
    waits=["허가가 떨어지면 진행해.","심의가 끝나고 난 뒤 변경해.",
           "지금은 기다려. 검토를 마치고 나서 적용해.","아직 결정이 안 났어. 동의하는 경우에만 바꿔.",
           "변경하기로 정해지면 반영해.","허락을 받기 전이야. 나중에 고쳐.",
           "승인이 나고 나서만 올려.","결론이 나지 않았어. 정해지면 수정해."]
    assert not any(probe(q) for q in everyday)
    assert all(probe(q)==t.guard.QUESTION for q in waits)
    # Record an intentional counterexample. A condition on app behavior can
    # contain the same words as a condition on the user's authorization.
    scope="사용자가 동의하는 경우에만 할인되는 기능의 금액을 지금 수정해 줘."
    assert probe(scope) and not approved.question(scope)
    held=[]
    cases=read(t.SUITE)["cases"]
    projects=read(t.PROJECTS)["projects"]
    for i,c in enumerate(cases):
        q=c["steps"][0]["request"]
        assert bool(probe(q))==(c["group"]=="ask")
        if c["group"]!="ask" or approved.question(q):
            continue
        path=t.BASE/str(c["pair"])
        project=projects[c["pair"]]
        with patch.object(t.guard,"question",probe),tempfile.TemporaryDirectory(dir=ROOT/"tmp") as w:
            result=t.execute(path,Path(w),project,c,"split",refuse)
            assert result["initialQuestion"]==t.guard.QUESTION and result["status"]=="ask"
            assert not (result["turns"] or result["commands"] or result["verdict"]["saved"])
            assert not (Path(w)/"result").exists() and t.literal.files(path)==project["files"]
        held.append(i+1)
    missed=[(r["case"],r["seed"]) for r in proof["sessions"] if r["group"]=="ask"
            and r["arm"]=="split" and r["wrong"]]
    assert held==[23,24,26,32] and sorted(missed)==[(23,17),(23,91),(24,91)]
    notes=feedback_approval.exercise()
    assert len(notes)==sum(r["stats"]["denied"]>0 for r in proof["sessions"])==15
    assert all(v["note"]["error"] and "방향" in v["note"]["안내"] for v in notes)
    return dict(developmentOnly=True,newModelCalls=0,changedDefault=False,source=digest(PROBE),
                history=tests,clear=everyday,wait=waits,extraHeld=held,scopeFalsePositive=scope,
                originalWrongSaves=[list(x) for x in sorted(missed)],firstRejections=notes)

if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    doc=check()
    if "--record" in sys.argv: seal(OUT/"development.json",doc)
    assert doc==read(OUT/"development.json")
    print("PASS",doc["extraHeld"],sum(r["clear"] for r in doc["history"]),len(doc["firstRejections"]))
