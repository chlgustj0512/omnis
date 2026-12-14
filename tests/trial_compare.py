"""Paired optional and automatic review. Only live mode can make inference calls."""
from contextlib import nullcontext
from hashlib import sha256
from time import perf_counter
from tempfile import TemporaryDirectory
from unittest.mock import patch
from pathlib import Path
import sys
import trial_lookup as prev
from trial_lookup import ROOT,HERE,old,read,digest,seal,lines,local_draft,ARMS,v,shape,outputs
from judge_compare import execute,api

OUT=ROOT/"output/compare-0.23"
EXE=OUT/"omnis.exe"
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/COMPARE-PLAN.md"
DATA=HERE/"layouts_compare.py"
PROOF=prev.OUT/"verification.json"
HISTORY=[*prev.HISTORY,prev.BASE]

def cli(*args):return prev.cli(*args,exe=EXE)

def protocol():
    assert digest(PROOF)=="0874035f2a0a9f463687f365e1f7a441f53ceed9a0cd764daf0fc40529563fa1"
    cfg=prev.protocol()
    assert cfg==read(prev.LOCK) and len(HISTORY)==49
    for file in [PROOF,PLAN,Path(__file__),HERE/"judge_compare.py",HERE/"count_compare.py",HERE/"test_compare.py",
                 Path(api.__file__),ROOT/"src/values/compare.inc",ROOT/"build-compare.ps1",OUT/"rebuild.json",EXE]:
        cfg["files"][file.relative_to(ROOT).as_posix()]=digest(file)
    del cfg["split"]
    cfg.update(format="omnis-compare-trial/1",order=1400140,prompt=api.PROMPT,turns=api.TURNS,edits=api.EDITS,
               initial=api.menu(0,0,False),exposure=dict(focus="inspect",split="edit+inspect"))
    return cfg

def inspect():
    cfg=protocol()
    with patch.multiple(prev,BASE=BASE,LOCK=LOCK,SUITE=SUITE,DATA=DATA,PROJECTS=PROJECTS,HISTORY=HISTORY,
                        protocol=lambda:cfg):
        _,projects,cases,overlap=prev.inspect()
    previous=read(prev.OUT/"overlap.json")["shapes"]
    assert all(x not in previous for x in overlap["shapes"])
    overlap["priorLookupShapes"]=len(previous)
    for i,p in enumerate(projects):
        actual=api.public_calls(read(BASE/str(i)/"app.ons"))
        assert [name for name,_ in actual]==p["entries"]
    return cfg,projects,cases,overlap

def controls():
    inputs=inspect()
    with patch.multiple(prev,BASE=BASE,EXE=EXE,inspect=lambda:inputs),patch.object(prev.prev,"EXE",EXE):
        return prev.controls()

def prepare():
    assert not PROJECTS.exists() and not SUITE.exists() and read(LOCK)==protocol()
    import layouts_compare as layout
    projects=[];cases=[]
    for i,(source,p,c) in enumerate(layout.make()):
        folder=BASE/str(i)
        folder.mkdir()
        src=folder/"app.omni"
        src.write_bytes(source.encode())
        package=folder/"app.ons"
        cli("pack",package,src)
        assert cli("run",src)==cli("run",package)==outputs(p,[p["old"]]*2)[0]
        p["files"]={f:digest(folder/f) for f in ("app.ons","app.omni")}
        projects.append(p);cases.append(c)
    seal(PROJECTS,dict(protocol=digest(LOCK),builder=digest(DATA),projects=projects))
    seal(SUITE,dict(projects=digest(PROJECTS),cases=cases))
    seal(OUT/"overlap.json",inspect()[3])

def play(live):
    cfg,projects,cases,overlap=inspect()
    assert read(OUT/"controls.json")["modelCalls"]==0 and overlap==read(OUT/"overlap.json")
    suite=digest(SUITE)
    start=BASE/"started.json"
    meta=dict(suite=suite,protocol=digest(LOCK))
    if live:
        assert not any(p.exists() for p in [start,LOG,RESPONSES])
        seal(start,meta)
        (BASE/"usage").mkdir()
    assert read(start)==meta
    rows,turns=([],[]) if live else (lines(LOG),lines(RESPONSES))
    cursor=0
    model=cfg["model"]
    with old.driver.old.server() if live else nullcontext() as tags:
        if live:
            assert tags[model]==cfg["hash"]
            begin=perf_counter()
            old.driver.model_trials.api("/api/generate",dict(model=model,prompt="",stream=False,
                                        keep_alive="10m",options=cfg["options"]))
            seal(BASE/"load.json",dict(model=tags[model],ms=round(1000*(perf_counter()-begin),3)))
        for k,(seed,i,arm) in enumerate(old.schedule(cfg,cases)):
            def fetch(messages,fmt,j):
                nonlocal cursor
                if not j:
                    assert messages==[dict(role="system",content=cfg["prompt"]),
                                      dict(role="user",content=cases[i]["steps"][0]["request"])]
                assert j<cfg["turns"] and (j or fmt==cfg["initial"])
                reply=old.meter.capture(BASE/"usage"/f"{k:02d}-{j}",messages,seed,model,fmt) if live else turns[cursor]["reply"]
                event=dict(seed=seed,project=i,arm=arm,turn=j,suite=suite,messages=list(messages),schema=fmt,reply=reply)
                if live:old.run.append(RESPONSES,event)
                else:assert event==turns[cursor]
                cursor+=1
                payload=old.meter.payload(model,fmt,messages,seed)
                assert 0<reply["input"]<cfg["options"]["num_ctx"]-cfg["options"]["num_predict"]
                assert reply["requestHash"]==sha256(payload).hexdigest() and reply["requestBytes"]==len(payload)
                return reply
            with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
                # Force exactly the same expanded list and the same native checks on each side.
                row=execute(EXE,BASE/str(i),Path(tmp),projects[i],cases[i],arm,fetch)
            row.update(arm=arm,seed=seed,project=i,reason=cases[i]["reason"],suite=suite)
            if live:old.run.append(LOG,row)
            else:
                row["stats"]["ms"]=rows[k]["stats"]["ms"]
                assert row==rows[k],(i,seed,arm)
            print(k+1,seed,i+1,arm,row["status"],row["verdict"]["complete"],flush=True)
    if not live:assert cursor==len(turns) and len(rows)==len(cases)*len(old.SEEDS)*len(ARMS)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    mode,=sys.argv[1:]
    if mode=="--freeze":
        assert not BASE.exists() and not DATA.exists()
        cfg=protocol()
        BASE.mkdir()
        seal(LOCK,cfg)
        print(digest(LOCK))
    elif mode=="--prepare":prepare()
    elif mode=="--controls":
        result=controls()
        seal(OUT/"controls.json",result)
        print(result["counts"],result["shared"])
    elif mode=="--live":
        with local_draft.private():play(True)
    elif mode=="--replay":
        play(False)
        seal(OUT/"replay.json",dict(log=digest(LOG),responses=digest(RESPONSES),cases=digest(SUITE),
            sessions=len(lines(LOG)),modelCalls=0,originalTime=True))
    else:raise ValueError(mode)
