"""Audit both strategies using the same translation of the model's predicates."""
from collections import Counter
from unittest.mock import patch
import sys

import count_where as previous
import trial_guard as t
from trial_guard import BASE,LOG,OUT,PROJECTS,RESPONSES,SUITE,read,lines,digest,seal,h


def inspect_session(run,s,project,case,cfg,calls):
    arm = s["arm"]
    ids = h.public_settings(BASE/str(s["case"]-1)/"app.ons")
    assert all(b["function"] in ids for trial in run["trials"] for b in trial["bound"])
    old = project["old"]
    old = str(old).lower() if type(old) is bool else old
    goals = exact = mixed = accepted = 0
    seen = False
    saved = None
    errors = Counter()
    protected = set()
    candidates = {}
    via_guard = False
    for j,step in enumerate(run["history"]):
        call = next(calls)
        if j == 0:
            assert call["messages"] == [dict(role="system",content=cfg["prompts"][arm]),
                                        dict(role="user",content=case["steps"][0]["request"])]
            assert call["schema"] == cfg["initial"]
        for rule in call["schema"]["oneOf"]:
            props = rule["properties"]
            if "goals" in props:
                fields = props["goals"]["items"]["properties"]
                assert seen and set(fields)=={"entry","op","bound","value"}
                assert fields["entry"]["enum"] == project["entries"]
        act = step["action"]
        op = act.get("tool")
        rep = step.get("response",{})
        if "error" in rep:
            errors[rep["error"]] += 1
            candidates.clear()
        if op=="list" and "예시" in rep:
            seen = True
            assert sum(r[-1] for r in rep["위치"]) == 2*project["width"]
            assert "계약" in rep
            assert [(r[1],r[2],r[4]) for r in rep["예시"]]==[
                (e,[str(k)],old) for k in t.PUBLIC for e in project["entries"]]
        if op in ("seek","edit"):
            assert seen
            candidates = {x["candidate"]:op for x in rep.get("후보",[])}
        if op=="seek":
            goals += 1
            target = previous.translated(project,act,"split")
            if target is None:
                assert "error" in rep
                continue
            change = {i:v for i,v in target.items() if v!=old}
            keep = set(target)-set(change)
            if case["group"]!="ask" and change==previous.targets(project,case):
                exact += 1
            if keep and change:
                mixed += 1
                if arm=="focus":
                    assert rep.get("error")=="E_UNCHANGED"
            if "후보" in rep:
                assert sorted(i for group in rep["선택예시"] for i in group)==sorted(target)
                assert change and not protected.intersection(change)
                if keep:
                    assert arm=="split"
                    accepted += 1
                protected.update(keep)
                if candidates:
                    assert dict(rep["바뀐예시"])==change
        if "후보" in rep:
            listed = set(rep.get("유지예시",[]))
            assert protected <= listed
            assert not listed.intersection(dict(rep.get("바뀐예시",[])))
            if arm=="focus": assert not listed
            protected = listed
        if op=="apply" and "revision" in step:
            saved = candidates[act["candidate"]]
            via_guard = bool(protected)
    assert (saved is not None)==(s["status"]=="saved")
    return dict(case=s["case"],seed=s["seed"],arm=arm,group=s["group"],offered=seen,
                goals=goals,exact=exact,savedBy=saved,ok=s["ok"],first=s["first"],
                copies=s["attempts"],wrong=s["wrong"],asks=s["asked"],errors=dict(errors),
                mixed=mixed,accepted=accepted,savedWithGuard=via_guard)


def audit():
    with t.environment():
        cfg = t.validate()
        assert cfg["prompts"]["focus"]==cfg["prompts"]["split"]
        scores = h.account_aim.recount()
        assert scores == read(OUT/"scores.json")
    projects = read(PROJECTS)["projects"]
    cases = read(SUITE)["cases"]
    calls = iter(lines(RESPONSES))
    rows = []
    with patch.object(previous,"h",t):
        for run,s in zip(lines(LOG),scores["sessions"],strict=True):
            i = s["case"]-1
            rows.append(inspect_session(run,s,projects[i],cases[i],cfg,calls))
    assert next(calls,None) is None
    summary = {}
    for g in cfg["groups"]:
        pair = summary[g] = {}
        for arm in cfg["arms"]:
            subset = [x for x in rows if x["group"]==g and x["arm"]==arm]
            data = scores["groups"][g]["arms"][arm]
            assert len(subset)==data["count"] and sum(v["ok"] for v in subset)==data["done"]
            pair[arm] = dict(menu=sum(r["offered"] for r in subset),tried=sum(r["goals"]>0 for r in subset),
                first=sum(r["first"]=="seek" for r in subset), goals=sum(r["goals"] for r in subset),
                exact=sum(r["exact"] for r in subset),anyExact=sum(r["exact"]>0 for r in subset),
                copies=sum(r["copies"] for r in subset),viaSeek=sum(r["ok"] and r["savedBy"]=="seek" for r in subset),
                viaEdit=sum(r["ok"] and r["savedBy"]=="edit" for r in subset), scores=data,
                mixed=sum(r["mixed"] for r in subset),accepted=sum(r["accepted"] for r in subset),
                guarded=sum(r["savedWithGuard"] for r in subset),
                passedGuarded=sum(r["savedWithGuard"] and r["ok"] for r in subset),
                errors=dict(sum((Counter(r["errors"]) for r in subset),Counter())))
    return dict(summary=summary,rows=rows,log=digest(LOG),scores=digest(OUT/"scores.json"))


if __name__=="__main__":
    if not __debug__: raise ValueError("Assertions required")
    result = audit()
    path = OUT/"review.json"
    if "--record" in sys.argv: seal(path,result)
    assert read(path)==result
    print("PASS",len(result["rows"]))
