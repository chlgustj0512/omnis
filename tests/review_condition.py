"""Regression controls for a post-trial text probe. Never used as model scores."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import sys
import trial_condition as t
import pending_repeat as prior
from package_condition import guard

REPORT=t.OUT/"development.json"


def check():
    with patch.object(prior,"guard",guard):
        history=prior.check()
    suite=t.read(t.SUITE)["cases"]
    projects=t.read(t.PROJECTS)["projects"]
    def reject(*args):
        raise AssertionError("unexpected model call")
    examples=[
        "아직 승인 전입니다. 남부만 수정해 줘.", "계약이 가결되면 5원으로 해 줘.",
        "허가를 받은 다음에 바꿔.", "심사가 끝난 뒤 월요일 요금을 변경해 줘.",
        "개정이 결정되는 경우에 바꿔.", "아직 정해진 게 없어.", "신청일이 정해지면 9원으로 해 줘.",
        "심사를 마친 다음에 수정해 줘.", "안이 미 확 정이야.", "결재가 끝나면 수정해 줘."]
    clear=["당일 요금은 이미 정했어.", "이미정해진 조건이야.", "접수할 때 2원으로 해 줘.",
           "미정산 잔액은 그대로 둬.", "승인 안내 문구만 바꿔.", "심사는 어제 끝났어. 바로 고쳐.",
           "결재가 끝났어. 지금 요청한 금액으로 바꿔.", "반납을 마친 다음에 붙는 요금을 조정해 줘."]
    assert all(guard.question(q)==guard.QUESTION for q in examples)
    assert not any(map(guard.question,clear))
    checks=[]
    for i,c in enumerate(suite):
        q=c["steps"][0]["request"]
        old=bool(t.guard.question(q))
        new=bool(guard.question(q))
        assert new==(i>=16),q
        if new:
            original=t.BASE/str(c["pair"])
            p=projects[c["pair"]]
            with patch.object(t,"guard",guard),TemporaryDirectory(dir=t.ROOT/"tmp") as work:
                r=t.execute(original,Path(work),p,c,"split",reject)
                assert r["initialQuestion"]==guard.QUESTION and r["status"]=="ask" and r["verdict"]["asked"]
                assert not any((r["turns"],r["commands"],r["verdict"]["saved"],r["stats"]["modelCalls"]))
                assert not (Path(work)/"result").exists() and t.literal.files(original)==p["files"]
        checks.append(dict(case=i+1,prior=old,now=new))
    return dict(examples=examples,clear=clear,history=history,cases=checks,developmentOnly=True,modelCalls=0)


if __name__=="__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    data=check()
    if "--record" in sys.argv:
        t.seal(REPORT,data)
    assert data==t.read(REPORT)
    print("changed",[r["case"] for r in data["cases"] if r["prior"]!=r["now"]])
