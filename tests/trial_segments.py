"""A paired first-use trial with a separate deterministic diagnostic."""
from trial_behavior import (ROOT,prev,last,old,MODELS,wire,key,read,digest,Path,patch,driver,files,
    Counter,sys,tempfile,json,sealed,deepcopy,sha256,perf_counter,paths,program)
import trial_behavior as prior
from segment_fixture import layout,materialize,expected,allowed,points,grade
from decimal import Decimal
import random

OUT=ROOT/"output/segments-0.23"
EXE=OUT/"omnis.exe"
BASE=OUT/"trial"
LOCK=BASE/"protocol.json"
SUITE=BASE/"cases.json"
LOG=BASE/"trials.jsonl"
ARMS=("current","hybrid")
OLD=prev.SUITE
with patch.object(sys,"dont_write_bytecode",True),patch.object(sys,"path",[str(OUT),*sys.path]):
    import omnis_segments as app
assert app.HERE==app.beh.ui.HERE==OUT
def save(name,value):
    with patch.object(driver,"OUT",OUT):driver.save(name,value)
def get(name):return read(OUT/(name+".json"))

def protocol():
    cfg=read(prior.LOCK)
    assert prior.protocol()==cfg
    assert digest(prior.OUT/"verification.json")=="cbc4c9d1fa681704d6b688f3bb8d7d2f0163d5070925e76f61af05689bdecb0f"
    assert digest(EXE)==digest(prior.EXE)
    extra=[Path(__file__),EXE,OUT/"segments.obc",ROOT/"docs/implementation/SEGMENTS-PLAN.md",
           ROOT/"tests/check_segments.py",ROOT/"tests/segment_fixture.py",prior.LOCK,prior.SUITE,prior.LOG]
    for name in ("omnis_review.py","omnis_literals.py","omnis_behavior.py","omnis_segments.py","구간대조.omni"):
        assert digest(OUT/name)==digest(ROOT/"src/tools"/name)
        extra.extend((OUT/name,ROOT/"src/tools"/name))
    hashes=dict(cfg["inputs"])
    hashes.update({p.relative_to(ROOT).as_posix():digest(p)for p in extra})
    return dict(cfg,inputs=hashes,rules=dict(current=last.RULE,hybrid=app.RULE),
                groups=dict(open=10,located=2,ask=3),arms=list(ARMS),orderSeed=9531)

def inspect_suite():
    cfg=read(LOCK);assert cfg==protocol()
    d=read(SUITE);cases=d["cases"]
    assert d["builder"]==digest(ROOT/"tests/holdout_segments.py")and d["protocol"]==digest(LOCK)
    assert Counter(c["group"]for c in cases)==cfg["groups"]
    older=[r for f in (*last.prev.PREVIOUS_SUITES,last.prev.SUITE,last.earlier.prior.SUITE,last.earlier.SUITE,
                       last.SUITE,OLD,prior.SUITE)for r in read(f)["cases"]]
    assert len(set(c["request"]for c in cases))==len(set(c["files"]["program.omni"]for c in cases))==len(cases)
    from check_segments import DEMO
    for i,c in enumerate(cases):
        p=BASE/str(i)
        assert files(p)==c["files"] and program(c)==paths(p)[0].read_bytes()!=program(DEMO)
        assert c["request"]!=DEMO["request"]and all(
            a["request"]!=c["request"]and a["files"]["program.omni"]!=c["files"]["program.omni"]for a in older)
        assert all(x not in c["request"]for x in (*c["roles"],*c["files"]))
        if c["group"]!="located":assert all(x not in c["request"]for x in (*c["names"],c["func"]))
        else:assert c["names"][c["side"]]+"::"+c["func"]in c["request"]
        assert len(c["values"])==2 and c["values"][0]==c["values"][1]and len(c["values"][0])==8
        if c["group"]=="ask":
            assert c["side"]is None and not c["allow"] and c["new"]is None
        else:
            assert c["side"]in (0,1) and type(c["new"])is int and c["allow"]
            def observe(v):return [expected(c,v,n)for n in points(c)]
            candidates=[observe(allowed(c,k))for k in c["allow"]]
            assert all(a==candidates[0]!=observe(c["values"])for a in candidates)
    return cfg,cases

class Trial(app.Review):
    execute=last.Trial.execute
    accept_plan=last.Trial.finish

def episode(p,w,c,arm,model,respond):
    started=perf_counter()
    src,lock,*libs=paths(p)
    actor=(last.Trial if arm=="current"else Trial)(src,lock,libs)
    actor.p=p;actor.snapshot=files(p);actor.w=w
    with patch.object(last.ui,"HERE",OUT):
        if arm=="current":
            def invoke(messages,schema,i):
                assert schema==old.SCHEMA
                return respond(messages,schema,i)
            run=actor.run(c["request"],invoke,last.RULE)
            run["actions"]=[t["action"]["tool"]for t in run["turns"]if t["action"]and t["action"]["tool"]!="ask"]
            run["route"]="current"
        else:
            run=actor.run(c["request"],None if arm=="rules"else respond)
            run["probes"]=actor.proof
    receipt=command=None
    if run["status"]=="saved":
        if arm=="current":
            command=run["turns"][-1]["action"]
            receipt=run["turns"][-1]["result"]
        else:
            command=actor.committed
            receipt=run["result"]
        run["resolved"]=command
    verdict=grade(actor,c,command,receipt,EXE)
    assert verdict["saved"]==(run["status"]=="saved")
    return dict(model=model,arm=arm,group=c["group"],check=verdict,ms=round((perf_counter()-started)*1000,3),**run)

