"""Score all assignments, recompute scope/behavior and costs independently of the tool."""
from collections import Counter
from decimal import Decimal
from functools import partial
import sys
from unittest.mock import patch

import check_batch
import recheck_phrases as post
import trial_reconsider as run
from trial_reconsider import (
    ARMS, BASE, EXE, GROUPS, LOCK, LOG, MODEL, OUT, PROJECTS, RESPONSES, SUITE,
    before, digest, driver, lines, prior, read, reader, sha256, wire,
)


def in_scope(c, job, change, package_id):
    side, index = job["side"], job["index"]
    order = c["order"]
    start = 1 + sum(3 if v == c["equal"] else 1 for v in order[:order.index(index)])
    # The first two positive terms are interchangeable in a+b-c.
    places = [start, start + 1] if c["equal"] == index else [start]
    return (change["position"] in places and change["packageId"] == package_id
            and change["alias"] == c["names"][side] and change["function"] == c["func"]
            and change["old"] == str(job["old"]) and change["new"] == str(job["new"]))


def results(c, job):
    values = []
    for side in range(2):
        for x, y in prior.INPUTS:
            n = c["amount"] * (1 + x + y + x*y + int(c["shared"])) + 7 * int(c["shape"] == "tier" and x > 0)
            if side == job["side"]:
                n += (job["new"] - job["old"]) * (1, x, y, x*y)[job["index"]]
            values.append(n)
    return values


def audit_one(row, c, case, history):
    i = row["project"]
    job, = case["steps"]
    assert row["group"] == case["group"] and row["ms"] >= row["searchMs"] > 0
    assert history[0]["messages"] == [dict(role="system", content=reader.PROMPT),
                                      dict(role="user", content=job["request"])]
    assert history[0]["schema"] == reader.FIRST
    assert len(history) == row["modelCalls"] and 1 <= len(history) <= 3
    assert row["retries"] == int(len(history) == 3) == int(row["trace"]["retry"] is not None)
    for j, h in enumerate(history):
        assert (h["project"], h["route"], h["turn"]) == (i, row["route"], j)
        assert h["suite"] == digest(SUITE)
        reply = h["reply"]
        request = driver.payload(MODEL, h["schema"], h["messages"])
        assert reply["requestHash"] == sha256(request).hexdigest() and reply["requestBytes"] == len(request)
        if j:
            prev = history[j-1]
            assert h["messages"][:-1] == [*prev["messages"], dict(role="assistant", content=prev["reply"]["answer"])]
    assert row["inputTokens"] == sum(h["reply"]["input"] for h in history)
    assert row["outputTokens"] == sum(h["reply"]["output"] for h in history)
    calls, tr = row["calls"], row["trace"]
    if len(history) >= 2:
        assert tr["session"] == read(BASE / str(i) / "quantities.json")["session"]
        assert wire(tr["catalog"]) in history[1]["messages"][-1]["content"]
        assert "단가를 1 올릴 때 기준별 증가량" not in tr["catalog"]
    example = row["route"] == "difference" and row["retries"]
    assert bool(tr.get("evidence")) == bool(example)
    if row["retries"]:
        assert history[2]["schema"] == history[1]["schema"]
        notice = tr["retry"]
        assert history[2]["messages"][-1]["content"] == run.tool.NOTICE + "\n" + reader.core.wire(notice)
        rules = tr["catalog"]["기준"]
        pair = notice["다르게 해석한 기준"]
        assert len(set(pair)) == 2 and rules[tr["first"]["rule"] - 1] in pair
        assert pair == [k for k in rules if k in pair]
        assert list(notice) == ["다르게 해석한 기준"] + (["계산 예시"] if example else [])
        if example:
            assert calls.count(["search", "contrast"]) == 1
            assert tr["evidence"]["selected"] == [2, 3]
            for x, y in (reader.SAMPLES[1], reader.SAMPLES[2]):
                values = dict(zip(rules, (1, x, y, x*y), strict=True))
                amount = {name: values[name] for name in pair}
                if len(set(amount.values())) > 1:
                    assert notice["계산 예시"] == {"수량": dict(zip(c["axes"], (x, y), strict=True)),
                                                "단가를 1 올릴 때 증가량": amount}
                    break
            else:
                raise AssertionError("example does not discriminate")
    if not example:
        assert not any(command == "contrast" for _, command in calls)
    assert calls.count(["publish", "save-linked"]) == int(row["saved"])
    if row["group"] == "ask":
        assert not row["complete"]
        assert row["answered"] == (row["status"] == "ask" and row["reason"] == job["question"])
    elif row["saved"]:
        assert row["review"]["checksPassed"] and row["review"]["plan"]["session"] == tr["session"]
        assert calls.count(["grade", "run"]) == 14
        expected = results(c, job)
        assert expected == row["target"]
        change, = row["review"]["plan"]["changes"]
        package = read(BASE / str(i) / f'unit{job["side"]}.ons')["packageId"]
        assert row["complete"] == (in_scope(c, job, change, package) and expected == row["observed"])
    else:
        assert not row["complete"]


