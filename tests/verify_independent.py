"""Recount the complete task costs and compare actual requests by turn."""
from collections import Counter
from decimal import Decimal
from pathlib import Path
import re
import sys
from unittest.mock import patch

import trial_independent as trial
from trial_independent import (run, score, ROOT, BASE, OUT, LOCK, SUITE, LOG, PROJECTS, RESPONSES,
                               read, lines, digest, driver, previous)
import algebra_quote
import reverse_qualifier as reverse
import projects_independent as projects
import page_independent as page
from verify_portable import hashes
import verify_qualifier as prior

DOC=ROOT/"docs/implementation/AI-EDIT-114.md"
VER=OUT/"verification.json"


def observations():
    with patch.multiple(reverse,BASE=BASE,LOG=LOG,PROJECTS=PROJECTS,SUITE=SUITE,LOCK=LOCK,lib=projects.lib):
        return reverse.report()


def compare_turns(turns, tasks):
    result=[]
    for i,case in enumerate(tasks):
        left,right=([t for t in turns if t["route"]==arm and t["project"]==i] for arm in trial.ARMS)
        for h in (left,right):
            assert [t["turn"] for t in h]==list(range(len(h)))
            assert all(t["suite"]==digest(SUITE) for t in h)
        same=all([t["reply"][key] for t in left[:2]]==[t["reply"][key] for t in right[:2]]
                 for key in ("requestHash","answer"))
        pair=dict(index=i,group=case["group"],samePrefix=same,lengths=[len(left),len(right)])
        if len(left)==len(right)==3 and same:
            a,b=left[2],right[2]
            assert a["schema"]==b["schema"]
            before=a["messages"]
            assert len(before)==6 and before[4]==dict(role="assistant",content=left[1]["reply"]["answer"])
            assert b["messages"]==before[:4]+before[5:]
            pair.update(onlyDecisionRemoved=True,changedAnswer=a["reply"]["answer"]!=b["reply"]["answer"],
                        answers=[t["reply"]["answer"] for t in (a,b)],
                        delta={key:b["reply"][key]-a["reply"][key] for key in ("input","output","requestBytes")})
        result.append(pair)
    return result


def accounting():
    data=read(OUT/"paired.json")
    primary=data["summary"]["primary"]
    tasks=read(SUITE)["cases"]
    cases=read(PROJECTS)["projects"]
    logs=lines(LOG)
    turns=lines(RESPONSES)
    assert len(logs)==36 and len(tasks)==18 and len(turns)==sum(r["modelCalls"] for r in logs)
    assert len({(r["route"],r["project"]) for r in logs})==36
    for r in logs:
        i=r["project"]
        first,=[x for x in turns if (x["project"],x["route"],x["turn"])==(i,r["route"],0)]
        assert first["messages"]==[dict(role="system",content=run.reader.PROMPT),
                                    dict(role="user",content=tasks[i]["steps"][0]["request"])]
        assert first["schema"]==run.reader.FIRST
        assert ("quotes" in r["trace"]) == bool(r["retries"])
        assert len(r["basisReads"])<=sum(command=="run" for _,command in r["calls"])
        if r["saved"]:
            assert r["review"]["checksPassed"]
            assert len(r["review"]["plan"]["changes"])==1
            assert r["review"]["plan"]["session"]==read(BASE/str(i)/"quantities.json")["session"]
            assert r["evidence"]["request"]["fileSha256"]==run.anchor.digest(tasks[i]["steps"][0]["request"])
            if r["complete"]:
                assert r["observed"]==r["target"] and r["scope"] and r["behavior"] and len(r["observed"])==14
        assert bool(r["saved"])==(["publish","save-linked"] in r["calls"])
        assert not r["trace"].get("evidence")
        assert r["route"] in trial.ARMS
        if "conditions" in r:
            history=r["conditions"]
            assert len(history)<=2 and all(out==history[0] for out in history)
            if history and r["saved"]:
                assert len(history)==2 and history[0]["decision"]
                with patch.object(prior,"BASE",BASE):
                    prior.check_pair(i,r,tasks[i]["steps"][0],cases[i])
            if history and not history[0]["decision"]:
                assert not r["saved"]
    results={}
    for arm in trial.ARMS:
        records=[r for r in logs if r["route"]==arm and r["group"]=="single"]
        totals=primary[arm]
        correct=set(data["totals"][arm]["firstRole"])&set(data["totals"][arm]["firstRule"])
        done={r["project"] for r in records if r["complete"]}
        assert len(records)==12 and len(done)==totals["done"]
        assert totals["rate"]==len(done)/12
        split={}
        for subset,name in [(records,"total"),([r for r in records if not r["complete"]],"failed")]:
            phases=Counter()
            counts=Counter()
            elapsed=Decimal(0)
            for r in subset:
                setup=cases[r["project"]]["setup"]
                phases["registration"]+=setup["calls"]
                phases.update(phase for phase,cmd in r["calls"])
                counts.update({"inputTokens":r["inputTokens"],"outputTokens":r["outputTokens"],
                               "modelCalls":r["modelCalls"],"retries":r["retries"],
                               "lookups":int(r["modelCalls"]>=2)})
                elapsed+=Decimal(str(setup["ms"]))+Decimal(str(r["ms"]))
            counts["includingSetupCalls"]=sum(phases.values())
            counts["includingSetupMs"]=float(elapsed)
            assert dict(counts)==totals[name] or (not subset and not any(totals[name].values()))
            split[name]=dict(phaseCalls=dict(phases),basisCalls=sum(len(r["basisReads"]) for r in subset))
        if done:
            for k,v in totals["perSuccess"].items():
                assert Decimal(str(v))==Decimal(str(float(Decimal(str(totals["total"][k]))/len(done))))
        else:
            assert totals["perSuccess"] is None
        results[arm]=dict(initialBoth=sorted(correct),finished=sorted(done),missedDespiteCorrect=sorted(correct-done),
                          completedAfterRetry=sorted(r["project"] for r in records if r["complete"] and r["retries"]),
                          invoked=sorted(r["project"] for r in records if r["basisReads"]),**split)
        used=[t["reply"] for t in turns if t["route"]==arm and tasks[t["project"]]["group"]=="single"]
        retry=[t["reply"] for t in turns if t["route"]==arm and tasks[t["project"]]["group"]=="single" and t["turn"]==2]
        sent=sum(t["requestBytes"] for t in used)
        results[arm].update(requestBytes=sent,requestBytesPerSuccess=sent/len(done) if done else None,
                            retryOnly={k:sum(t[k] for t in retry) for k in ("input","output","requestBytes","ms")},
                            quoteChecks=sum("answer" in r["trace"].get("quotes",{}) for r in records),
                            rejections=[r["project"] for r in records if r["retries"] and not r["complete"]])
    prefixes=[]
    for i,case in enumerate(tasks):
        matched=[]
        for arm in trial.ARMS:
            matched.append([(t["reply"]["requestHash"],t["reply"]["answer"]) for t in turns
                            if t["route"]==arm and t["project"]==i and t["turn"]<2])
        if matched[0]!=matched[1]:
            prefixes.append(i)
    with patch.multiple(algebra_quote,BASE=BASE,SUITE=SUITE,PROJECTS=PROJECTS,LOG=LOG):
        arithmetic=algebra_quote.check()
    parts={}
    for arm in trial.ARMS:
        split={}
        for group in ("independent","product"):
            pool=[r for r in logs if r["route"]==arm and r["group"]=="single"
                  and (tasks[r["project"]]["steps"][0]["index"]==3)==(group=="product")]
            assert len(pool)==(4 if group=="product" else 8)
            split[group]=score.costs(pool,cases)
            split[group]["attempts"]=sum(len(r.get("conditions",[])) for r in pool)
            split[group]["finished"]=[r["project"] for r in pool if r["complete"]]
            if group=="independent":
                assert all(not r["saved"] or "condition" in r["evidence"] for r in pool)
            if group=="product":
                assert not split[group]["attempts"]
        parts[arm]=split
    pairs=compare_turns(turns,tasks)
    ids={r["index"] for r in pairs if r["group"]=="single" and r.get("onlyDecisionRemoved")}
    matched={}
    for arm in trial.ARMS:
        subset=[r for r in logs if r["route"]==arm and r["project"] in ids]
        replies=[t["reply"] for t in turns if t["route"]==arm and t["project"] in ids and t["turn"]==2]
        matched[arm]=dict(cost=score.costs(subset,cases) if subset else None,
                          done=sorted(r["project"] for r in subset if r["complete"]),
                          retryOnly={k:sum(t[k] for t in replies) for k in ("input","output","requestBytes","ms")})
    return dict(turnComparison=pairs,matched=matched,arms=results,differentEarlyRequestsOrAnswers=prefixes,algebra=arithmetic,breakdown=parts)


