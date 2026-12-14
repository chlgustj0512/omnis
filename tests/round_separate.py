"""Bind the historical payload builder at its defining module, not its re-export.
Use the unchanged trial_... capture method and independent serialization during verification."""
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import patch
import sys,json
import trial_targets as owner
import resume_separate as r
from resume_separate import t,BASE,LOG,RESPONSES,driver,digest,read,lines,seal

PLAN=BASE/"second-round.json"
LOAD=BASE/"load-final.json"


def first():
    cfg,projects,cases,planned=r.first()
    assert owner.payload is driver.payload and owner.captured is driver.captured
    assert owner.SEED==17 and owner.model_trials.OPTIONS==cfg["options"]
    assert read(r.LOAD)["model"]==cfg["hash"]
    for seed in t.SEEDS:
        with patch.object(owner,"SEED",seed):
            assert json.loads(driver.payload(t.MODEL,cfg["schema"],[]))["options"]==dict(cfg["options"],seed=seed)
    meta=dict(bridge=digest(Path(__file__)),owner=digest(Path(owner.__file__)),previous=digest(r.PLAN),
              previousLoad=digest(r.LOAD),interrupted=dict(read(r.PLAN)["interrupted"],
                     cause="SEED was rebound at trial_probes re-export instead of trial_targets"))
    if not PLAN.exists():
        assert not LOAD.exists() and len(lines(LOG))==40 and len(lines(RESPONSES))==97
        seal(PLAN,meta)
    assert read(PLAN)==meta
    return cfg,projects,cases,planned


@contextmanager
def verify_payloads():
    cfg=read(t.LOCK)
    assert read(LOAD)["model"]==cfg["hash"]
    turns=iter(lines(RESPONSES))
    def checked(model,schema,messages):
        record=next(turns)
        assert record["messages"]==messages and record["schema"]==schema
        assert record["seed"] in t.SEEDS
        options=dict(cfg["options"],seed=record["seed"])
        return driver.model_trials.wire(dict(model=model,options=options,format=schema,
                                         messages=messages,stream=False,keep_alive="5m")).encode()
    with patch.object(driver,"payload",checked):
        yield
    assert next(turns,None) is None


def count():
    with verify_payloads():
        return r.count_separate.count()


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    mode,=sys.argv[1:]
    first()
    if mode=="--second":
        with patch.multiple(r,driver=owner,LOAD=LOAD):
            r.resume()
    elif mode=="--replay":
        with verify_payloads():
            t.play(False)
    elif mode=="--record":
        data=count()
        seal(t.OUT/"accounting.json",data)
        print(data["responses"])
    elif mode!="--preflight":
        raise ValueError(mode)
