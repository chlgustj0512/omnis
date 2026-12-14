"""Verify the precommit, model payloads, outcomes, published preview, page and source inventory."""
import re
import sys
from pathlib import Path
import trial_guide as t
from trial_guide import ROOT, OUT, read, digest, seal
import page_guide as page
import package_guide as kit
import count_guide
import contract_guide


def verify():
    cfg=t.protocol()
    previous=t.prior.OUT/"verification.json"
    for f,h in read(previous)["files"].items():
        assert digest(ROOT/f)==h,f
    totals=count_guide.tally()
    assert totals==read(OUT/"audit.json")
    assert page.VIEW.read_bytes()==page.render()
    assert read(OUT/"screen.json")==dict(widths=[360,1080],cases=20,external=0,view=digest(page.VIEW),sessions=80)
    assert contract_guide.audit()==read(OUT/"contract.json")
    development=contract_guide.demo(False)
    assert development["developmentOnly"] and development["report"]["verdict"]["complete"]
    assert [r["accepted"]["tool"] for r in development["calls"]]==["list","edit"]
    package=kit.verify()
    doc=ROOT/"docs/implementation/AI-EDIT-118.md"
    for path in (doc,t.PLAN):
        for link in re.findall(r"\]\((.*?)\)",path.read_text("utf8")):
            target=(path.parent/link).resolve()
            assert target==OUT/"verification.json" or target.is_file(),target
    paths=[doc,Path(__file__),*(ROOT/"tests").glob("*_guide.py"),*t.SRC.glob("*"),*OUT.rglob("*"),
           ROOT/"tests/test_reach.py",ROOT/"tests/page_grounding.py"]
    files={p.relative_to(ROOT).as_posix():digest(p) for p in paths if p.is_file() and p.name!="verification.json"}
    return dict(format="omnis-guide-evidence/1",previous=digest(previous),files={**cfg["files"],**files},
                model=cfg["hash"],sessions=totals["sessions"],responses=totals["responses"],zip=package["zip"],
                summary=read(OUT/"accounting.json")["results"])


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=verify()
    path=OUT/"verification.json"
    if "--record" in sys.argv:
        seal(path,data)
    assert data==read(path)
    print("PASS",len(data["files"]),digest(path))