def verify():
    assert digest(LOCK)=="c87d30b3e2294c0b9120503c16fa89ec64124b4b39f0838a0acc94ea49f561e8"
    assert digest(SUITE)=="d961a52fa0aac2391db9de41382b3d808e41fd2cc0a4d693edc29527e61657bd"
    assert trial.protocol()==read(LOCK)
    assert previous.protocol()==read(previous.LOCK)
    trial.main("--verify")
    if "--replay" in sys.argv:
        trial.main("--replay")
    details=accounting()
    assert details.pop("matched")==read(OUT/"matched.json")
    assert details==read(OUT/"accounting.json")
    import post_independent
    post_independent.check()
    assert observations()==read(OUT/"reverse.json")
    assert page.PAGE.read_bytes()==page.render()
    assert read(OUT/"screen.json")==dict(page=digest(page.PAGE),widths=[360,1080],tasks=18,external=0)
    for doc in [DOC,trial.PLAN]:
        for link in re.findall(r"\]\((.*?)\)",doc.read_text("utf8")):
            path=(doc.parent/link).resolve()
            assert path==VER or path.is_file(),path
    tools=[DOC,trial.PLAN,Path(page.page_reconsider.__file__),page.TEMPLATE,Path(prior.__file__),
           *Path(__file__).parent.glob("*_independent.py"),*trial.SRC.glob("*.py"),reverse.SOURCE,
           Path(reverse.__file__),Path(algebra_quote.__file__)]
    return dict(format="omnis-independent-verification/1",previous=digest(previous.OUT/"verification.json"),
                protocol=digest(LOCK),suite=digest(SUITE),compiled=digest(trial.guard.IMAGE),
                classifier=digest(reverse.IMAGE),assignments=len(lines(LOG)),modelCalls=len(lines(RESPONSES)),
                sourceSha256=hashes(ROOT,tools),outputSha256=hashes(OUT,[p for p in OUT.rglob("*") if p.is_file() and p!=VER]))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--account" in sys.argv:
        a,b=accounting(),observations()
        matched=a.pop("matched")
        for key,value in [("accounting",a),("reverse",b),("matched",matched)]:
            path=OUT/(key+".json")
            if not path.exists():
                driver.sealed(path,value)
            assert read(path)==value
            print(key,digest(path))
    else:
        data=verify()
        if "--record" in sys.argv:
            driver.sealed(VER,data)
        assert data==read(VER)
        print("PASS",len(data["outputSha256"]),digest(VER))
