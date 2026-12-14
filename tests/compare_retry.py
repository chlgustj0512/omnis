"""Opt-in local follow-up to trial 149. No CI or checkout model calls.

Full preparation needs the previous 59 suites for the non-overlap audit.
Only --live opens a private, loopback-only Ollama service. Do not resume a
partly metered request. --replay uses stored replies with original timing.
"""
import argparse
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import json
import sys
import time
from contextlib import nullcontext

import trial_guard as prior
from trial_guard import ROOT,read,digest,seal
from bound_review import BoundReview
from guard_review import GuardReview

trial = prior.h.t
judge = prior.h.judge
old = trial.old
MODELS = {"qwen2.5-coder:7b":"dae161e27b0e90dd1856c8bb3209201fd6736d8eb66298e75ed87571486f4364",
          "llama3.1:8b":"46e0c10c039e019119339687c3c1757cc81b9da49709a3b3924863ba87ca666e"}
DATA = Path(__file__).with_name("retry_examples.py")
BASE = ROOT/"tmp/retry-150"
LOCK = BASE/"protocol.json"
CASES = BASE/"cases.json"
RESULT = BASE/"result.json"
EXE = ROOT/"build/first/omnis.exe"


def protocol():
    original = read(prior.LOCK)
    assert all(digest(ROOT/name)==value for name,value in original["files"].items())
    assert old.driver.model_trials.OPTIONS==original["options"]
    assert digest(EXE)==digest(trial.EXE)
    assert original["turns"]==judge.TURNS==5
    return dict(previous=digest(prior.LOCK),source=digest(Path(__file__)),
                extension=digest(ROOT/"src/tools/bound_review.py"),exe=digest(EXE),
                prompt=prior.COMMON,models=MODELS,options=original["options"],seed=17,
                attempts=2,turns=5,public=prior.PUBLIC,check=prior.CHECK,
                factor=["keep","bound"],groups=["open"]*4+["located","ask"],
                accept="Report paired counts; no default change on this pilot.")


def make(*args,by=False):
    cls = BoundReview if by else GuardReview
    return cls(*args,image=prior.h.FILTER,by_condition=True,
               writable=prior.h.public_settings(args[3]),guard=prior.GUARD)


def prepare():
    import retry_examples
    projects = []
    cases = []
    for i,(source,p,c) in enumerate(retry_examples.make()):
        folder = BASE/str(i)
        folder.mkdir()
        src = folder/"app.omni"
        app = folder/"app.ons"
        src.write_bytes(source.encode())
        trial.pack(src,app)
        p["revision"] = read(app)["revision"]
        trial.pin(app,folder/"public.examples",[(name,[str(k)]) for k in prior.PUBLIC for name in p["entries"]])
        p["files"] = {name:digest(folder/name) for name in ("app.omni","app.ons","public.examples")}
        assert len(prior.h.public_settings(app))==2
        msg = c["steps"][0]["request"]
        if c["group"]!="located":
            assert not any(x in msg for x in [*p["entries"],*p["modules"],p["leaf"],"::","@id",".omni"])
        projects.append(p)
        cases.append(c)
    assert [c["group"] for c in cases]==read(LOCK)["groups"]
    seal(CASES,dict(protocol=digest(LOCK),builder=digest(DATA),projects=projects,cases=cases))
    audit = old.run.overlap.compare(BASE,[*prior.HISTORY,prior.BASE])
    assert audit["sources"]==audit["distinctSources"]==6
    assert not audit["repeatedRequests"] and not audit["repeatedSources"] and not audit["acrossProjects"]
    with patch.multiple(trial,BASE=BASE,SUITE=CASES,inspect=lambda:(None,projects,cases,audit)):
        controls = trial.controls()
    assert controls["counts"]["valid"]==5 and controls["counts"]["alternate"]>=1
    seal(BASE/"control.json",dict(overlap=audit,controls=controls))
    print(audit,controls)


