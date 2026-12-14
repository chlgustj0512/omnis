"""Precommitted paired, loopback-only model experiment with durable answers and deterministic replay."""
from phrases_lab import *
from contextlib import nullcontext

def protocol():
    prev_config=read(prev.LOCK)
    assert prev_config["options"]=={**driver.model_trials.OPTIONS,"seed":driver.SEED}
    files=[Path(__file__),ROOT/"tests/phrases_lab.py",ROOT/"tests/check_phrases.py",TOOLS/"구절검사.omni",
           READER,TOOLS/"omnis_phrases.py",PLAN,PREV,OUT/"checks.json",EXE,IMAGE,OUT/"후보판정.obc",
           Path(driver.model_trials.__file__),Path(driver.old.__file__),Path(driver.__file__)]
    return dict(models=prev_config["models"],options=prev_config["options"],routes=ROUTES,groups=GROUPS,
                orderSeed=10504,schema=ph.SCHEMA,prompt=ph.PROMPT,turns=1,retries=0,edits=1,
                files={f.relative_to(ROOT).as_posix():digest(f) for f in files})

def data():
    import projects_phrases as corpus
    import requests_phrases as prompts
    info=read(PROJECTS);cfg=read(LOCK);tasks=read(SUITE)
    assert cfg==protocol() and info["protocol"]==digest(LOCK) and tasks==prompts.make()
    assert info["builder"]==digest(Path(corpus.__file__)) and tasks["builder"]==digest(Path(prompts.__file__))
    history=set();texts=set()
    for folder in (ROOT/"output").glob("*/trial"):
        if folder==BASE:continue
        for f in folder.glob("*/[up]*.omni"):history.add(digest(f))
        for name in ("cases.json","suite.json"):
            f=folder/name
            if f.exists():
                d=read(f)
                if type(d)==dict:
                    for x in d.get("requests",d.get("cases",[])):
                        if type(x)==dict:
                            texts.update(job.get("request") for job in x.get("steps",[x]) if type(job)==dict)
    projects=info["projects"];cases=tasks["cases"]
    assert Counter(c["group"] for c in cases)=={k:v[0] for k,v in GROUPS.items()}
    for i,(config,c,case) in enumerate(zip(corpus.configs(),projects,cases,strict=True)):
        assert c==dict(config,files=signature(BASE/str(i)),setup=c["setup"])
        assert c["setup"]["calls"]==7 and c["setup"]["ms"]>0
        assert prev.app(c)==(BASE/str(i)/"program.omni").read_bytes()
        for j in range(2):
            assert corpus.lib(c,j,prev.prev.values(c))==(BASE/str(i)/f"unit{j}.omni").read_bytes()
        for name,h in c["files"].items():
            if name.endswith(".omni"):
                assert h not in history,(i,name)
                history.add(h)
        assert len(case["steps"])==GROUPS[case["group"]][1]
        amounts=[[c["amount"]]*4 for _ in range(2)]
        for task in case["steps"]:
            q=task["request"]
            assert q not in texts and not any(k in q for k in [*c["roles"],*c["files"],c["uid"]])
            texts.add(q)
            assert not re.search(r"@id|[0-9a-f]{8}-|[0-9]-[0-9]",q)
            if case["group"]!="located":
                assert not any(k in q for k in ("::",*c["names"],c["func"]))
            else:assert c["names"][task["side"]]+"::"+c["func"] in q
            if case["group"]=="ask":
                assert task["question"] in ph.core.QUESTIONS
            else:
                j,k=task["side"],task["index"]
                assert amounts[j][k]==task["old"]!=task["new"]
                for f in ("old","new"):assert str(task[f])+c["unit"] in q
                amounts[j][k]=task["new"]
    return cfg,projects,cases,corpus.lib

def schedule(cfg,cases):
    rng=random.Random(cfg["orderSeed"])
    order=rng.sample(range(len(cases)),len(cases))
    for j,name in enumerate(MODELS):
        for i in (order if not j else order[::-1]):
            modes=[name+"/always",name+"/fallback"]
            if order.index(i)%2==j:modes+=["original","local"]
            rng.shuffle(modes)
            for route in modes:yield i,route

def lines(path):
    return [json.loads(s) for s in path.read_bytes().splitlines()] if path.exists() else []
def append(path,item):
    with path.open("ab") as f:f.write(wire(item).encode()+b"\n")

