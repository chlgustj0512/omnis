"""Check the fixed protocol and source chain, actual call ledger, outcomes, report and trial-only kit."""
from pathlib import Path
import re,sys
import trial_clauses as t
from trial_clauses import OUT,ROOT,read,digest,seal
import page_clauses as page
import package_clauses as kit
import count_clauses,analysis_clauses

PROOF=OUT/"verification.json"
DOC=ROOT/"docs/implementation/AI-EDIT-120.md"


def verify():
    cfg=t.protocol()
    for src,h in read(t.prev.OUT/"verification.json")["files"].items():
        assert digest(ROOT/src)==h,src
    for src,h in cfg["files"].items():
        assert digest(ROOT/src)==h,src
    data=count_clauses.count()
    assert data==read(OUT/"accounting.json")
    assert len(data["sessions"])==80 and len(data["paired"])==40
    result=analysis_clauses.inspect()
    assert result==read(OUT/"analysis.json")
    assert page.render()==page.VIEW.read_bytes()
    assert read(OUT/"screen.json")==dict(cases=20,sessions=80,widths=[360,1080],external=0,view=digest(page.VIEW))
    demo=kit.check()
    assert demo["developmentOnly"] and not demo["stored"]
    for doc in [DOC,t.PLAN]:
        for link in re.findall(r"\]\((.*?)\)",doc.read_text("utf8")):
            target=(doc.parent/link).resolve()
            assert target==PROOF or target.is_file(),target
    assets=[DOC,kit.UI,ROOT/"tests/preview_delivery.py",ROOT/"tests/count_separate.py",
            ROOT/"tests/page_guide.py",ROOT/"tests/page_grounding.py",
            ROOT/"tests/package_guide.py",ROOT/"src/tools/preview/ask.py",
            *Path(__file__).parent.glob("*_clauses.py"),*OUT.rglob("*")]
    files={p.relative_to(ROOT).as_posix():digest(p) for p in assets if p.is_file() and p!=PROOF}
    return dict(format="omnis-clauses-evidence/1",files={**cfg["files"],**files},sessions=80,
                model=cfg["hash"],responses=data["responses"],accounting=data["groups"],
                outcomes=result["summary"],preview=digest(kit.ZIP))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=verify()
    if "--record" in sys.argv:
        seal(PROOF,data)
    assert data==read(PROOF)
    print("PASS",data["sessions"],data["responses"],len(data["files"]),digest(PROOF))
