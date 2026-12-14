"""Prospective comparison 114. Toggle visibility of one model response on the third turn only."""
from contextlib import contextmanager
from pathlib import Path
import sys
from unittest.mock import patch

import trial_qualifier as previous
from trial_qualifier import run, score, ROOT, driver, read, digest, lines, checks, edit_outcomes, module

OUT = ROOT/"output/independent-0.23"
BASE = OUT/"trial"
PLAN = ROOT/"docs/implementation/INDEPENDENT-PLAN.md"
ARMS = ("scope","fresh")
GROUPS = {"single":[12,1],"located":[2,1],"ask":[4,1]}
LOCK,PROJECTS,SUITE,LOG,RESPONSES = (
    BASE/f for f in ("protocol.json","projects.json","cases.json","trials.jsonl","responses.jsonl")
)
HISTORY = [*previous.HISTORY,previous.BASE]
SRC = run.TOOLS/"independent"
review = module("context_review",SRC/"review.py")
guard, retry, candidate = previous.guard, previous.retry, previous.candidate


def protocol():
    cfg=previous.protocol()
    mark=digest(previous.OUT/"verification.json")
    assert mark=="3b9754d68e0d32a86d86dfc47a79353331c5d124b473dedf11aaa61b3f506684"
    cfg.update(routes=list(ARMS),groups=GROUPS,order=11453,wholePhraseIn=list(ARMS),
               retryQuote=list(ARMS),qualifierIn=list(ARMS),omitFirstDecision="fresh",predecessor=mark)
    paths=[Path(__file__),PLAN,Path(__file__).with_name("test_independent.py"),previous.LOG,
           previous.RESPONSES,SRC/"review.py",previous.OUT/"probe.json",
           Path(__file__).with_name("verify_qualifier.py"),Path(__file__).with_name("reverse_qualifier.py")]
    cfg["files"].update({p.relative_to(ROOT).as_posix():digest(p) for p in paths})
    return cfg


def evaluate(i,project,case,lib,folder,fetch,arm):
    assert arm in ARMS
    def dispatch(index,j,messages,schema):
        if arm=="fresh" and j==2:
            messages=review.without_decision(messages)
        return fetch(index,j,messages,schema)
    result=previous.evaluate(i,project,case,lib,folder,dispatch,"scope")
    result.update(route=arm,identity=f"{i}.{arm}")
    return result


