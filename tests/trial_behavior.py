"""Run the unchanged paired evaluation with a request-constrained candidate."""
import trial_probes as prev
from trial_probes import (ROOT,last,old,MODELS,wire,key,read,digest,Path,patch,driver,files,Counter,sys,tempfile,
    json,sealed,deepcopy,sha256,perf_counter,DEMO,materialize,paths,probes,program,budget)
from contextlib import contextmanager

OLD_SUITE,OLD_LOG=prev.SUITE,prev.LOG
OUT=ROOT/"output/behavior-0.23"
EXE=OUT/"omnis.exe"
BASE=OUT/"trial"
LOCK=BASE/"protocol.json"
SUITE=BASE/"cases.json"
LOG=BASE/"trials.jsonl"
ARMS=("current","behavior")
with patch.object(sys,"dont_write_bytecode",True),patch.object(sys,"path",[str(OUT),*sys.path]):
    import omnis_behavior as app
assert app.ui.HERE==OUT
RULE=app.RULE.replace("최종 제안","저장 대상")

def save(name,data):
    with patch.object(driver,"OUT",OUT):driver.save(name,data)
def get(name):return read(OUT/(name+".json"))

def protocol():
    prior=read(prev.LOCK)
    assert prior==prev.protocol()
    assert digest(prev.OUT/"verification.json")=="8d27211297c118e7fa4dddfcc8e93301b9cb65813b13317875eec158a6e43fbe"
    assert digest(EXE)==digest(prev.EXE)
    more=[Path(__file__),EXE,OUT/"behavior.obc",ROOT/"docs/implementation/BEHAVIOR-PLAN.md",
          ROOT/"tests/check_behavior.py",prev.LOCK,OLD_SUITE,OLD_LOG]
    for name in ("omnis_review.py","omnis_literals.py","omnis_behavior.py","변화조건.omni"):
        assert digest(OUT/name)==digest(ROOT/"src/tools"/name)
        more.extend([OUT/name,ROOT/"src/tools"/name])
    inputs=dict(prior["inputs"])
    inputs.update({p.relative_to(ROOT).as_posix():digest(p)for p in more})
    return dict(prior,inputs=inputs,rules=dict(current=last.RULE,behavior=RULE),
                groups=dict(open=8,located=2,ask=3),arms=list(ARMS),orderSeed=9411)

def inspect_suite():
    cfg=read(LOCK);assert cfg==protocol()
    d=read(SUITE);cases=d["cases"]
    assert d["builder"]==digest(ROOT/"tests/holdout_behavior.py") and d["protocol"]==digest(LOCK)
    assert Counter(c["group"]for c in cases)==cfg["groups"]
    older=[r for f in (*last.prev.PREVIOUS_SUITES,last.prev.SUITE,last.earlier.prior.SUITE,last.earlier.SUITE,
                       last.SUITE,OLD_SUITE)for r in read(f)["cases"]]
    assert len(set(c["request"]for c in cases))==len(set(c["files"]["program.omni"]for c in cases))==len(cases)
    for i,c in enumerate(cases):
        p=BASE/str(i)
        assert files(p)==c["files"] and program(c)==paths(p)[0].read_bytes()!=program(DEMO)
        assert c["request"]!=DEMO["request"]and all(
            a["request"]!=c["request"]and a["files"]["program.omni"]!=c["files"]["program.omni"]for a in older)
        assert all(x not in c["request"]for x in (*c["roles"],*c["files"]))
        if c["group"]!="located":assert all(x not in c["request"]for x in (*c["names"],c["func"]))
        else:assert c["names"][c["side"]]+"::"+c["func"]in c["request"]
        assert len(c["values"])==2 and c["values"][0]==c["values"][1]and len(c["values"][0])==5
        if c["group"]=="ask":
            assert c["side"]is None and not c["allow"] and c["new"]is None
        else:
            assert c["side"]in (0,1) and type(c["new"])is int and c["allow"]
            def observe(v):return [last.observable(c,v,n)for n in probes(c)]
            candidates=[]
            for at in c["allow"]:
                values=deepcopy(c["values"]);assert at in range(5)
                values[c["side"]][at]=c["new"]
                candidates.append(observe(values))
            assert all(a==candidates[0]!=observe(c["values"])for a in candidates)
    return cfg,cases

class Trial(app.Review):
    execute=last.Trial.execute
    accept_plan=last.Trial.finish

def episode(p,w,c,arm,model,respond):
    with patch.multiple(last,EXE=EXE,BEFORE=prev.EXE),patch.object(last.ui,"HERE",OUT):
        if arm=="current":
            return last.episode(p,w,c,"lookup",model,lambda m,name,j:respond(m,old.SCHEMA,j))|dict(arm=arm)
        start=perf_counter()
        src,lock,*libs=paths(p)
        actor=Trial(src,lock,libs)
        actor.p=p;actor.snapshot=files(p);actor.w=w
        result=actor.run(c["request"],respond,RULE)
        event=result
        if result["status"]=="saved":
            result["resolved"]=actor.committed
            result["probes"]=actor.proof
            event=dict(result,turns=[dict(result["turns"][-1],action=actor.committed)])
        verdict=last.grade(actor,c,event)
        assert verdict["saved"]==(result["status"]=="saved")
        return dict(model=model,arm=arm,group=c["group"],check=verdict,ms=round((perf_counter()-start)*1000,3),**result)

def schedule(cfg,cases):
    order=list(range(len(cases)))
    prev.random.Random(cfg["orderSeed"]).shuffle(order)
    for j,m in enumerate(MODELS):
        for n,i in enumerate(order):
            for arm in (ARMS if (n+j)%2==0 else ARMS[::-1]):yield m,i,arm

@contextmanager
def evaluation():
    with patch.multiple(prev,BASE=BASE,SUITE=SUITE,LOG=LOG,ARMS=ARMS,
                        schedule=schedule,inspect_suite=inspect_suite,episode=episode):
        yield

def play(live=False):
    with evaluation():return dict(prev.play(live),protocol=digest(LOCK))

def report(rows):
    with evaluation():return dict(prev.report(rows),protocol=digest(LOCK))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--freeze"in sys.argv:
        from check_behavior import controls
        controls()
        BASE.mkdir(exist_ok=True)
        assert not LOG.exists()
        sealed(LOCK,protocol());print("sealed",digest(LOCK))
    else:
        result=play("--live"in sys.argv)
        if "--record"in sys.argv:save("trial",result)
        assert result==get("trial")
        print("PASS",result["episodes"],result["calls"])
