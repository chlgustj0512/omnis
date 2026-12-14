"""Post-trial audit. Count observable fields, never infer a replacement or change a score."""
from collections import Counter
from decimal import Decimal
import sys

from trial_echo import ARMS, LOG, OUT, digest, lines, read, seal

FILE = OUT / "refusals.json"


def audit():
    scores = read(OUT / "scores.json")
    rows = {}
    errors = []
    for i, (run, row) in enumerate(zip(lines(LOG), scores["sessions"], strict=True), 1):
        key = (run["project"] + 1, run["seed"], run["arm"])
        assert key == (row["case"], row["seed"], row["arm"])
        if run["group"] != "open":
            continue
        assert row["group"] == "open" and key not in rows
        rows[key] = row
        listed = {}
        for j, step in enumerate(run["history"], 1):
            action, response = step["action"], step.get("response", {})
            if "값목록" in response:
                listed = {item["site"]: item["값"] for item in response["값목록"]}
            if action.get("tool") != "edit" or "error" not in response:
                continue
            assert response["error"] == "E_PATCH"
            bad_old, unchanged, statements = [], [], []
            for item in action["changes"]:
                site = item["site"]
                if item["old"] != listed[site]:
                    bad_old.append(site)
                if item["new"] == listed[site]:
                    unchanged.append(site)
                if any(item[k].startswith(("return value:", "const name:")) for k in ("old", "new")):
                    statements.append(site)
            assert bad_old or unchanged
            kind = "statement" if statements else "differentOld" if bad_old else "unchanged"
            errors.append(dict(session=i, turn=j, case=key[0], seed=key[1], arm=key[2],
                               differentOld=bad_old, unchanged=unchanged, statement=statements, kind=kind))
    counts = {a: dict(Counter(x["kind"] for x in errors if x["arm"] == a)) for a in ARMS}
    assert counts == {"focus": {"differentOld": 2, "unchanged": 2},
                      "split": {"differentOld": 2, "unchanged": 2, "statement": 6}}
    for a in ARMS:
        assert sum(counts[a].values()) == scores["groups"]["open"]["arms"][a]["totals"]["denied"]
    pairs = sorted({(x["case"], x["seed"]) for x in errors if x["statement"]})
    assert pairs == [(5, 17), (6, 17), (8, 17)]
    totals = {}
    for arm, suffix in (("focus", ["ask"]), ("split", ["edit", "edit", "list"])):
        subset = [rows[c, s, arm] for c, s in pairs]
        assert all(x["actions"] == ["list", "source", *suffix] and not x["ok"] for x in subset)
        totals[arm] = {}
        for field in ("input", "output", "tools", "retries", "builds", "ms"):
            n = sum(Decimal(str(x["stats"][field])) for x in subset)
            totals[arm][field] = float(n) if field == "ms" else int(n)
    return dict(log=digest(LOG), postHoc=True, counts=counts, details=errors,
                statementPairs=[list(p) for p in pairs], pairCosts=totals)


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    doc = audit()
    if "--record" in sys.argv and not FILE.exists():
        seal(FILE, doc)
    assert read(FILE) == doc
    print("PASS", doc["counts"], doc["pairCosts"])
