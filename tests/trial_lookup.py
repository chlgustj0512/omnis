"""Paired test of the tool grammar. Use the existing typed editor, grader, schedule and recorder."""
from contextlib import nullcontext
from hashlib import sha256
from time import perf_counter
from tempfile import TemporaryDirectory
from collections import Counter
from unittest.mock import patch
from pathlib import Path
import json,sys
import trial_scalar as prev
from trial_scalar import ROOT,HERE,EXE,old,read,digest,seal,lines,local_draft,ARMS,v,cli,shape
from judge_scalar import outputs,paths,execute,grade,decode
import value_menu

OUT=ROOT/"output/lookup-first-0.23"
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/LOOKUP-FIRST-PLAN.md"
DATA=HERE/"layouts_lookup.py"
PROOF=prev.OUT/"verification.json"
HISTORY=[*prev.HISTORY,prev.BASE]

def protocol():
    assert digest(PROOF)=="3a7c09e9344919c4393f8a7aff49e8647c23ea27036eed71d9cf2aed31ee76ec"
    cfg=prev.protocol()
    assert cfg==read(prev.LOCK) and len(HISTORY)==48
    for file in [PROOF,PLAN,Path(__file__),HERE/"count_lookup.py",HERE/"test_lookup.py",Path(value_menu.__file__)]:
        cfg["files"][file.relative_to(ROOT).as_posix()]=digest(file)
    cfg.update(format="omnis-lookup-first/1",order=1390139,listing="withUsage",
               initial=value_menu.schema([]),exposure=dict(focus="always",split="after-list"))
    return cfg

def inspect():
    cfg=read(LOCK)
    assert cfg==protocol()
    batch,suite=read(PROJECTS),read(SUITE)
    assert batch["protocol"]==digest(LOCK) and suite["projects"]==digest(PROJECTS)
    assert batch["builder"]==digest(DATA)
    projects,cases=batch["projects"],suite["cases"]
    assert len(projects)==len(cases)==14
    assert Counter(c["group"] for c in cases)==cfg["groups"]
    assert Counter(c["reason"] for c in cases)==cfg["kinds"]
    profiles=[]
    older=read(prev.OUT/"overlap.json")
    for i,(p,c) in enumerate(zip(projects,cases,strict=True)):
        folder=BASE/str(i)
        assert p["files"]=={f:digest(folder/f) for f in ("app.ons","app.omni")}
        doc=read(folder/"app.ons")
        profile=shape(doc)
        assert profile not in older["shapes"] and profile!=older["development"] and profile not in profiles
        profiles.append(profile)
        assert len(profile)==2 and all(len(x)>=1 for x in profile)
        assert Counter(m for m,_,_,x in paths(doc))=={**dict.fromkeys(p["modules"],p["width"]),p["shared"]:1}
        assert len(set([*p["modules"],p["shared"]]))==3
        assert p["kind"] in ("text","boolean") and p["old"]!=c["new"]
        names=[n["attributes"]["name"] for n in doc["nodes"] if n["kind"]=="function"]
        assert set(p["entries"])<=set(names)
        (step,)=c["steps"]
        q=step["request"]
        assert set(step)=={"request"}
        if c["group"]!="located":
            assert not any(x in q for x in [*names,*p["modules"],p["shared"],".omni","::","@id",*(n["id"] for n in doc["nodes"])])
        if c["group"]=="ask":
            assert c["side"] is None and not c["allow"]
        else:
            assert c["side"] in (0,1) and c["allow"]
            if c["group"]=="located":assert p["modules"][c["side"]]+"::"+p["leaf"] in q
            else:assert c["allow"]==list(range(1,p["width"]+1))
    for group in cfg["groups"]:
        assert {p["kind"] for p,c in zip(projects,cases) if c["group"]==group}=={"text","boolean"}
    assert {len(c["allow"]) for c in cases if c["group"]=="open"}=={1,2}
    overlap=old.run.overlap.compare(BASE,HISTORY)
    assert overlap["sources"]==overlap["distinctSources"]==14
    assert len(set(old.run.overlap.normalized(c["steps"][0]["request"]) for c in cases))==14
    assert not any(overlap[k] for k in ("acrossProjects","repeatedSources","repeatedRequests"))
    overlap.update(shapes=profiles,priorScalarShapes=len(older["shapes"]),distinctShapes=len(profiles))
    return cfg,projects,cases,overlap

def prepare():
    assert not PROJECTS.exists() and not SUITE.exists() and read(LOCK)==protocol()
    import layouts_lookup as layout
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

def controls():
    inputs=inspect()
    with patch.multiple(prev,BASE=BASE,inspect=lambda:inputs):
        result=prev.controls()
    extra=[]
    for i,(p,c) in enumerate(zip(inputs[1],inputs[2],strict=True)):
        if c["group"]=="ask":continue
        with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
            session=v.Session(EXE,BASE/str(i)/"app.ons",observe=True)
            view=session.list(True)
            j,item=next((k,x) for k,x in enumerate(session.known,1) if x["owner"].get("module")==p["shared"])
            assert set(p["entries"])<=set(view["값목록"][j-1]["사용처"])
            dest=Path(tmp)/"bad.ons"
            proposal=session.propose(j,v.spelling(item["before"]),c["new"])
            session.save_copy(dest,*proposal)
            verdict=grade(session,dest,p,c)
            assert not verdict["scope"] and not verdict["behavior"] and not verdict["complete"]
            assert verdict["original"][1]!=verdict["observed"][1] and verdict["original"][2]!=verdict["observed"][2]
            extra.append(i+1)
    result["shared"]=extra
    return result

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
            def fetch(messages,full,j):
                nonlocal cursor
                if not j:
                    assert messages==[dict(role="system",content=cfg["prompt"]),
                                      dict(role="user",content=cases[i]["steps"][0]["request"])]
                assert full==cfg["split"] and j<cfg["turns"]
                fmt=value_menu.schema(messages,after_lookup=arm=="split")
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
                row=execute(BASE/str(i),Path(tmp),projects[i],cases[i],"split",fetch)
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