def audit_one(row,c,case,history):
    tr = row["trace"]
    if row["route"]=="scope" or not row["retries"]:
        with patch.multiple(previous,BASE=BASE,SUITE=SUITE):
            return previous.audit_one(row,c,case,history)
    assert row["route"]=="fresh" and len(history)==3
    # Audit the real third exchange, which has different fields and a different payload.
    # For this branch keep all transport, scope and behavior tests of score_reconsider.
    reader, wire = run.reader, run.wire
    sha256, MODEL = run.sha256, run.MODEL
    in_scope, results = score.in_scope, score.results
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
        if j==2:
            assert len(h["messages"])==5 and h["messages"][:-1]==history[1]["messages"]
        elif j:
            prev = history[j-1]
            assert h["messages"][:-1] == [*prev["messages"], dict(role="assistant", content=prev["reply"]["answer"])]
    assert row["inputTokens"] == sum(h["reply"]["input"] for h in history)
    assert row["outputTokens"] == sum(h["reply"]["output"] for h in history)
    calls, tr = row["calls"], row["trace"]
    if len(history) >= 2:
        assert tr["session"] == read(BASE / str(i) / "quantities.json")["session"]
        assert wire(tr["catalog"]) in history[1]["messages"][-1]["content"]
        assert "단가를 1 올릴 때 기준별 증가량" not in tr["catalog"]
    assert not tr.get("evidence") and tr["first"]["status"] == "chosen"
    notice = tr["retry"]
    rules = tr["catalog"]["기준"]
    pair = notice["다르게 해석한 기준"]
    assert list(notice) == ["다르게 해석한 기준"] and len(set(pair)) == 2
    assert pair == [k for k in rules if k in pair] and rules[tr["first"]["rule"]-1] in pair
    last = history[2]
    q = job["request"]
    scoped=bool(tr.get("scopeRetry"))
    if scoped:
        assert row["route"]=="fresh" and row["conditions"][0]["decision"]
    assert last["messages"][-1] == dict(role="user",content=retry.INSTRUCTION+q if scoped else candidate.prompt(q))
    assert last["schema"] == (retry.schema(q) if scoped else candidate.schema(q))
    quote = tr["quotes"]
    raw = candidate.decode(last["reply"]["answer"],last["schema"]["properties"])
    if "answer" in quote:
        assert quote["answer"] == raw and quote["sha256"] == run.anchor.digest(q)
    if quote["rule"]:
        assert quote["status"] == "verified" and quote["rule"] in (1,2,3,4)
        assert row["choice"] == dict(status="chosen",role=tr["first"]["role"],rule=quote["rule"])
        parts = [q.encode()[a:b].decode() for a,b in quote["byteRanges"]]
        if scoped:
            cond=row["conditions"][0]["decision"]
            assert raw==dict(적용=cond["active"],무관=cond["ignored"])
            assert parts==([raw["적용"],raw["무관"]] if cond["activeFirst"] else [raw["무관"],raw["적용"]])
            assert quote["rule"]==cond["rule"]
        else:
            assert parts == [raw["첫째"]] + ([] if raw["둘째"]=="없음" else [raw["둘째"]])
            assert raw["관계"] == ("두 수량의 곱" if quote["rule"]==4 else "처음 한 번만" if quote["rule"]==1 else "한 수량당")
        assert " ".join(parts) == quote["phrase"]
        if row["saved"]:
            assert pair[1-pair.index(rules[tr["first"]["rule"]-1])] == rules[quote["rule"]-1]
            assert row["evidence"]["request"]["results"][1]["byteRange"][0] == quote["byteRanges"][0][0]
    else:
        assert not row["saved"] and not row["complete"] and row["choice"]["status"] != "chosen"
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


@contextmanager
def experiment():
    import projects_independent as projects
    import requests_independent as requests
    paths=dict(ARMS=ARMS,BASE=BASE,GROUPS=GROUPS,LOCK=LOCK,LOG=LOG,OUT=OUT,PROJECTS=PROJECTS,
               RESPONSES=RESPONSES,SUITE=SUITE)
    with patch.multiple(run,**paths,HISTORY=HISTORY,protocol=protocol,evaluate=evaluate), \
         patch.multiple(score,**paths,audit_one=audit_one), \
         patch.dict(sys.modules,projects_reconsider=projects,requests_reconsider=requests):
        yield


def report():
    proof=checks.recalculate(sys.modules[__name__])
    result=read(OUT/"trial.json")
    paired=edit_outcomes.summary(result,proof,read(LOCK))
    rows=[p for p in result["pairs"] if p["group"]=="single"]
    retried=[p for p in rows if p["retried"]==[1,1] and p["sameFirst"]]
    changed=[p["project"] for p in rows if not p["sameFirst"]]
    assert len({r["identity"] for r in lines(LOG)})==len(ARMS)*sum(cfg[0] for cfg in GROUPS.values())
    return dict(format="omnis-independent/1",protocol=digest(LOCK),summary=paired,
                matchingRetries=retried, differentInitialChoices=changed,
                trial=digest(OUT/"trial.json"),audit=digest(OUT/"recheck.json"),totals=proof)


def main(mode):
    if mode=="--freeze":
        assert not BASE.exists()
        for prefix in ("projects","requests"):
            assert not Path(__file__).with_name(prefix+"_independent.py").exists()
        cfg=protocol()
        BASE.mkdir(parents=True)
        driver.sealed(LOCK,cfg)
        print("FROZEN",digest(LOCK))
        return
    with experiment():
        if mode=="--screen":
            run.data()
            print(run.overlap.compare(BASE,HISTORY))
        elif mode in ("--record","--verify"):
            for tag,callback in [("trial",score.score),("recheck",score.recheck),("paired",report)]:
                value=callback()
                path=OUT/(tag+".json")
                if mode=="--record":
                    driver.sealed(path,value)
                assert read(path)==value
                print("PASS",tag,digest(path),flush=True)
        else:
            assert mode in ("--live","--replay")
            run.play(mode=="--live")


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    main(sys.argv[1])
