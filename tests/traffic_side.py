"""Attribute observed costs to matched transcripts, without inferring causality."""
from collections import Counter
from decimal import Decimal
import sys
from trial_side import OUT, ARMS, read, seal

def check():
    diffs = read(OUT / "contrast.json")["pairs"]
    paths = {p["session"]: p for p in read(OUT / "paths.json")["details"]}
    runs = read(OUT / "scores.json")
    rows = {(s["group"], s["case"], s["seed"], s["arm"]): (ix, s)
            for ix, s in enumerate(runs["sessions"], 1)}
    keys = ("input", "output", "tools", "builds", "ms")
    assert len(rows) == 2 * len(diffs) == 56
    results = {}
    for group in runs["groups"]:
        matched = [d for d in diffs if d["group"] == group]
        by_first = {}
        used = set()
        for kind in ("identical", "reply", "preview"):
            part = [d for d in matched if d["first"] == kind]
            arms = {}
            for arm in ARMS:
                block = [rows[group, d["case"], d["seed"], arm] for d in part]
                for ix, s in block:
                    assert ix not in used
                    used.add(ix)
                    if kind == "preview":
                        assert s["delivered"] > 0
                totals = {k: sum(Decimal(str(s["stats"][k])) for _, s in block) for k in keys}
                arms[arm] = {k: float(x) if k == "ms" else int(x) for k, x in totals.items()}
            by_first[kind] = dict(pairs=len(part), totals=arms, delta={
                k: float(Decimal(str(arms["split"][k])) - Decimal(str(arms["focus"][k])))
                if k == "ms" else arms["split"][k] - arms["focus"][k] for k in keys})
        assert len(used) == 2 * len(matched)
        assert {r["first"] for r in matched} <= set(by_first)
        routes = {}
        for arm in ARMS:
            selected = [(ix,s) for (g,_,_,a),(ix,s) in rows.items() if a == arm and g == group]
            totals = runs["groups"][group]["arms"][arm]["totals"]
            for key in keys:
                assert sum(Decimal(str(m["totals"][arm][key])) for m in by_first.values()) == Decimal(str(totals[key]))
            actions = Counter(tuple(s["actions"]) for ix,s in selected)
            assert sum(actions.values()) == len(matched)
            if group != "ask":
                for ix, s in selected:
                    assert paths[ix]["seen"] == bool(s["delivered"]) and paths[ix]["success"] == s["ok"]
                    if paths[ix]["reason"] == "neverProposed":
                        assert s["actions"] == ["list", "source", "ask"]
            routes[arm] = [{"actions":list(a),"count":n} for a,n in sorted(actions.items())]
        results[group] = dict(byFirstDifference=by_first, routes=routes)
    return dict(groups=results, modelCalls=0)

if __name__ == "__main__":
    if not __debug__:
        raise ValueError("Assertions required")
    path = OUT / "traffic.json"
    doc = check()
    if "--record" in sys.argv and not path.exists():
        seal(path, doc)
    assert read(path) == doc
    print("PASS", doc["groups"]["open"])