def run(live):
    suite = read(CASES)
    control = read(BASE/"control.json")
    assert suite["protocol"]==digest(LOCK) and suite["builder"]==digest(DATA)
    assert control["controls"]["suite"]==digest(CASES)
    for i,p in enumerate(suite["projects"]):
        assert all(digest(BASE/str(i)/f)==sha for f,sha in p["files"].items())
    if live:
        (BASE/"usage").mkdir()
    rows = []
    seed = read(LOCK)["seed"]
    with trial.local_draft.private() if live else nullcontext(), old.driver.old.server() if live else nullcontext() as tags:
        for m,(model,sha) in enumerate(MODELS.items()):
            if live:
                assert tags[model]==sha
                old.driver.model_trials.api("/api/generate",dict(model=model,prompt="",stream=False,keep_alive="5m",
                                                                  options=old.driver.model_trials.OPTIONS))
            for i,(p,c) in enumerate(zip(suite["projects"],suite["cases"],strict=True)):
                for b in range(2):
                    arm = ("keep","bound")[(i+m+b)%2]
                    prefix = f"{m}-{i}-{arm}"
                    def fetch(messages,schema,j):
                        if not j:
                            assert messages==[dict(role="system",content=prior.COMMON),
                                              dict(role="user",content=c["steps"][0]["request"])]
                        where = BASE/"usage"/(prefix+"-"+str(j))
                        reply = old.meter.capture(where,messages,seed,model,schema) if live else read(where/"raw.json")
                        if live: seal(where/"raw.json",reply)
                        assert reply["requestHash"]==sha256(old.meter.payload(model,schema,messages,seed)).hexdigest()
                        assert 0<reply["input"]<8192-180
                        return reply
                    with TemporaryDirectory(dir=BASE) as work:
                        r = judge.execute(EXE,BASE/str(i),Path(work),p,c,"split" if arm=="bound" else "focus",fetch)
                    saved = BASE/(prefix+".json")
                    if live: seal(saved,r)
                    else:
                        r["stats"]["ms"]=read(saved)["stats"]["ms"]
                        assert read(saved)==r
                    v = r["verdict"]
                    observed = v.get("observed",[])
                    public = 1+2*len(prior.PUBLIC)
                    q = v.get("question","")
                    steps = r["history"]
                    assert r["stats"]["modelCalls"]==len(steps)
                    stats = dict(r["stats"],validationRuns=sum(k in ("run-many","run-examples","compare-examples")
                                                               for k in r["commands"]))
                    rows.append(dict(model=model,case=i,arm=arm,group=c["group"],stats=stats,
                                     status=r["status"],scope=v["scope"],behavior=v["behavior"],
                                     complete=v["complete"],publicMatch=bool(observed) and
                                     observed[:public]==v["wanted"][:public],question=q,
                                     goalBlocks=sum(s.get("response",{}).get("error")=="E_GOAL_MISMATCH" for s in steps)))
                    print(len(rows),prefix,r["status"],flush=True)
    report = dict(protocol=digest(LOCK),suite=digest(CASES),runner=digest(EXE),models=MODELS,
                  tasks=[c["steps"][0]["request"] for c in suite["cases"]],
                  overlap=control["overlap"],controls=control["controls"],rows=rows)
    if live: seal(RESULT,report)
    else: assert report==read(RESULT)


def main():
    if not __debug__: raise ValueError("Assertions required")
    action, = sys.argv[1:]
    if action=="--freeze":
        assert not DATA.exists()
        cfg = protocol()
        BASE.mkdir()
        seal(LOCK,cfg)
        return
    assert json.loads(json.dumps(protocol()))==read(LOCK)
    with prior.environment(), patch.object(prior.h,"make_editor",make),patch.object(trial.adapter,"AimReview",make):
        if action=="--prepare": prepare()
        elif action in ("--live","--replay"): run(action=="--live")
        else: raise ValueError(action)


if __name__=="__main__":
    main()
