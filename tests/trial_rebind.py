"""Paired first-use trial. Only --live can start the loopback-only models."""
from rebind_fixture import *
from trial_segments import patch,MODELS,Counter,sys,sealed,summary,success,driver
from check_units import OUT as PREVIOUS
import trial_segments as prior
import random

BASE=OUT/"trial"
LOCK=BASE/"protocol.json"
PROJECTS=BASE/"projects.json"
SUITE=BASE/"cases.json"
LOG=BASE/"trials.jsonl"
ARMS=("late","early")
SOURCE=ROOT/"src/tools/omnis_rebind.py"
with patch.object(sys,"dont_write_bytecode",True),patch.object(sys,"path",[str(OUT),*sys.path]):
    import omnis_rebind as ui
assert ui.HERE==ui.editor.HERE==ui.editor.beh.ui.HERE==OUT
def save(name,value):
    with patch.object(driver,"OUT",OUT):driver.save(name,value)
def get(name):return read(OUT/(name+".json"))
def protocol():
    assert digest(PREVIOUS/"verification.json")=="34a8a14b80b09dbef0e6949d3f22e2f5af004d12207cc56962a125f5079b6599"
    previous=read(PREVIOUS/"verification.json")
    inherited=read(prior.LOCK)
    inputs=dict(inherited["inputs"])
    for name,sha in inputs.items():assert digest(ROOT/name)==sha,name
    scripts=[Path(__file__),SOURCE,OUT/SOURCE.name,ROOT/"tests/rebind_fixture.py",ROOT/"tests/check_rebind.py",
             ROOT/"docs/implementation/REBIND-PLAN.md",ROOT/"docs/implementation/UNITS-PLAN.md",
             PREVIOUS/"verification.json",prior.SUITE,prior.LOG,prior.LOCK]
    assert digest(SOURCE)==digest(OUT/SOURCE.name)
    for n in ("omnis.exe","segments.obc","omnis_measured.py","omnis_behavior.py","omnis_intervals.py","omnis_segments.py",
              "omnis_literals.py","omnis_review.py"):
        assert digest(OUT/n)==previous["outputSha256"][n]
        scripts.append(OUT/n)
    for n in ("trial_segments.py","check_units.py","check_measured.py","segment_fixture.py"):
        path=ROOT/"tests"/n
        assert digest(path)==previous["sourceSha256"]["tests/"+n]
        scripts.append(path)
    inputs.update({p.relative_to(ROOT).as_posix():digest(p)for p in scripts})
    assert inherited["turns"]==ui.base.TURNS and inherited["attempts"]==ui.base.ATTEMPTS
    assert inherited["options"]=={**prev.model_trials.OPTIONS,"seed":prev.SEED}
    return dict(inputs=inputs,models=inherited["models"],options=inherited["options"],turns=ui.base.TURNS,
                attempts=ui.base.ATTEMPTS,rule=ui.editor.RULE,groups=dict(open=12,located=2,ask=3),arms=list(ARMS),orderSeed=9722)
def inspect_projects():
    cfg=read(LOCK);assert protocol()==cfg
    data=read(PROJECTS)
    assert data["builder"]==digest(ROOT/"tests/projects_rebind.py") and data["protocol"]==digest(LOCK)
    ps=data["projects"]
    assert len(ps)==sum(cfg["groups"].values())==len({p["files"]["program.omni"]for p in ps})
    assert {"plain","stale","bound","missing"}=={p["state"]for p in ps}
    for i,p in enumerate(ps):
        assert files(BASE/str(i))==p["files"]
        assert not {"request","allow","side","new","group"}&p.keys()
        assert p["values"][0]==p["values"][1]
        if p["state"]!="plain":
            assert read(BASE/str(i)/"terms.json")["terms"]==p["terms"]
            assert all(set(t)=={"kind","unit"}for t in p["terms"].values())
    return cfg,ps
def inspect_suite():
    cfg,projects=inspect_projects()
    d=read(SUITE);specs=d["requests"]
    assert d["projects"]==digest(PROJECTS)and d["builder"]==digest(ROOT/"tests/requests_rebind.py")
    assert Counter(x["group"]for x in specs)==cfg["groups"]
    cases=[dict(p,**s)for p,s in zip(projects,specs,strict=True)]
    allsets=(*last.prev.PREVIOUS_SUITES,last.prev.SUITE,last.earlier.prior.SUITE,last.earlier.SUITE,
             last.SUITE,prior.OLD,prior.prior.SUITE,prior.SUITE)
    oldcases=[a for f in allsets for a in read(f)["cases"]]
    assert len({c["request"]for c in cases})==len(cases)
    for i,c in enumerate(cases):
        assert all(a["request"]!=c["request"]and a["files"]["program.omni"]!=c["files"]["program.omni"]for a in oldcases)
        assert all(x not in c["request"]for x in (*c["roles"],*c["files"]))
        if c["group"]!="located":assert all(x not in c["request"]for x in (*c["names"],c["func"]))
        else:assert c["names"][c["side"]]+"::"+c["func"]in c["request"]
        if c["group"]=="ask":
            assert not c["allow"]and c["side"]is None and c["new"]is None
        else:
            assert c["allow"]and c["side"]in (0,1) and type(c["new"])is int
            def obs(values):return [expected(c,values,x) for x in points(c)]
            goals=[obs(old.allowed(c,k))for k in c["allow"]]
            assert all(a==goals[0]!=obs(c["values"])for a in goals)
    return cfg,cases
