"""Prospective comparison. One optional caller expansion, identical write policy."""
from contextlib import nullcontext
from hashlib import sha256
from collections import Counter
import reach_fixture as f
from reach_fixture import ROOT, Path, driver, run, prior, read, digest, literal, view, perf_counter, tempfile, sys, patch

OUT=ROOT/"output/reach-0.23"
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/n for n in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/REACH-PLAN.md"
ARMS=("direct","expand")
GROUPS=dict(open=8,located=2,ask=2)
HISTORY=[*prior.HISTORY,prior.BASE]
MODEL=run.MODEL
seal=driver.sealed
lines=prior.lines


def protocol():
    previous=prior.OUT/"verification.json"
    assert digest(previous)=="02f2a7d0419730edf34191e0e83802453d6e4f429c4e0d944d1ac4b1502fbc97"
    paths=[Path(__file__),PLAN,f.SRC,f.EXE,f.BEFORE,previous,prior.LOCK,
           ROOT/"tests/test_reach.py",ROOT/"tests/source_fixture.py",
           *(Path(m.__file__) for m in (f,literal,literal.ui,literal.ui.base,f.flow,f.flow.client,
                                        driver,driver.old,driver.model_trials,run.overlap,run.prior))]
    assert read(prior.LOCK)["options"]==driver.model_trials.OPTIONS
    return dict(format="reach/1",model=MODEL,hash=read(prior.LOCK)["hash"],
                options=driver.model_trials.OPTIONS,seed=driver.SEED,order=11629,arms=list(ARMS),
                groups=GROUPS,prompt=view.PROMPT,schema=literal.ui.base.SCHEMA,
                turns=literal.ui.base.TURNS,edits=literal.ui.base.ATTEMPTS,
                files={p.relative_to(ROOT).as_posix():digest(p) for p in paths})


def inspect():
    cfg=read(LOCK)
    from path_reach import check
    check(cfg,protocol())
    corpus=read(PROJECTS)
    suite=read(SUITE)
    assert corpus["protocol"]==digest(LOCK) and suite["projects"]==digest(PROJECTS)
    for k,doc in (("projects",corpus),("requests",suite)):
        assert doc["builder"]==digest(ROOT/f"tests/{k}_reach.py")
    projects=corpus["projects"]
    cases=suite["cases"]
    assert len(projects)==len(cases) and Counter(c["group"] for c in cases)==GROUPS
    assert len(set(c["steps"][0]["request"] for c in cases))==len(cases)
    assert sum(len(c["allow"])>1 for c in cases if c["group"]=="open")>=2
    for i,(p,c) in enumerate(zip(projects,cases)):
        directory=BASE/str(i)
        assert literal.files(directory)==p["files"]
        assert len(c["steps"])==1 and set(c["steps"][0])=={"request"}
        text=c["steps"][0]["request"]
        side=c["side"]
        if c["group"]=="ask":
            assert side is None and not c["allow"] and all(r not in text for r in p["roles"])
        else:
            assert side in (0,1) and c["allow"] and c["new"]!=p["old"]
            assert set(c["allow"])<=set(range(len(p["branches"][side])))-{p["shared"][side]}
            if c["group"]=="open":
                assert all(word not in text for word in [*p["names"],p["func"],p["audit"],".omni","::",
                    *(s for branches in p["branches"] for b in branches for s in b)])
            else:
                j,=c["allow"]
                assert p["names"][side]+"::"+p["branches"][side][j][0] in text
    overlap=run.overlap.compare(BASE,HISTORY)
    assert not any(overlap[k] for k in ("acrossProjects","repeatedSources","repeatedRequests"))
    return cfg,projects,cases,overlap


