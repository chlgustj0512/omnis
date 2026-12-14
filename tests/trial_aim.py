"""Frozen, paired local trial. Only --live can call an inference server."""
from collections import Counter
from contextlib import nullcontext
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter
import json,sys
import trial_route as prior
from trial_route import ROOT,HERE,old,read,digest,seal,lines,local_draft,ARMS,v,shape,EXE
from test_aim import OUT,LIB,RULE,WITNESS
from native_echo import run,pack,pin
import judge_aim as judge
import aim_review as adapter

PROOF=prior.OUT/"verification.json"
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/AIM-PLAN.md"
DATA=HERE/"layouts_aim.py"
HISTORY=[*prior.HISTORY,prior.BASE]

def protocol():
    assert digest(PROOF)=="ceb581553ab56628d825fb4517eb4b42cb8e0c90a8ea8987eaea5308ed5d5bed"
    cfg=prior.protocol()
    assert cfg==read(prior.LOCK) and len(HISTORY)==56
    assert digest(EXE)==read(PROOF)["compiler"] and digest(LIB)==adapter.AIM_SHA
    for f in (PROOF,PLAN,EXE,Path(__file__),LIB,RULE,WITNESS,Path(adapter.__file__),Path(judge.__file__),
                HERE/"count_aim.py",HERE/"test_aim.py",OUT/"precheck.json",ROOT/"src/tools/alternative_review.py",
                HERE/"acceptance_pages.py",HERE/"cost_approval.py"):
        cfg["files"][f.relative_to(ROOT).as_posix()]=digest(f)
    assert len(read(OUT/"precheck.json")["copies"])==4
    for key in ("charge","listing","prompt"):cfg.pop(key,None)
    cfg.update(format="omnis-aim-trial/1",order=1470147,
         exposure=dict(focus="recommend edit",split="recommend seek"),
         prompts={arm:judge.prompt(arm) for arm in ARMS},initial=adapter.interface(0,0,0,{}),
         groups=dict(open=8,located=2,ask=2),kinds=dict(text=2,integer=4,boolean=2,located=2,unclear=2),
         trials=48,plansPerProposal=adapter.MAX_PLANS,changes=adapter.WIDTH,turns=judge.TURNS,edits=adapter.MAX_PROPOSALS)
    assert cfg["prompts"]["focus"].replace("edit부터","seek부터")==cfg["prompts"]["split"]
    return cfg

def inspect():
    cfg=protocol()
    assert cfg==read(LOCK)
    batch,suite=read(PROJECTS),read(SUITE)
    assert batch["protocol"]==digest(LOCK) and suite["projects"]==digest(PROJECTS) and batch["builder"]==digest(DATA)
    projects,cases=batch["projects"],suite["cases"]
    assert len(projects)==len(cases)==12 and Counter(c["group"] for c in cases)==cfg["groups"]
    assert Counter(c["reason"] for c in cases)==cfg["kinds"]
    forms=[]
    seen=[]
    for directory in HISTORY[-9:]:
        report=read(directory.parent/"overlap.json")
        seen.extend(report.get("shapes",[]))
    for i,(p,c) in enumerate(zip(projects,cases,strict=True)):
        directory=BASE/str(i)
        assert p["files"]=={f:digest(directory/f)for f in ("app.ons","app.omni","public.examples")}
        doc=read(directory/"app.ons")
        assert doc["revision"]==p["revision"]
        forms.append(shape(doc))
        spec=read(directory/"public.examples")
        assert all(set(r)=={"entry","id","args"} for r in spec["cases"])
        assert [(r["entry"],r["args"])for r in spec["cases"]]==[(entry,[str(k)]) for k in judge.PUBLIC for entry in p["entries"]]
        names=[n["attributes"]["name"] for n in doc["nodes"] if n["kind"]=="function"]
        assert names.count(p["leaf"])==2 and set(p["entries"])<=set(names)
        q,=c["steps"];msg=q["request"]
        assert set(q)=={"request"}
        if c["group"]!="located":
            assert not any(x in msg for x in [*names,*p["modules"],".omni","::","@id",*(n["id"] for n in doc["nodes"])])
        if c["group"]=="ask":
            assert c["allow"]==[[],[]] and len(c["choice"])==2 and c["missing"] and c["accept"]
        else:
            for j,allowed in enumerate(c["allow"]):
                assert (c["wanted"][j]!=p["old"])==bool(allowed)
                if allowed and c["group"]=="located":assert p["modules"][j]+"::"+p["leaf"] in msg
    overlap=old.run.overlap.compare(BASE,HISTORY)
    assert overlap["sources"]==overlap["distinctSources"]==12 and not any(overlap[k] for k in ("repeatedSources","repeatedRequests","acrossProjects"))
    assert len(set(old.run.overlap.normalized(c["steps"][0]["request"])for c in cases))==12
    overlap.update(shapes=forms,priorShapes=len(seen),repeatedShapes=[i+1 for i,x in enumerate(forms)if x in seen],
                   distinctShapes=len(set(map(str,forms))))
    return cfg,projects,cases,overlap