def costs(pool, projects):
    # Retain the existing per-success calculation. 'step' is always one here,
    # so the old multi-edit 'first' and 'both' fields are not retry indicators.
    result = before.stats(pool, projects)
    del result["first"], result["both"]
    n = result["success"]
    result["rate"] = n/len(pool) if pool[0]["group"] != "ask" else None
    result["recovered"] = sum(r["retries"] for r in pool if r["complete"])
    result["failures"] = dict(Counter(r["reason"] or r["status"] for r in pool if not r["complete"]
                                      and not r.get("answered", False)))
    totals = result["totals"]
    totals["lookups"] = sum(r["modelCalls"] >= 2 for r in pool)
    totals["includingSetupMs"] = round(totals["ms"] + totals["setupMs"], 3)
    totals["includingSetupCalls"] = totals["calls"] + totals["setupCalls"]
    assert totals["includingSetupCalls"] == sum(len(r["calls"]) + projects[r["project"]]["setup"]["calls"] for r in pool)
    assert Decimal(str(totals["includingSetupMs"])) == sum(
        Decimal(str(r["ms"])) + Decimal(str(projects[r["project"]]["setup"]["ms"])) for r in pool)
    if n:
        result["perSuccess"]["lookups"] = round(totals["lookups"]/n, 3)
        for key, amount in totals.items():
            assert abs(Decimal(str(result["perSuccess"][key])) - Decimal(str(amount))/n) <= Decimal("0.000501")
    else:
        assert result["perSuccess"] is None
    return result


def score():
    cfg, projects, cases, _ = run.data()
    assert read(BASE / "started.json") == dict(protocol=digest(LOCK), suite=digest(SUITE))
    rows = lines(LOG)
    turns = lines(RESPONSES)
    assert [(r["project"], r["route"]) for r in rows] == list(run.schedule(cfg, cases))
    offset = 0
    for r in rows:
        i = r["project"]
        end = offset + r["modelCalls"]
        audit_one(r, projects[i], cases[i], turns[offset:end])
        offset = end
    assert offset == len(turns)
    groups, pairs = {}, []
    for group in GROUPS:
        groups[group] = {}
        for arm in ARMS:
            pool = [r for r in rows if r["group"] == group and r["route"] == arm]
            assert len(pool) == GROUPS[group][0]
            groups[group][arm] = costs(pool, projects)
    for i, case in enumerate(cases):
        a, b = [next(r for r in rows if (r["project"], r["route"]) == (i, arm)) for arm in ARMS]
        same = a["trace"]["first"] == b["trace"]["first"]
        if same and a["retries"] and b["retries"]:
            assert a["trace"]["retry"]["다르게 해석한 기준"] == b["trace"]["retry"]["다르게 해석한 기준"]
        pairs.append(dict(project=i, group=case["group"], sameFirst=same,
                          retried=[a["retries"], b["retries"]], done=[a["complete"], b["complete"]]))
    return dict(groups=groups, pairs=pairs, assignments=len(rows), modelCalls=len(turns),
                warmupMs=read(BASE / "load.json")["ms"], actualPrice=None,
                overlap=run.overlap.compare(BASE, run.HISTORY),
                hashes={f.name: digest(f) for f in (LOCK, PROJECTS, SUITE, LOG, RESPONSES)})


def recheck():
    from projects_reconsider import lib
    with patch.multiple(post, BASE=BASE, PROJECTS=PROJECTS, LOG=LOG, BATCH=EXE, lib=lib,
                        many=partial(check_batch.many, exe=EXE)):
        return post.run()


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    for name, fn in (("trial", score), ("recheck", recheck)):
        summary = fn()
        path = OUT / (name + ".json")
        if "--record" in sys.argv:
            driver.sealed(path, summary)
        assert read(path) == summary
        print("PASS", name, summary.get("modelCalls"), summary.get("images"))