def evaluate(i,route,c,case,w,lib,fetch):
    src=BASE/str(i);folder=src;receipts=[];blocked=False
    name,_,mode=route.rpartition("/")
    for step,task in enumerate(case["steps"],1):
        start=perf_counter();commands=[];phase="review"
        ident=f"{i}.{step}.{route}"
        row=dict(identity=ident,project=i,step=step,group=case["group"],route=route,calls=commands,
                 modelCalls=0,inputTokens=0,outputTokens=0,retries=0,status="blocked",complete=False,saved=False)
        def execute(*args):
            commands.append([phase,args[0]])
            return call(*map(str,args),exe=prev.EXE if phase=="grade" else EXE)
        def invoke(*args):return decode(execute(*args))
        def respond(msg,schema):
            assert name in MODELS and not row["modelCalls"] and phase=="review"
            assert msg==ph.messages(task["request"]) and schema==ph.SCHEMA
            reply=fetch(ident,name,msg,schema)
            row.update(modelCalls=1,inputTokens=reply["input"],outputTokens=reply["output"],
                       modelMs=reply["ms"],requestHash=reply["requestHash"])
            return reply["answer"]
        if not blocked:
            dest=w/str(step)
            before=signature(folder)
            args=[folder,task["request"],IMAGE,invoke,mode]
            result=ph.review(*args,respond=respond)
            row.update(status=result["status"],reason=result.get("reason"))
            if result["status"]=="review":
                phase="publish"
                saved=ph.review(*args,proof=result["proof"],out=dest)
                assert saved["status"]=="saved" and result["review"]==saved["review"]
                receipts.append(saved["review"])
                row.update(status="saved",saved=True,session=saved["session"],proof=saved["proof"],
                           review=saved["review"],basis=saved["phrase"],rule=saved["intent"]["rule"])
                if case["group"]!="ask":
                    phase="grade";stage=w/("grade"+str(step));stage.mkdir()
                    row.update(old.oracle(src,dest,c,stage,receipts,case["steps"][:step],lib,execute))
            else:
                assert not dest.exists()
                if case["group"]=="ask":
                    row["answered"]=result["status"]=="ask" and result["reason"]==task["question"]
            assert before==signature(folder) and signature(src)==c["files"]
            folder=dest
        blocked=not row["complete"]
        row["ms"]=round(1000*(perf_counter()-start),3)
        yield row

def stats(part,projects):
    setup=[projects[i]["setup"] for i in sorted({r["project"] for r in part})]
    success=[r for r in part if r["complete"]]
    n=len(success)
    totals={key:sum(r[key] for r in part) for key in ("inputTokens","outputTokens","modelCalls","retries")}
    totals.update(calls=sum(len(r["calls"])for r in part),ms=round(sum(r["ms"] for r in part),3),
                  setupMs=round(sum(s["ms"]for s in setup),3),setupCalls=sum(s["calls"]for s in setup),
                  failedMs=round(sum(r["ms"] for r in part if not r["complete"]),3))
    denom=dict(totals,includingSetupMs=totals["ms"]+totals["setupMs"],
               includingSetupCalls=totals["calls"]+totals["setupCalls"])
    return dict(tasks=len(part),success=n,first=sum(r["step"]==1 for r in success),both=sum(r["step"]==2 for r in success),
        wrong=sum(r["saved"] and not r["complete"] for r in part),asked=sum(r.get("answered",False) for r in part),
        blocked=sum(r["status"]=="blocked" for r in part),totals=totals,
        perSuccess={k:round(v/n,3) for k,v in denom.items()} if n else None)

