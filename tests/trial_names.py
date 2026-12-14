"""Prospective test 115. A single change to registered-name and suffix handling."""
from contextlib import contextmanager
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import trial_independent as last
from trial_independent import previous, run, score, ROOT, driver, read, digest, lines, checks, edit_outcomes, module, guard
OUT=ROOT/"output/names-0.23"
BASE=OUT/"trial"
PLAN=ROOT/"docs/implementation/NAMES-PLAN.md"
ARMS=("scope","names")
GROUPS={"single":[12,1],"located":[2,1],"ask":[4,1]}
LOCK,PROJECTS,SUITE,LOG,RESPONSES = (
    BASE/f for f in ("protocol.json","projects.json","cases.json","trials.jsonl","responses.jsonl")
)
HISTORY=[*last.HISTORY,last.BASE]
SRC=run.TOOLS/"names"
BUILD=ROOT/"build/names"
assembly=module("names_builder",SRC/"assemble.py")
boundary=module("role_boundary",last.SRC/"role_boundary.py")
if __name__=="__main__" and sys.argv[1:]==["--assemble"] and __debug__:
    assembly.stage(previous.assembler,boundary,BUILD)
    print(digest(BUILD/"omnis_anchors.py"))
    raise SystemExit
with patch.dict(sys.modules,qualifier_reader=guard,role_boundary=boundary):
    reader=module("names_reader",BUILD/"omnis_anchors.py")
assert reader.core is run.anchor.core


def protocol():
    cfg=last.protocol()
    mark=digest(last.OUT/"verification.json")
    assert mark=="16532966c3452384755c2e2576d77688b27a9a56f5857196a18b1b9f67f3ebed"
    cfg.update(routes=list(ARMS),groups=GROUPS,order=11553,wholePhraseIn=list(ARMS),retryQuote=list(ARMS),
               qualifierIn=list(ARMS),omitFirstDecision=None,predecessor=mark,registeredFirst="names",
               fixedReplaySource="scope")
    paths=[Path(__file__),PLAN,Path(__file__).with_name("test_names.py"),last.LOG,last.RESPONSES,
           SRC/"assemble.py",last.SRC/"role_boundary.py",BUILD/"omnis_anchors.py",
           Path(__file__).with_name("verify_independent.py")]
    cfg["files"].update({p.relative_to(ROOT).as_posix():digest(p) for p in paths})
    return cfg


def evaluate(i,project,case,lib,folder,fetch,arm):
    assert arm in ARMS
    parser=reader if arm=="names" else previous.anchored
    with patch.object(previous,"anchored",parser),patch.dict(sys.modules,role_boundary=boundary):
        result=previous.evaluate(i,project,case,lib,folder,fetch,"scope")
    result.update(route=arm,identity=f"{i}.{arm}")
    return result


def audit_one(row,c,case,history):
    # Validate actual routing before adapting the two identical wire protocols
    # to the frozen verifier's original name for full-dialogue requests.
    arm=row["route"]
    assert arm in ARMS and row["identity"]==str(row["project"])+"."+arm
    assert all(t["route"]==arm for t in history)
    with patch.multiple(previous,BASE=BASE,SUITE=SUITE):
        previous.audit_one(dict(row,route="scope"),c,case,[dict(t,route="scope") for t in history])


class NeedsAnswer(Exception):
    pass


def control():
    """Same evidence for both editors, never invent a missing third response."""
    with experiment():
        cfg,projects,cases,lib=run.data()
        rows=lines(LOG)
        turns=lines(RESPONSES)
        assert len(rows)==2*len(cases)
        records=[]
        for i,case in enumerate(cases):
            orig,=[r for r in rows if r["project"]==i and r["route"]==ARMS[0]]
            history=[h for h in turns if h["project"]==i and h["route"]==ARMS[0]]
            assert len(history)==orig["modelCalls"]
            def fetch(index,j,messages,schema):
                assert index==i
                if j==2 and len(history)<3:
                    raise NeedsAnswer
                ref=history[j]
                assert messages==ref["messages"] and schema==ref["schema"] and ref["turn"]==j
                return ref["reply"]
            def summary(r):
                return dict(status=r["status"],reason=r["reason"],saved=r["saved"],done=r["complete"],
                            asked=r.get("answered",False),retries=r["retries"])
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
                try:
                    new=evaluate(i,projects[i],case,lib,Path(d),fetch,ARMS[1])
                except NeedsAnswer:
                    candidate=dict(status="needs-third")
                else:
                    assert new["trace"]["first"]==orig["trace"]["first"]
                    assert not new["saved"] or new["complete"]
                    candidate=summary(new)
            records.append(dict(project=i,group=case["group"],first=orig["trace"]["first"],
                                original=summary(orig),candidate=candidate))
            print(i+1,orig["status"],candidate["status"],flush=True)
    return dict(source=digest(RESPONSES),trial=digest(LOG),records=records)


@contextmanager
def experiment():
    import projects_names as projects
    import requests_names as requests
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
    return dict(format="omnis-names/1",protocol=digest(LOCK),summary=paired,
                matchingRetries=retried, differentInitialChoices=changed,
                trial=digest(OUT/"trial.json"),audit=digest(OUT/"recheck.json"),totals=proof)


def main(mode):
    if mode=="--freeze":
        assert not BASE.exists()
        for prefix in ("projects","requests"):
            assert not Path(__file__).with_name(prefix+"_names.py").exists()
        cfg=protocol()
        BASE.mkdir(parents=True)
        driver.sealed(LOCK,cfg)
        print("FROZEN",digest(LOCK))
        return
    if mode in ("--control","--recontrol"):
        value=control()
        if mode=="--control":
            driver.sealed(OUT/"control.json",value)
        assert value==read(OUT/"control.json")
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