def prepare():
    import layouts_aim
    assert read(LOCK)==protocol() and not PROJECTS.exists() and not SUITE.exists()
    projects=[];cases=[]
    for i,(source,p,c) in enumerate(layouts_aim.make()):
        directory=BASE/str(i)
        directory.mkdir()
        src=directory/"app.omni"
        src.write_bytes(source.encode())
        app=directory/"app.ons"
        pack(src,app)
        assert run("run",src).decode().strip()==run("run",app).decode().strip()==judge.outputs(p,[p["old"]]*2)[0]
        p["revision"]=read(app)["revision"]
        pin(app,directory/"public.examples",[(name,[str(k)]) for k in judge.PUBLIC for name in p["entries"]])
        p["files"]={f:digest(directory/f)for f in ("app.ons","app.omni","public.examples")}
        projects.append(p);cases.append(c)
    seal(PROJECTS,dict(protocol=digest(LOCK),builder=digest(DATA),projects=projects))
    seal(SUITE,dict(projects=digest(PROJECTS),cases=cases))
    seal(OUT/"overlap.json",inspect()[3])

def controls():
    _,projects,cases,_=inspect()
    totals=Counter()
    for i,(p,c) in enumerate(zip(projects,cases,strict=True)):
        if c["group"]=="ask":continue
        def exercise(mode):
            with TemporaryDirectory(dir=ROOT/"tmp") as home:
                directory=BASE/str(i)
                h=adapter.AimReview(EXE,LIB,WITNESS,directory/"app.ons",p["revision"],
                     directory/"public.examples",p["files"]["public.examples"],home)
                menu=h.act(dict(tool="list"))["위치"]
                def edit(j,at,value):
                    row,=[r for r in menu if r[1]==p["modules"][j]+"::"+p["leaf"] and r[3]==at]
                    return dict(site=row[0],old=row[5],new=str(value).lower() if type(value)is bool else value)
                side=next(k for k,x in enumerate(c["allow"])if x)
                if mode=="other":changes=[edit(1-side,1,c["wanted"][side])]
                elif mode=="outside":changes=[edit(side,3-c["allow"][side][0],c["wanted"][side])]
                else:changes=[edit(j,locs[0 if mode=="valid" else -1],c["wanted"][j]) for j,locs in enumerate(c["allow"]) if locs]
                view=h.act(dict(tool="edit",changes=changes))
                h.act(dict(tool="apply",candidate=view["후보"][0]["candidate"]))
                v=judge.grade(h.engine,h.destination,p,c)
                h.engine.current()
                assert v["complete"]==(mode in ("valid","alternate"))
                if mode=="outside":assert v["behavior"] and not v["scope"]
                if mode=="other":assert not v["behavior"] and not v["scope"]
                totals[mode]+=1
        exercise("valid")
        if any(len(x)>1 for x in c["allow"]):exercise("alternate")
        if sum(bool(x) for x in c["allow"])==1:exercise("other")
        if c["group"]=="located":exercise("outside")
    return dict(modelCalls=0,counts=dict(totals),suite=digest(SUITE))

def play(live=False):
    cfg,projects,cases,overlap=inspect()
    controls=read(OUT/"controls.json")
    assert controls["suite"]==digest(SUITE) and controls["counts"]["valid"]==10 and read(OUT/"overlap.json")==overlap
    start=BASE/"started.json"
    meta=dict(suite=digest(SUITE),protocol=digest(LOCK),controls=digest(OUT/"controls.json"))
    if live:
        assert not any(p.exists() for p in (start,LOG,RESPONSES))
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
            old.driver.model_trials.api("/api/generate",dict(model=model,prompt="",stream=False,keep_alive="10m",options=cfg["options"]))
            seal(BASE/"load.json",dict(model=tags[model],ms=round(1000*(perf_counter()-begin),3)))
        for k,(seed,i,arm) in enumerate(old.schedule(cfg,cases)):
            def fetch(messages,fmt,j):
                nonlocal cursor
                if not j:
                    assert messages==[dict(role="system",content=cfg["prompts"][arm]),
                                      dict(role="user",content=cases[i]["steps"][0]["request"])]
                assert j<cfg["turns"] and (j or fmt==cfg["initial"])
                reply=old.meter.capture(BASE/"usage"/f"{k:02d}-{j}",messages,seed,model,fmt) if live else turns[cursor]["reply"]
                event=dict(seed=seed,project=i,arm=arm,turn=j,suite=meta["suite"],messages=list(messages),schema=fmt,reply=reply)
                if live:old.run.append(RESPONSES,event)
                else:assert event==turns[cursor]
                cursor+=1
                payload=old.meter.payload(model,fmt,messages,seed)
                assert 0<reply["input"]<cfg["options"]["num_ctx"]-cfg["options"]["num_predict"]
                assert reply["requestHash"]==sha256(payload).hexdigest() and reply["requestBytes"]==len(payload)
                return reply
            with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
                r=judge.execute(EXE,BASE/str(i),Path(tmp),projects[i],cases[i],arm,fetch)
            r.update(seed=seed,project=i,reason=cases[i]["reason"],suite=meta["suite"])
            if live:old.run.append(LOG,r)
            else:
                r["stats"]["ms"]=rows[k]["stats"]["ms"]
                assert r==rows[k],k
            print(k+1,flush=True)
    if not live:assert cursor==len(turns) and len(rows)==cfg["trials"]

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
    elif mode=="--controls":seal(OUT/"controls.json",controls())
    elif mode=="--live":
        with local_draft.private():play(True)
    elif mode=="--replay":
        play()
        seal(OUT/"replay.json",dict(log=digest(LOG),responses=digest(RESPONSES),sessions=len(lines(LOG)),
                    modelCalls=0,originalTime=True,host=digest(EXE),suite=digest(SUITE)))
    else:raise ValueError(mode)