def play(live):
    cfg,projects,cases,screen=inspect()
    assert screen==read(OUT/"overlap.json")
    startfile=BASE/"started.json"
    if live:
        assert not any(p.exists() for p in (startfile,RESPONSES,LOG))
        seal(startfile,dict(suite=digest(SUITE),protocol=digest(LOCK)))
    assert read(startfile)==dict(suite=digest(SUITE),protocol=digest(LOCK))
    suite=digest(SUITE)
    old,turns=([],[]) if live else (lines(LOG),lines(RESPONSES))
    cursor=0
    with driver.old.server() if live else nullcontext() as tags:
        if live:
            assert tags[MODEL]==cfg["hash"]
            t=perf_counter()
            driver.model_trials.api("/api/generate",dict(model=MODEL,prompt="",stream=False,
                                    keep_alive="10m",options=cfg["options"]))
            seal(BASE/"load.json",dict(model=tags[MODEL],ms=round((perf_counter()-t)*1000,3)))
        with patch.object(run.prior,"ARMS",ARMS):
            schedule=list(run.prior.schedule(cfg,cases))
        assert len(set(schedule))==len(schedule)==len(cases)*2
        for pos,(i,arm) in enumerate(schedule):
            def fetch(messages,schema,j):
                nonlocal cursor
                if j==0:
                    assert messages==[dict(role="system",content=cfg["prompt"]),
                                      dict(role="user",content=cases[i]["steps"][0]["request"])]
                assert schema==cfg["schema"] and j<cfg["turns"]
                reply=driver.captured(messages,driver.SEED,MODEL,schema) if live else turns[cursor]["reply"]
                row=dict(project=i,arm=arm,turn=j,suite=suite,messages=list(messages),schema=schema,reply=reply)
                if live:
                    run.append(RESPONSES,row)
                else:
                    assert turns[cursor]==row
                cursor+=1
                payload=driver.payload(MODEL,schema,messages)
                assert 0<reply["input"]<cfg["options"]["num_ctx"]-cfg["options"]["num_predict"]
                assert reply["requestHash"]==sha256(payload).hexdigest() and reply["requestBytes"]==len(payload)
                return reply
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
                result=f.evaluate(BASE/str(i),Path(d),projects[i],cases[i],arm,fetch)
            result.update(project=i,suite=suite)
            if live:
                run.append(LOG,result)
            else:
                result["stats"]["ms"]=old[pos]["stats"]["ms"]
                assert result==old[pos],(i,arm)
            print(pos+1,i+1,arm,result["status"],result["verdict"]["complete"],flush=True)
        if not live:
            assert len(old)==len(schedule) and cursor==len(turns)


class Changed(Exception):
    pass


def control():
    _,projects,cases,_=inspect()
    records=[]
    turns=lines(RESPONSES)
    for i,case in enumerate(cases):
        prior_rows=[h for h in turns if h["project"]==i and h["arm"]=="direct"]
        accepted=[]
        def replay(messages,schema,j):
            if j>=len(prior_rows) or prior_rows[j]["messages"]!=messages or prior_rows[j]["schema"]!=schema:
                raise Changed
            accepted.append(j)
            return prior_rows[j]["reply"]
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            try:
                r=f.evaluate(BASE/str(i),Path(d),projects[i],case,"expand",replay)
                outcome=r["verdict"]
            except Changed:
                outcome="different-input"
        assert accepted
        records.append(dict(project=i,identical=len(accepted),outcome=outcome))
    return records


def report():
    _,projects,cases,_=inspect()
    rows=lines(LOG)
    assert Counter((r["project"],r["arm"]) for r in rows)==Counter((i,k) for i in range(len(cases)) for k in ARMS)
    pairs=[]
    totals={}
    for group,size in GROUPS.items():
        totals[group]={}
        for arm in ARMS:
            batch=[r for r in rows if r["arm"]==arm and r["group"]==group]
            assert len(batch)==size
            count=sum(r["verdict"]["asked" if group=="ask" else "complete"] for r in batch)
            costs={k:round(sum(r["stats"][k] for r in batch),3) for k in batch[0]["stats"]}
            totals[group][arm]=dict(completed=count,all=size,rate=count/size,totals=costs,
                perSuccess={k:round(v/count,4) for k,v in costs.items()} if count else None,
                wrongSave=sum(r["verdict"]["saved"] and not r["verdict"]["complete"] for r in batch),
                asks=sum(r["verdict"]["asked"] for r in batch))
    for i,case in enumerate(cases):
        a,b=[next(r for r in rows if r["arm"]==arm and r["project"]==i) for arm in ARMS]
        pairs.append(dict(case=i+1,group=case["group"],sameFirst=a["turns"][0]["action"]==b["turns"][0]["action"],
             complete=[x["verdict"]["complete"] for x in (a,b)],expanded=any(
                 isinstance(t["result"],dict) and "추가조회" in t["result"] for t in b["turns"])))
    return dict(results=totals,pairs=pairs,protocol=digest(LOCK),trials=digest(LOG),responses=digest(RESPONSES))


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    mode,=sys.argv[1:]
    if mode=="--freeze":
        assert not BASE.exists()
        assert all(not (ROOT/f"tests/{k}_reach.py").exists() for k in ("projects","requests"))
        cfg=protocol()
        BASE.mkdir(parents=True)
        seal(LOCK,cfg)
        print(digest(LOCK))
    elif mode=="--screen":
        audit=inspect()[3]
        seal(OUT/"overlap.json",audit)
        print(audit)
    elif mode in ("--live","--replay"):
        play(mode=="--live")
    elif mode=="--record":
        seal(OUT/"control.json",control())
        seal(OUT/"accounting.json",report())
        print(report()["results"]["open"])
    else:
        raise ValueError(mode)
