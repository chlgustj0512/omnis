"""Compatibility bridge for trial_targets.payload's single historical seed.
Keep all 40 complete conversations. Continue on exactly the precommitted second half.
The interrupted model call was never returned to the editor or logged.
"""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import sys,tempfile
from time import perf_counter
from unittest.mock import patch
import trial_separate as t
from trial_separate import ROOT,BASE,LOG,RESPONSES,MODEL,driver,digest,read,lines,seal,run
import count_separate

PLAN=BASE/"continuation.json"
LOAD=BASE/"load-second.json"


def first():
    cfg,projects,cases,overlap=t.inspect()
    assert overlap==read(t.OUT/"overlap.json")
    assert read(BASE/"started.json")==dict(suite=digest(t.SUITE),protocol=digest(t.LOCK))
    planned=list(t.schedule(cfg,cases))
    assert len(planned)==80 and planned[40]==(91,17,"split")
    entries=lines(LOG)[:40]
    assert [(r["seed"],r["project"],r["arm"]) for r in entries]==planned[:40]
    assert sum(len(r["turns"]) for r in entries)==97
    def prefix(p,n):
        return sha256(b"".join(p.read_bytes().splitlines(keepends=True)[:n])).hexdigest()
    meta=dict(protocol=digest(t.LOCK),suite=digest(t.SUITE),bridge=digest(Path(__file__)),
              original=driver.SEED,firstSessions=40,firstTurns=97,log=prefix(LOG,40),turns=prefix(RESPONSES,97),
              interrupted=dict(case=18,seed=91,arm="split",turn=0,delivered=False,cost="unknown",
                               cause="trial_targets.payload used SEED=17 for the second round"))
    if not PLAN.exists():
        assert len(lines(LOG))==40 and len(lines(RESPONSES))==97 and not LOAD.exists()
        seal(PLAN,meta)
    assert meta==read(PLAN)
    return cfg,projects,cases,planned


def resume():
    cfg,projects,cases,planned=first()
    suite=digest(t.SUITE)
    assert not LOAD.exists() and len(lines(LOG))==40 and len(lines(RESPONSES))==97
    with driver.old.server() as tags:
        assert tags[MODEL]==cfg["hash"]
        start=perf_counter()
        driver.model_trials.api("/api/generate",dict(model=MODEL,prompt="",stream=False,
                             keep_alive="10m",options=cfg["options"]))
        seal(LOAD,dict(model=tags[MODEL],ms=round(1000*(perf_counter()-start),3)))
        for k,(seed,i,arm) in enumerate(planned[40:],41):
            assert seed==91
            def fetch(messages,fmt,j):
                if not j:
                    assert messages==[dict(role="system",content=cfg["prompt"]),
                                      dict(role="user",content=cases[i]["steps"][0]["request"])]
                assert fmt==cfg["split" if arm=="split" else "schema"] and j<cfg["turns"]
                with patch.object(driver,"SEED",seed):
                    raw=driver.captured(messages,seed,MODEL,fmt)
                    payload=driver.payload(MODEL,fmt,messages)
                assert 0<raw["input"]<cfg["options"]["num_ctx"]-cfg["options"]["num_predict"]
                assert raw["requestHash"]==sha256(payload).hexdigest() and raw["requestBytes"]==len(payload)
                run.append(RESPONSES,dict(seed=seed,project=i,arm=arm,turn=j,suite=suite,
                                         messages=list(messages),schema=fmt,reply=raw))
                return raw
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
                row=t.execute(BASE/str(i),Path(d),projects[i],cases[i],arm,fetch)
            row.update(seed=seed,project=i,reason=cases[i]["reason"],suite=suite)
            run.append(LOG,row)
            print(k,seed,i+1,arm,row["status"],row["verdict"]["complete"],flush=True)


@contextmanager
def verify_payloads():
    assert read(LOAD)["model"]==read(t.LOCK)["hash"]
    assert digest(Path(__file__))==read(PLAN)["bridge"]
    turns=iter(lines(RESPONSES))
    original=driver.payload
    def checked(model,schema,messages):
        record=next(turns)
        assert record["messages"]==messages and record["schema"]==schema
        assert record["seed"] in t.SEEDS
        with patch.object(driver,"SEED",record["seed"]):
            return original(model,schema,messages)
    with patch.object(driver,"payload",checked):
        yield
    assert next(turns,None) is None


def count():
    with verify_payloads():
        return count_separate.count()


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    mode,=sys.argv[1:]
    if mode=="--second":
        resume()
    elif mode=="--replay":
        first()
        with verify_payloads():
            t.play(False)
    elif mode=="--record":
        first()
        data=count()
        seal(t.OUT/"accounting.json",data)
        print(data["responses"])
    else:
        raise ValueError(mode)