def report():
    cfg,projects,cases,_=data()
    rows=lines(LOG);replies=lines(RESPONSES)
    assert [(r["project"],r["step"],r["route"])for r in rows]==[
        (i,k+1,route)for i,route in schedule(cfg,cases) for k in range(len(cases[i]["steps"]))]
    assert [r["identity"] for r in rows if r["modelCalls"]]==[t["identity"] for t in replies]
    turns={t["identity"]:t for t in replies}
    for j,r in enumerate(rows):
        i,k,a=r["project"],r["step"],r["route"]
        assert r["identity"]==f"{i}.{k}.{a}" and r["group"]==cases[i]["group"]
        assert r["retries"]==0 and r["modelCalls"]<=1
        assert sum(cmd=="save-linked" for phase,cmd in r["calls"])==int(r["saved"])
        if k==2:
            assert (r["status"]=="blocked")== (not rows[j-1]["complete"])
            if r["saved"]:assert r["review"]["plan"]["session"]==rows[j-1]["session"]
        if a.endswith("/always") and r["status"]!="blocked":assert r["modelCalls"]==1
        if r["modelCalls"]:
            t=turns[r["identity"]]
            name=a.split("/")[0]
            req=ph.messages(cases[i]["steps"][k-1]["request"])
            assert t["model"]==name and t["suite"]==digest(SUITE)
            assert r["requestHash"]==t["reply"]["requestHash"]==sha256(driver.payload(name,ph.SCHEMA,req)).hexdigest()
            assert r["ms"]+.1>=r["modelMs"]>0 and 0<r["outputTokens"]<=cfg["options"]["num_predict"]
            assert 0<r["inputTokens"]<cfg["options"]["num_ctx"]-cfg["options"]["num_predict"]
            assert [r["inputTokens"],r["outputTokens"]]==[t["reply"]["input"],t["reply"]["output"]]
        else:assert r["inputTokens"]==r["outputTokens"]==0
        if r["complete"]:
            assert r["saved"] and r["scope"] and r["observed"]==r["target"] and len(r["target"])==14
            assert r["review"]["checksPassed"] and r["review"]["behavior"]=="goals"
            assert r["calls"].count(["grade","run"])==14
    summary={g:{a:stats([r for r in rows if (r["group"],r["route"])==(g,a)],projects)for a in ROUTES}for g in GROUPS}
    pairs={}
    for g in ("single","chain"):
        pool=[r for r in rows if r["group"]==g]
        ids=lambda a,cond: {str(r["project"])+"."+str(r["step"]) for r in pool if r["route"]==a and cond(r)}
        done={a:ids(a,lambda r:r["complete"]) for a in ROUTES}
        pairs[g]={}
        for a in ROUTES:
            reference=done["original"]
            called=ids(a,lambda r:r["modelCalls"])
            pairs[g][a]=dict(done=sorted(done[a]),gain=sorted(done[a]-reference),loss=sorted(reference-done[a]),
                queried=sorted(called),afterQuery=sorted(done[a]&called),onlyWithModel=sorted((done[a]&called)-reference-done["local"]))
    return dict(episodes=len(rows),modelCalls=len(turns),summary=summary,pairs=pairs,
                raw=digest(LOG),answers=digest(RESPONSES),projects=digest(PROJECTS),suite=digest(SUITE),protocol=digest(LOCK))

def play(live):
    cfg,projects,cases,lib=data()
    records=lines(LOG)
    answers={t["identity"]:t for t in lines(RESPONSES)}
    def fetch(ident,name,msg,schema):
        if ident not in answers:
            assert live
            reply=driver.captured(msg,driver.SEED,name,schema)
            item=dict(identity=ident,suite=digest(SUITE),model=name,reply=reply)
            append(RESPONSES,item);answers[ident]=item
        entry=answers[ident]
        assert entry["model"]==name and entry["suite"]==digest(SUITE)
        assert entry["reply"]["requestHash"]==sha256(driver.payload(name,schema,msg)).hexdigest()
        return entry["reply"]
    offset=0;loaded=None
    with driver.old.server() if live else nullcontext() as tags:
        for i,a in schedule(cfg,cases):
            size=len(cases[i]["steps"])
            if live and offset+size<=len(records):
                assert all((r["project"],r["route"])==(i,a)for r in records[offset:offset+size])
                offset+=size;continue
            if live and "/" in a and loaded!=a.split("/")[0]:
                loaded=a.split("/")[0];assert tags[loaded]==cfg["models"][loaded]
                t=perf_counter()
                driver.model_trials.api("/api/generate",dict(model=loaded,prompt="",stream=False,keep_alive="5m",options=cfg["options"]))
                append(BASE/"loads.jsonl",dict(model=loaded,ms=round((perf_counter()-t)*1000,3)))
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
                for r in evaluate(i,a,projects[i],cases[i],Path(d),lib,fetch):
                    if offset<len(records):
                        old_row=records[offset]
                        assert dict(r,ms=old_row["ms"])==old_row,(r["identity"],old_row["identity"])
                    else:
                        assert live
                        append(LOG,r)
                    offset+=1
                    if offset%6==0:print(offset,r["identity"],r["status"],flush=True)
    assert offset==102
if __name__=="__main__":
    assert __debug__
    if "--freeze" in sys.argv:
        previous();build();BASE.mkdir(exist_ok=True)
        assert not PROJECTS.exists() and not SUITE.exists()
        driver.sealed(LOCK,protocol());print("FROZEN",digest(LOCK))
    else:
        if "--live" in sys.argv:play(True)
        if "--replay" in sys.argv:play(False)
        result=report()
        if "--live" in sys.argv:driver.sealed(OUT/"trial.json",result)
        assert result==read(OUT/"trial.json")
        print("PASS",result["episodes"],result["modelCalls"])
