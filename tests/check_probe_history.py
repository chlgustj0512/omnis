"""Preserve and replay each expression trial against the newly built executable."""
from trial_probes import *
import audit_literals
def check():
    prev=get("previous/manifest")
    assert digest(PRIOR/"verification.json")==prev["prior"]
    v=last.get("verification")
    assert digest(BEFORE)==v["binary"]!=digest(EXE)==digest(ROOT/"build/probes/omnis.exe")
    assert set(prev["files"])=={"build-portable.ps1","src/bootstrap/portable/renew.inc","src/bootstrap/portable/project_items.inc"}
    for k,h in v["sourceSha256"].items():
        src=ROOT/k
        if k in prev["files"]:
            assert prev["files"][k]==h
            src=OUT/"previous"/k
        assert digest(src)==h,k
    assert set(v["outputSha256"])=={p.relative_to(PRIOR).as_posix()for p in PRIOR.rglob("*")if p.is_file()and p!=PRIOR/"verification.json"}
    for k,h in v["outputSha256"].items():assert digest(PRIOR/k)==h,k
    return v
def replay():
    v=check()
    invoke=last.episode
    def run(*a):
        with patch.multiple(last,EXE=EXE),patch.object(last.ui,"HERE",OUT):
            return invoke(*a)
    with previous():
        with patch.multiple(last,report=lambda items:items,episode=run):
            rows=last.play(False)
        assert rows==[json.loads(s)for s in last.LOG.read_bytes().splitlines()]
        assert last.report(rows)==last.get("trial")
        assert audit_literals.calculate()==last.get("costs")
    return dict(previous=digest(PRIOR/"verification.json"),new=digest(EXE),
                sources=len(v["sourceSha256"]),outputs=len(v["outputSha256"]),episodes=len(rows),
                replies=sum(len(r["turns"])for r in rows),raw=digest(last.LOG))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    result=replay()
    if "--record"in sys.argv:save("history",result)
    assert result==get("history")
    print("PASS",result)
