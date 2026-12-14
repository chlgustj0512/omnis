"""Turn verified edit trials into paired, user-level outcomes. No model requests or edits."""
from collections import Counter
from decimal import Decimal
import sys

from verify_reconsider import verify, VER, ROOT, first, second, digest, driver, read

OUT = ROOT/"output/edit-outcomes-0.23"
METRICS = ("inputTokens", "outputTokens", "modelCalls", "lookups", "includingSetupCalls", "includingSetupMs")
D = Decimal


def change(x, y):
    return round(float(D(str(y))-D(str(x))), 6)


def summary(data, proof, config):
    # Score and history checks run upstream. Do not infer success from the tool's save status.
    a, b = arms = config["routes"]
    assert a != b and set(proof) == set(arms)
    assert not data["overlap"]["repeatedSources"] and not data["overlap"]["repeatedRequests"]
    assert data["overlap"]["acrossProjects"] == 0
    assert data["actualPrice"] is None, "A priced trial requires the money ledger."
    assert set(config["groups"]) == set(data["groups"]) == {"single","located","ask"}
    assert len(data["pairs"]) == len({p["project"] for p in data["pairs"]})
    assert len(data["pairs"])*2 == data["assignments"]
    assert Counter(p["group"] for p in data["pairs"]) == Counter({g:v[0] for g,v in config["groups"].items()})
    outcomes = dict(both=[], baselineOnly=[], candidateOnly=[], neither=[])
    for p in data["pairs"]:
        assert len(p["done"]) == 2 and all(type(v) is bool for v in p["done"])
        if p["group"] == "single":
            left, right = p["done"]
            key = (("neither","candidateOnly"),("baselineOnly","both"))[left][right]
            outcomes[key].append(p["project"])
    groups = data["groups"]
    scores = {}
    for group, rows in groups.items():
        assert set(rows)==set(arms)
        for idx,arm in enumerate(arms):
            row = rows[arm]
            cases = [p for p in data["pairs"] if p["group"]==group]
            assert row["tasks"] == len(cases) > 0
            n = sum(p["done"][idx] for p in cases)
            assert row["success"] == n and 0 <= n <= len(cases)
            if group == "ask":
                assert n==0 and row["rate"] is None and 0 <= row["asked"] <= len(cases)
            else:
                assert row["rate"] == n/len(cases)
            if group != "single":
                continue
            totals = proof[arm]["totals"]
            failed = proof[arm]["failedIncludingSetup"]
            assert all(0 <= failed[k] <= totals[k] == row["totals"][k] for k in totals)
            assert totals["retries"] == sum(p["retried"][idx] for p in cases)
            assert (row["perSuccess"] is None) == (n == 0)
            if not n:
                assert totals == failed
            unit = {k:float(D(str(totals[k]))/n) for k in METRICS} if n else None
            if n:
                assert all(abs(row["perSuccess"][k]-unit[k])<=0.000501 for k in METRICS)
            scores[arm] = dict(done=n, tasks=len(cases), rate=row["rate"], total=totals,
                               failed=failed, perSuccess=unit, retrySuccess=row["recovered"])
    before, after = (scores[k] for k in arms)
    delta = None
    if before["done"] and after["done"]:
        delta = {k:change(before["perSuccess"][k],after["perSuccess"][k]) for k in METRICS}
    wrong = {arm:sum(rows[arm]["wrong"] for rows in groups.values()) for arm in arms}
    gain = after["done"]-before["done"]
    assert gain == len(outcomes["candidateOnly"])-len(outcomes["baselineOnly"])
    # Do not treat a close result as equality, or infer a global default from a pilot.
    if any(wrong.values()):
        signal = "inspect-incorrect-save"
    elif delta is None and gain==0:
        signal = "no-correct-edits"
    elif gain:
        signal = "candidate-more-completions" if gain>0 else "baseline-more-completions"
    elif all(v<=0 for v in delta.values()) and any(v<0 for v in delta.values()):
        signal = "equal-completions-candidate-cost-lower"
    elif all(v>=0 for v in delta.values()) and any(v>0 for v in delta.values()):
        signal = "equal-completions-baseline-cost-lower"
    else:
        signal = "equal-completions-review-costs"
    return dict(arms=arms, primary=scores, paired=outcomes, gain=gain, wrongSaves=wrong, signal=signal,
                differencePerSuccess=delta, differenceTotal={k:change(before["total"][k],after["total"][k])
                                                             for k in before["total"]},
                separate={g:groups[g] for g in ("located","ask")}, actualPrice=None, automaticPromotion=False)


def generate():
    verified = verify(False)
    assert verified == read(VER)
    results = {}
    for tag, trial in (("108",first),("109",second)):
        data = read(trial.OUT/"trial.json")
        results[tag] = dict(summary(data, verified["primary"][tag], read(trial.LOCK)),
                            protocol=digest(trial.LOCK), report=digest(trial.OUT/"trial.json"))
    return dict(format="omnis-edit-outcomes/1", sourceVerification=digest(VER), trials=results)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    report = generate()
    path = OUT/"paired.json"
    if "--record" in sys.argv:
        OUT.mkdir(exist_ok=True)
        driver.sealed(path,report)
    assert report == read(path)
    for key, row in report["trials"].items():
        print(key,row["signal"],row["paired"],row["differencePerSuccess"])
