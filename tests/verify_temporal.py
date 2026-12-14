"""Reconstruct the paired accounting and the link between additional reads and outcomes."""
from pathlib import Path
from collections import Counter
import sys,re
import trial_temporal as t
from trial_temporal import OUT,ROOT,read,digest,seal
import analysis_temporal as analysis
import page_temporal as page
import package_temporal as kit

PROOF=OUT/"verification.json"
DOC=ROOT/"docs/implementation/AI-EDIT-121.md"


def verify():
    cfg=t.protocol()
    assert cfg==read(t.LOCK)
    data=t.count()
    assert data==read(OUT/"accounting.json")
    assert len(data["sessions"])==80 and len(data["paired"])==40
    assert data["responses"]==len(t.lines(t.RESPONSES))
    results=analysis.inspect()
    assert results==read(OUT/"analysis.json")
    cases=read(t.SUITE)["cases"]
    assert sum(len(c["allow"])>1 and c["group"]=="open" for c in cases)==6
    for a in t.ARMS:
        events=Counter()
        for r in t.lines(t.LOG):
            if r["arm"]!=a or r["group"]!="open":
                continue
            actions=[(x["action"] or {}).get("tool") for x in r["turns"]]
            events["success"]+=r["verdict"]["complete"]
            if "source" in actions:
                events["source"]+=1
                events["sourceComplete"]+=r["verdict"]["complete"]
            assert all("앞서확인한후보" not in m["result"] for m in r["turns"])
        assert events["success"]==data["groups"]["open"][a]["done"]
        group=[v for v in results["sessions"] if v["case"]<=12 and v["arm"]==a and v["sourceAfterOffer"]]
        assert events["source"]==len(group)
        assert events["sourceComplete"]==sum(v["outcome"]=="complete" for v in group)
    # A post-trial diagnosis only. Do not alter the actual request or its score.
    q=cases[6]["steps"][0]["request"]
    p=read(t.PROJECTS)["projects"][6]
    roles=["앱::"+s for s in p["roles"]]
    assert not t.revised.resolve(q,roles,[]) and t.revised.KEEP.findall(q)==["더해지"]
    assert t.revised.resolve(q.replace("더해지는","받는"),roles,[])[0]==roles[cases[6]["side"]]
    assert page.render()==page.VIEW.read_bytes()
    assert read(OUT/"screen.json")==dict(cases=20,sessions=80,widths=[360,1080],external=0,view=digest(page.VIEW))
    demo=kit.check()
    assert demo["developmentOnly"] and demo["modelCalls"]==0 and not demo["review"]["saved"]
    for doc in [DOC,t.PLAN]:
        for link in re.findall(r"\]\((.*?)\)",doc.read_text("utf8")):
            target=(doc.parent/link).resolve()
            assert target==PROOF or target.is_file(),target
    assets=[DOC,kit.RECALL,ROOT/"tests/test_source_evidence.py",*Path(__file__).parent.glob("*_temporal.py"),*OUT.rglob("*")]
    files={p.relative_to(ROOT).as_posix():digest(p) for p in assets if p.is_file() and p!=PROOF}
    return dict(format="omnis-temporal-evidence/1",files={**cfg["files"],**files},sessions=80,
                model=cfg["hash"],responses=data["responses"],accounting=data["groups"],
                outcomes=results["summary"],preview=digest(kit.ZIP))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data=verify()
    if "--record" in sys.argv:
        seal(PROOF,data)
    assert data==read(PROOF)
    print("PASS",data["sessions"],data["responses"],len(data["files"]),digest(PROOF))
