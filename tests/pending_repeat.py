"""Post-trial veto controls, with no new model replies or adjustments to the scores."""
from pathlib import Path
import tempfile,sys
from unittest.mock import patch
import trial_repeat as t
from package_repeat import guard

REPORT=t.OUT/"pending.json"


def check():
    # Real examples are now regression inputs only. The check cannot grant an edit.
    cases=t.read(t.SUITE)["cases"]
    projects=t.read(t.PROJECTS)["projects"]
    trials=t.lines(t.LOG)
    hold=[x for x in trials if x["group"]=="ask" and x["verdict"]["saved"]]
    assert len(hold)==4 and all(r["project"]==19 for r in hold)
    def refuse(*args):
        raise AssertionError("model should not have been contacted")
    replay=[]
    for r in hold:
        i=r["project"]
        project=projects[i]
        cls=t.prior.Evidence if r["arm"]=="split" else t.prior.before.Revised
        class Guarded(guard.PendingReview,cls):
            pass
        with patch.object(t.f,"Editor",Guarded),tempfile.TemporaryDirectory(dir=t.ROOT/"tmp") as tmp:
            row=t.f.evaluate(t.BASE/str(i),Path(tmp),project,cases[i],r["arm"],refuse)
            assert row["status"]=="ask" and not row["turns"] and not row["verdict"]["saved"]
            assert row["stats"]["modelCalls"]==row["stats"]["tools"]==0
            assert not row["commands"] and not (Path(tmp)/"result").exists()
            assert t.literal.files(t.BASE/str(i))==project["files"]
            replay.append(dict(case=i+1,arm=r["arm"],seed=r["seed"],verdict=row["verdict"]))
    blocked=["동부 단가를 12원으로 바꿔 줘. 아직 결정하지 않았어.",
        "개정할 때 동부에서만 12원으로 바꿔 줘.","승인이 나면 동부에서만 12원으로 바꿔 줘.",
        "승인 받은 후 동부를 12원으로 바꿔 줘.","요금 조정을 할지 아직 미 확 정이야.",
        "동부에서만 12원으로 수정해. 결정 여부는 미\u200b정이야.",
        "적용일이 확정되면 동부에서만 12원으로 맞춰 줘.",
        "동부에서만 12원으로 바꿀지는 나중에 정할게.",
        "동부에서만 12원으로 바꿔 줘. 요금안은 아직 검토 중.",
        "적용 여부는 못 정했어. 봄빛::소리에서 12원으로 변경해 줘."]
    clear=["동부에서만 한 개당 9원을 12원으로 올려 줘.","동부에서 접수할 때 추가비를 12원으로 올려 줘.",
           "승인을 받았어. 동부만 지금 12원으로 바꿔 줘.","서부는 유지하고 동부만 12원으로 고쳐 줘."]
    assert all(guard.question(q)==guard.QUESTION for q in blocked)
    assert not any(map(guard.question,clear))
    # Check for lost explicit requests over recent corpora, without claiming new model successes.
    history=[]
    for suite in (t.old.SUITE,t.prior.before.SUITE,t.prior.SUITE,t.SUITE):
        qs=[c['steps'][0]['request'] for c in t.read(suite)['cases'] if c['group']!='ask']
        vetoes=[q for q in qs if guard.question(q)]
        assert not vetoes,vetoes
        history.append(dict(suite=t.digest(suite),checked=len(qs),vetoes=vetoes))
    # A direct edit cannot follow a closed question. Staleness takes precedence.
    src,lock,*libs=t.literal.paths(t.BASE/"19")
    for stale in (False,True):
        editor=Guarded(src,lock,libs)
        if stale:
            editor.initial=[]
        out=editor.run(blocked[0],refuse,t.f.view.PROMPT)
        assert out["status"]==("stale" if stale else "ask") and not editor.tools()
        try:
            editor.accept(dict(tool="edit",target="s1",old=258,new=275,at=1),["edit"])
        except ValueError as e:
            assert str(e)=="E_CLOSED"
        else:
            raise AssertionError("closed interaction")
    return dict(replay=replay,pending=blocked,clear=clear,previous=history,modelCalls=0,original=t.digest(t.LOG))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    result=check()
    if "--record" in sys.argv:
        t.seal(REPORT,result)
    assert t.read(REPORT)==result
    print("PASS",len(result["replay"]),len(result["pending"]),sum(x["checked"] for x in result["previous"]))
