"""Paired advisory and enforced scope review. Only live mode can make inference calls."""
from contextlib import nullcontext
from hashlib import sha256
from time import perf_counter
from tempfile import TemporaryDirectory
from unittest.mock import patch
from pathlib import Path
import sys
import trial_compare as prev
from collections import Counter
import json
from test_scalar import cli as native
from judge_public import grade,outputs,requested,arguments,PUBLIC
from trial_lookup import ROOT,HERE,old,read,digest,seal,lines,local_draft,ARMS,v,shape
from judge_public import execute,api

OUT=ROOT/"output/examples-0.23"
EXE=OUT/"omnis.exe"
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/PUBLIC-PLAN.md"
DATA=HERE/"layouts_public.py"
PROOF=prev.OUT/"verification.json"
HISTORY=[*prev.HISTORY,prev.BASE]

def cli(*args):return native(*args,exe=EXE)

def protocol():
    assert digest(PROOF)=="6e3b15d0a626e739de15e67e798da73084692784006b4cd93237f81f8561a732"
    cfg=prev.protocol()
    assert cfg==read(prev.LOCK) and len(HISTORY)==50
    for file in [PROOF,PLAN,Path(__file__),HERE/"judge_public.py",HERE/"count_public.py",HERE/"test_public.py",
                 Path(api.__file__),ROOT/"src/values/examples.inc",ROOT/"build-examples.ps1",OUT/"rebuild.json",EXE]:
        cfg["files"][file.relative_to(ROOT).as_posix()]=digest(file)
    cfg.update(format="omnis-public-trial/1",order=1410141,kinds=dict(text=4,integer=4,located=2,unclear=4),prompt=api.PROMPT,turns=api.TURNS,edits=api.EDITS,
               initial=api.menu(0,0,False),exposure=dict(focus="advisory",split="enforced"))
    return cfg

def inspect():
    cfg=protocol()
    assert cfg==read(LOCK)
    batch,suite=read(PROJECTS),read(SUITE)
    assert batch["protocol"]==digest(LOCK) and suite["projects"]==digest(PROJECTS)
    assert batch["builder"]==digest(DATA)
    projects,cases=batch["projects"],suite["cases"]
    assert len(projects)==len(cases)==14
    assert Counter(c["group"] for c in cases)==cfg["groups"]
    assert Counter(c["reason"] for c in cases)==cfg["kinds"]
    profiles=[]
    previous=[s for out in [prev.OUT,prev.prev.OUT,prev.prev.prev.OUT] for s in read(out/"overlap.json")["shapes"]]
    for i,(p,c) in enumerate(zip(projects,cases,strict=True)):
        folder=BASE/str(i)
        assert p["files"]=={f:digest(folder/f) for f in ("app.ons","app.omni","public.examples")}
        doc=read(folder/"app.ons")
        assert doc["revision"]==p["revision"]
        spec=read(folder/"public.examples")
        assert set(spec)=={"format","cases","contractsSha256","packageId"}
        assert all(set(r)=={"entry","id","args"} for r in spec["cases"])
        assert [(r["entry"],r["args"]) for r in spec["cases"]]==[(e,[str(k)]) for k in PUBLIC for e in p["entries"]]
        profile=shape(doc)
        assert profile not in previous and profile not in profiles
        profiles.append(profile)
        names=[n["attributes"]["name"] for n in doc["nodes"] if n["kind"]=="function"]
        assert len(set([*p["modules"],p["shared"]]))==3 and set(p["entries"])<=set(names)
        (step,)=c["steps"]
        q=step["request"]
        assert set(step)=={"request"}
        if c["group"]!="located":
            assert not any(x in q for x in [*names,*p["modules"],p["shared"],".omni","::","@id",*(n["id"] for n in doc["nodes"])])
        if c["group"]=="ask":
            assert c["allow"]==[[],[]] and requested(q)==1
        else:
            assert requested(q)==sum(bool(a) for a in c["allow"])==sum(x!=p["old"] for x in c["wanted"])
            for j,a in enumerate(c["allow"]):
                if a:
                    assert c["wanted"][j] in q
                    if c["group"]=="located":assert p["modules"][j]+"::"+p["leaf"] in q and len(a)==1
                    else:assert a==list(range(1,p["width"]+1))
    for group in cfg["groups"]:
        assert {p["kind"] for p,c in zip(projects,cases) if c["group"]==group}=={"text","integer"}
    assert Counter(requested(c["steps"][0]["request"]) for c in cases if c["group"]=="open")=={1:6,2:2}
    overlap=old.run.overlap.compare(BASE,HISTORY)
    assert overlap["sources"]==overlap["distinctSources"]==14
    assert len(set(old.run.overlap.normalized(c["steps"][0]["request"]) for c in cases))==14
    assert not any(overlap[k] for k in ("acrossProjects","repeatedSources","repeatedRequests"))
    overlap.update(shapes=profiles,priorShapes=len(previous),distinctShapes=len(profiles))
    return cfg,projects,cases,overlap

