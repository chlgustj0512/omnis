"""Cross-check the sealed paired trial, editable kit, and the optional reader independently."""
from collections import Counter
from decimal import Decimal
from pathlib import Path
import re
import sys
import tempfile
from unittest.mock import patch

import trial_quote as trial
from trial_quote import (run, score, ROOT, BASE, OUT, LOCK, SUITE, LOG, PROJECTS, RESPONSES, BUILD,
                         read, lines, digest, driver, assembler, previous)
import package_quote as package
import algebra_quote
import page_quote as page
from verify_portable import hashes
from test_standalone_build import build

DOC=ROOT/"docs/implementation/AI-EDIT-112.md"
VER=OUT/"verification.json"


def accounting():
    data=read(OUT/"paired.json")
    primary=data["summary"]["primary"]
    tasks=read(SUITE)["cases"]
    cases=read(PROJECTS)["projects"]
    logs=lines(LOG)
    turns=lines(RESPONSES)
    assert len(logs)==32 and len(tasks)==16 and len(turns)==sum(r["modelCalls"] for r in logs)
    assert len({(r["route"],r["project"]) for r in logs})==32
    for r in logs:
        i=r["project"]
        first,=[x for x in turns if (x["project"],x["route"],x["turn"])==(i,r["route"],0)]
        assert first["messages"]==[dict(role="system",content=run.reader.PROMPT),
                                    dict(role="user",content=tasks[i]["steps"][0]["request"])]
        assert first["schema"]==run.reader.FIRST
        assert ("quotes" in r["trace"]) == (r["route"]=="quotes" and bool(r["retries"]))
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
    return dict(arms=results,differentEarlyRequestsOrAnswers=prefixes,algebra=algebra_quote.check())


def verify():
    assert digest(previous.OUT/"verification.json")=="da9d03d2f62a14944e2b2ad65a635b4965d76be77e8241ac0f74f36073483ace"
    assert digest(LOCK)=="6e5f237655ea4f9e8164457cd3e034d71508d3fb7160a2c9965b7eddd3cb892e"
    assert digest(SUITE)=="385a5401559ec6edefbfce52cadbcae55bd295cbbe00826ac3390691d00b2226"
    assert trial.protocol()==read(LOCK)
    assert previous.protocol()==read(previous.LOCK)
    assert all((previous.BUILD/k).read_bytes()==v for k,v in previous.assembler.files(previous.BUILD).items())
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        assert assembler.build(Path(d))==trial.candidate.EXPECTED
        assert (Path(d)/assembler.SRC.name).read_bytes()==(BUILD/assembler.SRC.name).read_bytes()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        # Recompile the same Omnis program with the two most recent executables.
        for tag in ("gates","readback"):
            dest=Path(d)/(tag+".obc")
            build(BUILD/assembler.SRC.name,dest,exe=ROOT/("output/"+tag+"-0.23/omnis.exe"))
            assert dest.read_bytes()==(BUILD/"인용검사.obc").read_bytes()
    with trial.experiment():
        assert read(OUT/"trial.json")==score.score()
        assert read(OUT/"recheck.json")==score.recheck()
        assert read(OUT/"paired.json")==trial.report()
        if "--replay" in sys.argv:
            run.play(False)
    assert accounting()==read(OUT/"accounting.json")
    assert page.PAGE.read_bytes()==page.render()
    assert read(OUT/"screen.json")==dict(page=digest(page.PAGE),widths=[360,1080],tasks=16,external=0)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        assert package.inspect(Path(d))==read(OUT/"package.json")
    for doc in [DOC,trial.PLAN]:
        for link in re.findall(r"\]\((.*?)\)",doc.read_text("utf8")):
            path=(doc.parent/link).resolve()
            assert path==VER or path.is_file(),path
    tools=[DOC,trial.PLAN,Path(__file__),Path(page.page_reconsider.__file__),page.TEMPLATE,
           *Path(__file__).parent.glob("*_quote.py"),*trial.SRC.glob("*.py"),assembler.SRC,trial.SRC/"실습.omni"]
    return dict(format="omnis-quote-retry-verification/1",previous=digest(previous.OUT/"verification.json"),
                protocol=digest(LOCK),suite=digest(SUITE),package=digest(package.ZIP),
                compiled=digest(BUILD/"인용검사.obc"),assignments=len(lines(LOG)),modelCalls=len(lines(RESPONSES)),
                sourceSha256=hashes(ROOT,tools),outputSha256=hashes(OUT,[p for p in OUT.rglob("*") if p.is_file() and p!=VER]))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--account" in sys.argv:
        a=accounting()
        driver.sealed(OUT/"accounting.json",a)
        print(a)
    else:
        data=verify()
        if "--record" in sys.argv:
            driver.sealed(VER,data)
        assert data==read(VER)
        print("PASS",len(data["outputSha256"]),digest(VER))