def episode(p,w,c,arm,model,respond):
    start=perf_counter()
    original=files(p)
    request=c["request"]
    # No answer locations passed to either actor. Discover metadata from the project.
    source,lock,libs,policy=ui.project(p)
    has_contract=policy.exists()or any(p.glob("*.units"))
    actor=None
    try:
        actor=ui.Project(source,lock,libs,policy)if has_contract else ui.Plain(source,lock,libs)
        actor.late=arm=="late"
        run=ui.review(actor,request,respond)
    except ui.editor.Unsupported as error:
        assert actor is None and str(error)=="E_UNIT_MISSING"
        run=dict(status="unsupported",result=dict(reason=str(error)),route="rules",actions=[],commands=[],turns=[],edits=0)
    receipt=None
    if run["status"]=="review":
        # An isolated draft, never an update to the user project. The reviewer
        # and publisher share the checked in-memory session within this episode.
        run["actions"].append("copy")
        receipt=ui.publish(actor,run["result"]["copyKey"],w/"result")
        run["status"]="saved"
    verdict=grade(actor,c,receipt,w,actor.execute if hasattr(actor,"execute")else
                  lambda exe,*args:native_check(actor,exe,*args))
    assert verdict["saved"]==(run["status"]=="saved")
    assert original==files(p)==c["files"]
    return dict(model=model,arm=arm,group=c["group"],check=verdict,shape=c["shape"],metadata=c["state"],
                ms=round((perf_counter()-start)*1000,3),**run)
def native_check(actor,exe,*args):
    return last.Trial.execute(actor,exe,*args)
def schedule(cfg,cases):
    with patch.object(prior,"ARMS",ARMS):yield from prior.schedule(cfg,cases)
def report(rows):
    cfg,cs=inspect_suite()
    assert [(r["model"],r["index"],r["arm"])for r in rows]==list(schedule(cfg,cs))
    for row in rows:
        assert row["seal"]==digest(SUITE)and row["group"]==cs[row["index"]]["group"]
        assert row["edits"]==row["actions"].count("edit")<=cfg["attempts"]
        assert len(row["turns"])<=cfg["turns"]and bool(row["turns"])==(row["route"]=="model")
        assert row["ms"]>=sum(t["reply"]["ms"]for t in row["turns"])-.1
        assert sum(x["command"]=="save-literals"for x in row["commands"])==int(row["check"]["saved"])
        assert all(t["reply"]["input"]>0 and t["reply"]["output"]>0 for t in row["turns"])
    out={}
    for g in cfg["groups"]:
        out[g]={}
        for m in (*MODELS,"pool"):
            out[g][m]={k:summary([r for r in rows if r["group"]==g and r["arm"]==k and m in ("pool",r["model"])])for k in ARMS}
    open_rows=[r for r in rows if r["group"]=="open"]
    by={}
    for field in ("route","metadata","shape"):
        by[field]={v:{a:summary([r for r in open_rows if r[field]==v and r["arm"]==a])for a in ARMS}
                   for v in sorted({r[field]for r in open_rows})}
    return dict(summary=out,split=by,binary=digest(EXE),episodes=len(rows),calls=sum(len(r["turns"])for r in rows),
                raw=digest(LOG),protocol=digest(LOCK),projects=digest(PROJECTS),suite=digest(SUITE))
def play(live=False):
    with patch.multiple(prev,BASE=BASE,SUITE=SUITE,LOG=LOG,inspect_suite=inspect_suite,
                        schedule=schedule,episode=episode,report=report):
        return prev.play(live)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    if "--freeze"in sys.argv:
        from check_rebind import controls
        save("controls",controls())
        BASE.mkdir(exist_ok=True);assert not LOG.exists()
        sealed(LOCK,protocol())
        print("PASS protocol",digest(LOCK))
    else:
        r=play("--live"in sys.argv)
        if "--record"in sys.argv:save("trial",r)
        assert r==get("trial")
        print("PASS",r["episodes"],r["calls"])
