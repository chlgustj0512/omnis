"""A paired test of a retry-only example. No changes to the original reviewer or scorer."""
from contextlib import contextmanager
from pathlib import Path
import sys
from unittest.mock import patch

import trial_labels as labels
import verify_reconsider as checks
import edit_outcomes
from trial_labels import run, score, ROOT, driver, read, digest, project_labels

OUT=ROOT/"output/retry-sample-0.23"
BASE=OUT/"trial"
PLAN=ROOT/"docs/implementation/RETRY-SAMPLE-PLAN.md"
ARMS=("names","difference")
GROUPS={"single":[12,1],"located":[2,1],"ask":[2,1]}
LOCK,PROJECTS,SUITE,LOG,RESPONSES=(
    BASE/f for f in ("protocol.json","projects.json","cases.json","trials.jsonl","responses.jsonl")
)
HISTORY=[*labels.HISTORY,labels.BASE]
lines=run.lines


def protocol():
    cfg=labels.parent_protocol()
    cfg.update(routes=list(ARMS),groups=GROUPS,order=11027,suffix=project_labels.SUFFIX,
               bothShortNames=True,exampleOnlyOnRetry=True)
    for path in [Path(__file__),PLAN,Path(labels.__file__),Path(project_labels.__file__),
                 Path(checks.__file__),Path(edit_outcomes.__file__),labels.LOCK,labels.OUT/"trial.json",
                 labels.OUT/"recheck.json",checks.VER,Path(__file__).with_name("projects_reconsider.py")]:
        cfg["files"][path.relative_to(ROOT).as_posix()]=digest(path)
    return cfg


def evaluate(i, project, case, lib, folder, fetch, arm):
    assert arm in ARMS
    original=run.anchor.core.signals

    def recognize(request, meta, index):
        return project_labels.recognize(original,request,meta,index)

    with patch.object(run.anchor.core,"signals",recognize):
        return labels.parent_evaluate(i,project,case,lib,folder,fetch,arm)


@contextmanager
def experiment():
    import projects_retry_sample as projects
    import requests_retry_sample as requests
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
    return dict(format="omnis-retry-sample/1",protocol=digest(LOCK),summary=paired,
                matchingRetries=retried, differentInitialChoices=changed,
                trial=digest(OUT/"trial.json"),audit=digest(OUT/"recheck.json"),totals=proof)


def main(mode):
    if mode=="--freeze":
        assert not BASE.exists()
        for prefix in ("projects","requests"):
            assert not Path(__file__).with_name(prefix+"_retry_sample.py").exists()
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