def schedule(cfg,cases):
    order=list(range(len(cases)))
    random.Random(cfg["orderSeed"]).shuffle(order)
    for j,m in enumerate(MODELS):
        for n,i in enumerate(order):
            for arm in (ARMS if (n+j)%2==0 else ARMS[::-1]):yield m,i,arm

def success(r):return r["status"]=="ask"if r["group"]=="ask"else r["check"]["complete"]
def costs(rows):
    replies=[t["reply"]for r in rows for t in r["turns"]]
    totals={k:sum(t[k]for t in replies)for k in ("input","output","requestBytes")}
    totals.update(tokens=totals["input"]+totals["output"],modelCalls=len(replies),
        toolCalls=sum(len(r["actions"])for r in rows),nativeCalls=sum(len(r["commands"])for r in rows),
        ms=float(sum(Decimal(str(r["ms"]))for r in rows)))
    return totals

def summary(rows):
    n=len(rows);hits=sum(map(success,rows));total=costs(rows)
    return dict(tasks=n,success=hits,rate=round(hits/n,5)if n else None,totals=total,
        perSuccess={k:round(v/hits,3)if hits else None for k,v in total.items()},
        successCost=costs([r for r in rows if success(r)]),failureCost=costs([r for r in rows if not success(r)]),
        retries=sum(max(0,r["edits"]-1)for r in rows),statuses=dict(Counter(r["status"]for r in rows)),
        wrongSaved=sum(r["check"]["saved"]and not r["check"]["complete"]for r in rows),
        sameTotalWrongScope=sum(x.get("totalOK",False)and not x["scopeOK"]for x in [r["check"]for r in rows]))

def report(rows):
    cfg,cs=inspect_suite()
    assert [(r["model"],r["index"],r["arm"])for r in rows]==list(schedule(cfg,cs))
    for r in rows:
        assert r["seal"]==digest(SUITE)and r["group"]==cs[r["index"]]["group"]
        assert r["actions"].count("edit")==r["edits"]<=cfg["attempts"]
        assert len(r["turns"])<=cfg["turns"]and bool(r["turns"])==(r["route"]!="rules")
        assert sum(c["command"]=="save-literals"for c in r["commands"])==int(r["check"]["saved"])
        assert r["ms"]>=sum(t["reply"]["ms"]for t in r["turns"])-.1
        for t in r["turns"]:
            q=t["reply"]
            assert 0<q["input"]<cfg["options"]["num_ctx"]-cfg["options"]["num_predict"]
            assert 0<q["output"]<=cfg["options"]["num_predict"]
    result={};routes={}
    for g in cfg["groups"]:
        result[g]={};routes[g]={}
        for model in (*MODELS,"pool"):
            by_arm={a:[r for r in rows if r["arm"]==a and r["group"]==g and model in ("pool",r["model"])]for a in ARMS}
            result[g][model]={a:summary(v)for a,v in by_arm.items()}
            routes[g][model]={name:summary([r for r in by_arm["hybrid"]if r["route"]==name])for name in ("rules","model")}
    return dict(summary=result,routes=routes,binary=digest(EXE),episodes=len(rows),
                calls=sum(len(r["turns"])for r in rows),protocol=digest(LOCK),suite=digest(SUITE),raw=digest(LOG))

def play(live=False):
    with patch.multiple(prev,BASE=BASE,SUITE=SUITE,LOG=LOG,inspect_suite=inspect_suite,
                        schedule=schedule,episode=episode,report=report):
        return prev.play(live)

def diagnostic():
    cfg,cs=inspect_suite()
    rows=[]
    for i,c in enumerate(cs):
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
            r=episode(BASE/str(i),Path(d),c,"rules","none",None)
        if (OUT/"rules.json").exists():
            prior=get("rules")["rows"][i];r["ms"]=prior["ms"]
            for a,b in zip(r["commands"],prior["commands"],strict=True):a["ms"]=b["ms"]
        rows.append(dict(r,index=i))
    return dict(rows=rows,summary={g:summary([r for r in rows if r["group"]==g])for g in cfg["groups"]},suite=digest(SUITE))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--freeze"in sys.argv:
        from check_segments import controls
        controls()
        BASE.mkdir(exist_ok=True);assert not LOG.exists()
        sealed(LOCK,protocol());print("sealed",digest(LOCK))
    else:
        name="rules"if "--rules"in sys.argv else "trial"
        data=diagnostic()if name=="rules"else play("--live"in sys.argv)
        if "--record"in sys.argv:save(name,data)
        assert data==get(name)
        print("PASS",name,data.get("episodes",len(data.get("rows",[]))),data.get("calls"))