def controls():
    _,projects,cases,_=inspect()
    counter=Counter()
    for i,(p,c) in enumerate(zip(projects,cases,strict=True)):
        if c["group"]=="ask":continue
        folder=BASE/str(i)
        def exercise(which):
            with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
                editor=api.PublicReview(EXE,folder/"app.ons",p["revision"],folder/"public.examples",
                    p["files"]["public.examples"],tmp,required=requested(c["steps"][0]["request"]))
                listing=editor.act(dict(tool="list"))["값목록"]
                def change(module,at,new):
                    item,=[x for x in listing if x["함수"].startswith(module+"::") and x["순번"]==at]
                    return dict(site=item["site"],old=item["값"],new=new)
                side=next(j for j,a in enumerate(c["allow"]) if a)
                value=c["wanted"][side]
                if which=="shared":edits=[change(p["shared"],1,value)]
                elif which=="wrong":edits=[change(p["modules"][1-side],1,value)]
                elif which=="outside":edits=[change(p["modules"][side],3-c["allow"][side][0],value)]
                else:edits=[change(p["modules"][j],a[which],c["wanted"][j]) for j,a in enumerate(c["allow"]) if a]
                view=editor.act(dict(tool="edit",changes=edits))
                if which=="shared":
                    assert not view["확정가능"] and view["바뀐기능수"]==2 and view["바뀐예시수"]==4
                else:
                    editor.act(dict(tool="apply"))
                    v=grade(editor.engine,Path(tmp)/"reviewed.ons",p,c)
                    if which=="wrong":assert not v["complete"] and not v["behavior"]
                    elif which=="outside":assert v["behavior"] and not v["scope"] and not v["complete"]
                    else:assert v["complete"] and view["바뀐예시수"]==2*view["바뀐기능수"]
                counter[str(which)]+=1
        exercise(0)
        if any(len(a)>1 for a in c["allow"]):exercise(-1)
        if requested(c["steps"][0]["request"])==1:
            exercise("wrong");exercise("shared")
        if c["group"]=="located":exercise("outside")
    return dict(modelCalls=0,counts=dict(counter),suite=digest(SUITE))

def prepare():
    assert not PROJECTS.exists() and not SUITE.exists() and read(LOCK)==protocol()
    import layouts_public as layout
    projects=[];cases=[]
    for i,(source,p,c) in enumerate(layout.make()):
        folder=BASE/str(i)
        folder.mkdir()
        src=folder/"app.omni"
        src.write_bytes(source.encode())
        package=folder/"app.ons"
        cli("pack",package,src)
        assert cli("run",src)==cli("run",package)==outputs(p,[p["old"]]*2)[0]
        p["revision"]=read(package)["revision"]
        cli("pin-examples",package,p["revision"],folder/"public.examples",*arguments(p["entries"],PUBLIC))
        p["files"]={f:digest(folder/f) for f in ("app.ons","app.omni","public.examples")}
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
        print(result["counts"])
    elif mode=="--live":
        with local_draft.private():play(True)
    elif mode=="--replay":
        play(False)
        seal(OUT/"replay.json",dict(log=digest(LOG),responses=digest(RESPONSES),cases=digest(SUITE),
            sessions=len(lines(LOG)),modelCalls=0,originalTime=True))
    else:raise ValueError(mode)
