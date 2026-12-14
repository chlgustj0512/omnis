"""Cross-check the sealed paired trial, applicability evidence and the offline kit independently."""
from collections import Counter
from decimal import Decimal
from pathlib import Path
import re
import sys
import tempfile
from unittest.mock import patch

import trial_qualifier as trial
from trial_qualifier import (run, score, ROOT, BASE, OUT, LOCK, SUITE, LOG, PROJECTS, RESPONSES, BUILD,
                         read, lines, digest, driver, assembler, previous)
import package_qualifier as package
import algebra_quote
import reverse_qualifier as reverse
import probe_qualifier as probe
import page_qualifier as page
from verify_portable import hashes
from test_standalone_build import build

DOC=ROOT/"docs/implementation/AI-EDIT-113.md"
VER=OUT/"verification.json"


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
        assert r["route"]=="scope" or "conditions" not in r
        if r["route"]=="scope":
            history=r["conditions"]
            assert len(history)<=2 and all(out==history[0] for out in history)
            if history and r["saved"]:
                assert len(history)==2 and history[0]["decision"]
                check_pair(i,r,tasks[i]["steps"][0],cases[i])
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
            if arm=="scope" and group=="independent":
                assert all(not r["saved"] or "condition" in r["evidence"] for r in pool)
            if group=="product":
                assert not split[group]["attempts"]
        parts[arm]=split
    return dict(arms=results,differentEarlyRequestsOrAnswers=prefixes,algebra=arithmetic,breakdown=parts)


def check_pair(i,r,job,c):
    cond=r["evidence"]["condition"]
    expected=r["conditions"][0]["decision"]
    assert all(cond[k]==v for k,v in expected.items())
    assert cond["engine"]==digest(trial.guard.IMAGE)
    assert cond["rule"]==job["index"]+1 in (2,3)
    byte_ranges=cond["byteRanges"]
    q=job["request"].encode()
    scope=r["evidence"]["request"]["results"][1]
    first,end=scope["byteRange"]
    assert first==byte_ranges[0][0] and byte_ranges[0][1]+1==byte_ranges[1][0]
    assert byte_ranges[1][1]<=end and q[first:end].decode()==scope["text"]
    assert q[first:byte_ranges[1][1]].decode()==cond["phrase"]==r["conditions"][0]["phrase"]
    order=["active","ignored"] if cond["activeFirst"] else ["ignored","active"]
    assert [q[a:b].decode() for a,b in byte_ranges]==[cond[k] for k in order]
    pkg=BASE/str(i)/f'unit{job["side"]}.ons'
    doc=read(pkg)
    assert cond["dictionary"]==digest(pkg.with_suffix(".words"))
    assert cond["package"]==doc["packageId"] and cond["revision"]==doc["revision"]
    fn,=[n for n in doc["nodes"] if n["id"]==cond["function"]]
    assert fn["attributes"]["name"]==c["func"]
    ids=[n["id"] for n in fn["children"][:2]]
    assert ids[job["index"]-1]==cond["inputId"]!=cond["excludedId"]==ids[2-job["index"]]
    if r["retries"]:
        assert r["trace"]["scopeRetry"] and r["trace"]["quotes"]["byteRanges"]==byte_ranges


def verify():
    assert digest(previous.OUT/"verification.json")=="f3299c0fba0df5900fc63e9134ac530c7a3047eb6fa7613c789ad34a5968fa4f"
    assert digest(LOCK)=="83cb98e6ae878d6a44aadae8aaa13b4ea4cb29d46c9bf90c3a467257465a0c4d"
    assert digest(SUITE)=="11c8fbf5986fc57d9164fabb32adefe41068737d1b14295870780b9ecf38fbf2"
    assert trial.protocol()==read(LOCK)
    assert previous.protocol()==read(previous.LOCK)
    assert all((BUILD/k).read_bytes()==v for k,v in assembler.files(BUILD).items())
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        assert assembler.build(Path(d))==trial.guard.EXPECTED
        assert (Path(d)/assembler.SRC.name).read_bytes()==(BUILD/assembler.SRC.name).read_bytes()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        # Recompile the same Omnis program with the two most recent executables.
        for tag in ("gates","readback"):
            dest=Path(d)/(tag+".obc")
            build(BUILD/assembler.SRC.name,dest,exe=ROOT/("output/"+tag+"-0.23/omnis.exe"))
            assert dest.read_bytes()==(BUILD/"적용범위.obc").read_bytes()
    with trial.experiment():
        assert read(OUT/"trial.json")==score.score()
        assert read(OUT/"recheck.json")==score.recheck()
        assert read(OUT/"paired.json")==trial.report()
        if "--replay" in sys.argv:
            run.play(False)
    assert accounting()==read(OUT/"accounting.json")
    assert reverse.report()==read(reverse.DEST)
    assert probe.report()==read(probe.DEST)
    assert page.PAGE.read_bytes()==page.render()
    assert read(OUT/"screen.json")==dict(page=digest(page.PAGE),widths=[360,1080],tasks=18,external=0)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        assert package.inspect(Path(d))==read(OUT/"package.json")
    for doc in [DOC,trial.PLAN]:
        for link in re.findall(r"\]\((.*?)\)",doc.read_text("utf8")):
            path=(doc.parent/link).resolve()
            assert path==VER or path.is_file(),path
    tools=[DOC,trial.PLAN,Path(__file__),Path(page.page_reconsider.__file__),page.TEMPLATE,
           *Path(__file__).parent.glob("*_qualifier.py"),*trial.SRC.glob("*.py"),assembler.SRC,reverse.SOURCE,Path(algebra_quote.__file__)]
    return dict(format="omnis-qualifier-verification/1",previous=digest(previous.OUT/"verification.json"),
                protocol=digest(LOCK),suite=digest(SUITE),package=digest(package.ZIP),
                compiled=digest(BUILD/"적용범위.obc"),classifier=digest(reverse.IMAGE),assignments=len(lines(LOG)),modelCalls=len(lines(RESPONSES)),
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
