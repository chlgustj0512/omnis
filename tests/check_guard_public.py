"""Recalculate the released 149 summary without access to model responses or secrets."""
from collections import Counter
from hashlib import sha256
import json
import re
from verify_shared import ROOT,KINDS,SEEDS,read,digest,audit,ARMS
import layouts_guard

OUT = ROOT/"output/guard-0.23"
BASE = OUT/"trial"
FILE = OUT/"verification.json"


def public_files():
    return [BASE/"protocol.json",BASE/"projects.json",BASE/"cases.json",
            *[OUT/name for name in (
                "checks.json","retry.json","historical.json","overlap.json","controls.json","blind.json","assessment.json",
                "review.json","scores.json","replay.json","display.json","시도기록.csv","비용표.md",
                "OMNIS_유지조건.html")],
            ROOT/"examples/review/자리요금.omni",ROOT/"src/stdlib/contracts/유지계약.omni",
            ROOT/"src/tools/guard_review.py",ROOT/"src/tools/bound_review.py",ROOT/"src/tools/guard_demo.py",
            ROOT/"docs/implementation/GUARD-PLAN.md",ROOT/"docs/implementation/AI-EDIT-149.md",
            ROOT/"tests/where_view.html",ROOT/"tests/verify_shared.py",
            *[ROOT/"tests"/(name+"_guard.py") for name in
              ("count","layouts","report","retry","smoke","test","trial","verify")],
            ROOT/"tests/check_guard_demo.py",ROOT/"tests/check_guard_public.py",
            ROOT/"tests/check_guards_native.py",ROOT/"tests/check_bound.py"]


def manifest():
    # Hash the published 0.23 sources, never execute them. Current editor
    # code and the current compiler are exercised separately by check_checkout.
    frozen = ROOT / "tests/fixtures/editor-0.23"
    names = {"src/tools/guard_review.py", "tests/smoke_guard.py",
             "tests/check_guards_native.py", "tests/check_guard_public.py"}
    result = {}
    for p in public_files():
        key = p.relative_to(ROOT).as_posix()
        result[key] = digest(frozen / (p.name + ".txt") if key in names else p)
    for folder, files in (("aim", ("aim_review", "alternative_review")),
                          ("where", ("aim_review", "alternative_review", "where_review"))):
        original = read(ROOT / "output" / (folder + "-0.23") / "verification.json")["files"]
        for name in files:
            assert digest(frozen / (name + ".py.txt")) == original[f"src/tools/{name}.py"]
    return result


def check(proof=None):
    if not __debug__: raise ValueError("Assertions required")
    if proof is None: proof = read(FILE)
    assert manifest()==proof["published"]
    assert proof["previous"]==digest(ROOT/"output/where-0.23/verification.json")
    info = audit(OUT)
    scores = read(OUT/"scores.json")
    protocol, projects, cases = (read(BASE/f) for f in ("protocol.json","projects.json","cases.json"))
    assert proof["protocol"]==scores["protocol"]==digest(BASE/"protocol.json")==projects["protocol"]
    assert digest(BASE/"projects.json")==cases["projects"]
    assert projects["builder"]==digest(ROOT/"tests/layouts_guard.py")
    assert digest(BASE/"cases.json")==scores["suite"]==read(OUT/"controls.json")["suite"]
    assert protocol["groups"]==Counter(KINDS) and protocol["seeds"]==list(SEEDS)
    assert protocol["prompts"]["focus"]==protocol["prompts"]["split"]
    assert info["sessions"]==protocol["trials"]==proof["sessions"]==48
    assert info["modelCalls"]==proof["receipts"]
    assert read(OUT/"review.json")["scores"]==digest(OUT/"scores.json")
    for session in scores["sessions"]:
        assert cases["cases"][session["case"]-1]["steps"]==[dict(request=session["request"])]
    for (source,p,c),stored,expected in zip(layouts_guard.make(),projects["projects"],cases["cases"],strict=True):
        assert sha256(source.encode()).hexdigest()==stored["files"]["app.omni"]
        assert p=={k:v for k,v in stored.items() if k not in ("revision","files")} and c==expected
    # The viewer must agree per attempt, including failures, not just on totals.
    page = OUT/"OMNIS_유지조건.html"
    assert digest(page)==read(OUT/"display.json")["view"]
    data, = re.findall(r"const D=(\{.*?\}), \$=id=>",page.read_text("utf8"))
    report = json.loads(data)
    assert report["metrics"]==info
    for shown,s in zip(report["records"],scores["sessions"],strict=True):
        assert all(shown[k]==v for k,v in s.items())
        assert len(shown["steps"])==s["stats"]["tools"]
    for group in protocol["groups"]:
        for arm in ARMS:
            shown = dict(report["summary"][group][arm]["scores"])
            entries = [r for r in report["records"] if r["group"]==group and r["arm"]==arm]
            for metric in ("totals","failed"):
                assert shown[metric].pop("candidate")==sum(
                    r["attempts"] for r in entries if metric=="totals" or not r["ok"])
            assert shown==scores["groups"][group]["arms"][arm]
    return info


if __name__=="__main__":
    print(check())
