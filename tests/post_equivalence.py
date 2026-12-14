"""The repeated tasks below are a veto regression, not a second held-out score."""
from trial_equivalence import *
with patch.object(sys,"path",[str(TOOLS),*sys.path]),patch.object(sys,"dont_write_bytecode",True):
    import omnis_checked_alternatives as guarded

def test():
    assert guarded.engine==policy
    for q in ("손님 한 명이 한 달 지낼 때마다","도서 한 권을 하루 빌릴 때마다","대여한 차 한 대를 한 시간 쓸 때마다",
              "박스당 한 달 보관료","per box per month","one chair for each week","인원당 시간당"):
        assert guarded.conflict(q),q
    for q in ("교재 한 권을 살 때마다","per box","인원이 한 명 늘어날 때마다","한 번만 적용"):
        assert not guarded.conflict(q),q
    assert not guarded.conflict("식당 테이블당 비용",["앱::식당요금","앱::배달요금"])
    _,cs=inspect_suite()
    old={r["index"]:r for r in map(json.loads,LOG.read_bytes().splitlines())if r["arm"]=="clauses"}
    rows=[]
    for i,c in enumerate(cs):
        original=policy.inspect
        def dispatch(*args):
            with patch.object(policy,"inspect",original):return guarded.inspect(*args)
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w,patch.object(policy,"inspect",dispatch):
            r=episode(BASE/str(i),Path(w),c,"clauses","none",None)
        if old[i]["check"]["complete"]:assert old[i]["check"]==r["check"]
        if r["check"]["saved"]:assert r["check"]["complete"]
        rows.append(dict(index=i,group=c["group"],before=old[i]["status"],after=r["status"],
                         reason=r["result"].get("reason"),wasWrong=old[i]["check"]["saved"]and not old[i]["check"]["complete"],
                         correct=r["check"]["complete"],saved=r["check"]["saved"]))
    return dict(heldOut=False,source=digest(LOG),veto=digest(TOOLS/"omnis_checked_alternatives.py"),rows=rows)
if __name__=="__main__":
    assert __debug__
    r=test()
    if "--record"in sys.argv:save("guard",r)
    assert r==read(OUT/"guard.json")
    print([x for x in r["rows"]if x["after"]!=x["before"]])
