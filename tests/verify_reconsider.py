"""Independently account for both frozen cohorts. Eval-only evidence; no model access."""
import json
import re
import sys
from decimal import Decimal
from pathlib import Path

import trial_reconsider as first
import trial_labels as second
import score_reconsider as score
import page_reconsider as page
from trial_reconsider import ROOT, digest, driver, lines, read

VER = second.OUT / "verification.json"
DOC = ROOT / "docs/implementation/AI-EDIT-108-109.md"


def recalculate(trial):
    stats = read(trial.OUT / "trial.json")
    assert stats == score.score()
    projects, cases = read(trial.PROJECTS)["projects"], read(trial.SUITE)["cases"]
    rows, calls = lines(trial.LOG), lines(trial.RESPONSES)
    checked = read(trial.OUT / "recheck.json")
    assert [c["id"] for c in checked["records"]] == [r["identity"] for r in rows if r["saved"]]
    assert all(c["matchedStates"] == 7 for c in checked["records"])
    result = {}
    for arm in trial.ARMS:
        records = [r for r in rows if r["route"] == arm and r["group"] == "single"]
        assert sorted(r["project"] for r in records) == [i for i, c in enumerate(cases) if c["group"] == "single"]
        replies = [c for c in calls if c["route"] == arm and cases[c["project"]]["group"] == "single"]
        def total(pool):
            assignments = {r["project"] for r in pool}
            subset = [a for a in replies if a["project"] in assignments]
            return dict(inputTokens=sum(a["reply"]["input"] for a in subset),
                        outputTokens=sum(a["reply"]["output"] for a in subset), modelCalls=len(subset),
                        retries=sum(a["turn"] == 2 for a in subset), lookups=sum(a["turn"] == 1 for a in subset),
                        includingSetupCalls=sum(len(r["calls"]) + projects[r["project"]]["setup"]["calls"] for r in pool),
                        includingSetupMs=float(sum(Decimal(str(r["ms"])) +
                                                   Decimal(str(projects[r["project"]]["setup"]["ms"])) for r in pool)))

        metrics = stats["groups"]["single"][arm]
        combined = total(records)
        assert all(metrics["totals"][k] == v for k, v in combined.items())
        count = sum(r["complete"] for r in records)
        assert count == metrics["success"] and metrics["rate"] == count / len(records)
        if count:
            for k, value in combined.items():
                assert abs(metrics["perSuccess"][k] - value/count) < 0.00051
        else:
            assert metrics["perSuccess"] is None

        first_roles, first_rules, coverage, restored, alternatives = [], [], [], [], []
        for row in records:
            i = row["project"]
            c = projects[i]
            job, = cases[i]["steps"]
            role = "앱::" + c["roles"][job["side"]]
            selected = row["trace"]["first"]
            if selected.get("role") == role:
                first_roles.append(i)
            if selected.get("rule") == job["index"] + 1:
                first_rules.append(i)
            if role.endswith("견적"):
                coverage.append(i)
                if row["complete"]:
                    restored.append(i)
            if row["complete"]:
                assert row["saved"] and row["behavior"] and row["scope"]
                assert row["choice"]["role"] == role and row["choice"]["rule"] == job["index"] + 1
                if job["index"] == c["equal"]:
                    alternatives.append(i)
        result[arm] = dict(firstRole=sorted(first_roles), firstRule=sorted(first_rules),
                           shortened=sorted(coverage), shortenedDone=sorted(restored),
                           multipleLocationsDone=sorted(alternatives), totals=combined,
                           failedIncludingSetup=total([r for r in records if not r["complete"]]))
    return result


def verify(deep):
    assert first.read(first.LOCK) == first.protocol()
    assert second.read(second.LOCK) == second.protocol()
    assert digest(first.LOCK) == "45cb07a81f3d8cb8678120987ee9f947a001492d4c9d7d36be2f11e5aeb3f58c"
    assert digest(second.LOCK) == "1526a1696a35a5aa2fc6109333ffb7b761f4b0c955b759741af0211cd5b0d751"
    # The two modules temporarily share a harness; capture both identities outside that context.
    old = recalculate(first)
    if deep:
        first.play(False)
        assert read(first.OUT / "recheck.json") == score.recheck()
    with second.experiment():
        new = recalculate(second)
        if deep:
            first.play(False)
            assert read(second.OUT / "recheck.json") == score.recheck()
    assert page.PAGE.read_bytes() == page.render()
    assert read(second.OUT / "screen.json") == dict(page=digest(page.PAGE), tasks=28, widths=[360, 1080], external=0)
    for path in [DOC, first.PLAN, second.PLAN, ROOT / "docs/implementation/AI-EDIT-REVIEW.md", ROOT/"README.md"]:
        text = path.read_text("utf8")
        if path.name == "README.md":
            text = text.split("## ", 2)[1]
        if path.name == "AI-EDIT-REVIEW.md":
            text = text.split("## 2-3-1-107")[0]
        for link in re.findall(r"\]\((.*?)\)", text):
            assert (path.parent/link).resolve().is_file() or (path.parent/link).resolve() == VER, link
    paths = [p for trial in (first, second) for p in trial.OUT.rglob("*") if p.is_file() and p != VER]
    paths.extend([Path(__file__), Path(page.__file__), page.TEMPLATE, DOC])
    return dict(format="omnis-paired-edit-check/1", primary={"108": old, "109": new},
                hashes={p.relative_to(ROOT).as_posix(): digest(p) for p in sorted(paths)})


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    result = verify("--deep" in sys.argv)
    if "--record" in sys.argv:
        driver.sealed(VER, result)
    assert result == read(VER)
    print("PASS", digest(VER), len(result["hashes"]), json.dumps(result["primary"]["109"]))
