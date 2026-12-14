"""111. Compare the same name-aware editor with and without the optional whole-phrase module."""
from contextlib import contextmanager, nullcontext
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import sys
from unittest.mock import patch

import trial_retry_sample as previous
from trial_retry_sample import run,score,ROOT,driver,read,digest,project_labels,lines,checks,edit_outcomes
from trial_labels import parent_evaluate

OUT=ROOT/"output/basis-0.23"
BASE=OUT/"trial"
PLAN=ROOT/"docs/implementation/BASIS-PLAN.md"
ARMS=("names","basis")
GROUPS={"single":[12,1],"located":[2,1],"ask":[2,1]}
LOCK,PROJECTS,SUITE,LOG,RESPONSES=(
    BASE/f for f in ("protocol.json","projects.json","cases.json","trials.jsonl","responses.jsonl")
)
HISTORY=[*previous.HISTORY,previous.BASE]
SRC=run.TOOLS/"basis"
BUILD=ROOT/"build/basis"


def module(name,path):
    spec=spec_from_file_location(name,path)
    mod=module_from_spec(spec)
    with patch.object(sys,"dont_write_bytecode",True):
        spec.loader.exec_module(mod)
    return mod


assembler=module("basis_builder",SRC/"assemble.py")
reader=module("basis_reader",BUILD/"basis_reader.py")
phrases=module("verified_basis_phrases",BUILD/"omnis_phrases.py")
assert phrases.core is run.anchor.core


def protocol():
    cfg=previous.protocol()
    cfg.update(routes=list(ARMS),groups=GROUPS,order=11137,exampleOnlyOnRetry=False,
               contrastExamples=False,wholePhraseIn="basis",predecessor=digest(previous.OUT/"verification.json"))
    paths=[Path(__file__),PLAN,Path(__file__).with_name("test_basis.py"),previous.OUT/"diagnosis.json",
           SRC/"assemble.py",SRC/"reader.py",assembler.SRC,*assembler.INPUTS.values(),
           *(BUILD/n for n in [*assembler.INPUTS,"수량표현.obc","basis_reader.py"])]
    cfg["files"].update({p.relative_to(ROOT).as_posix():digest(p) for p in paths})
    return cfg


@contextmanager
def variant():
    # The kernel and review logic are identical in both paths. The trial uses
    # the same frozen short-name adapter in both. No global changes escape.
    image=BUILD/run.IMAGE.name
    with patch.object(run.anchor,"ph",phrases),patch.object(run,"IMAGE",image), \
            patch.object(run.t,"IMAGE",image),patch.dict(sys.modules,basis_reader=reader):
        yield


def evaluate(i,project,case,lib,folder,fetch,arm):
    assert arm in ARMS
    original=run.anchor.core.signals
    def recognize(request,meta,index):
        return project_labels.recognize(original,request,meta,index)
    assert run.BASE==BASE or run.BASE==previous.BASE
    # Count actual fallback invocations, including the second read at publication.
    events=[]
    original_read=reader.read_basis
    def traced(invoke,*args):
        def forward(*cmd):
            result=invoke(*cmd)
            assert cmd[0]=="run" and cmd[2]=="표현::판독"
            events.append(result)
            return result
        return original_read(forward,*args)
    with patch.object(run.anchor.core,"signals",recognize), patch.object(reader,"read_basis",traced), \
            (variant() if arm=="basis" else nullcontext()):
        result=parent_evaluate(i,project,case,lib,folder,fetch,arm)
    assert not events or arm=="basis"
    result["basisReads"]=events
    return result


@contextmanager
def experiment():
    import projects_basis as projects
    import requests_basis as requests
    paths=dict(ARMS=ARMS,BASE=BASE,GROUPS=GROUPS,LOCK=LOCK,LOG=LOG,OUT=OUT,PROJECTS=PROJECTS,
               RESPONSES=RESPONSES,SUITE=SUITE)
    with patch.multiple(run,**paths,HISTORY=HISTORY,protocol=protocol,evaluate=evaluate), \
         patch.multiple(score,**paths), \
         patch.dict(sys.modules,projects_reconsider=projects,requests_reconsider=requests):
        yield


def report():
    proof=checks.recalculate(sys.modules[__name__])
    result=read(OUT/"trial.json")
    paired=edit_outcomes.summary(result,proof,read(LOCK))
    rows=[p for p in result["pairs"] if p["group"]=="single"]
    retried=[p for p in rows if p["retried"]==[1,1] and p["sameFirst"]]
    changed=[p["project"] for p in rows if not p["sameFirst"]]
    assert len({r["identity"] for r in lines(LOG)})==len(rows)*2+8
    return dict(format="omnis-whole-basis/1",protocol=digest(LOCK),summary=paired,
                matchingRetries=retried, differentInitialChoices=changed,
                trial=digest(OUT/"trial.json"),audit=digest(OUT/"recheck.json"),totals=proof)


def main(mode):
    if mode=="--freeze":
        assert not BASE.exists()
        for prefix in ("projects","requests"):
            assert not Path(__file__).with_name(prefix+"_basis.py").exists()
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
