"""Freeze protocol first, projects second, natural requests last."""
from callflow_fixture import *
from collections import Counter
from trial_rebind import MODELS,prev,sealed,read,files,summary
BASE=OUT/"trial"
LOCK=BASE/"protocol.json"
PROJECTS=BASE/"projects.json"
SUITE=BASE/"cases.json"
LOG=BASE/"trials.jsonl"
PLAN=ROOT/"docs/implementation/CALLFLOW-PLAN.md"
ARMS=("current","flow")
PRIOR=before.OUT/"verification.json"
def save(name,data):
    with patch.object(before.driver,"OUT",OUT):before.driver.save(name,data)
def get(name):return read(OUT/(name+".json"))
def protocol():
    assert digest(PRIOR)=="b08d349a9f7929ed20936f156b34c82e5096afce092a0d9316037f61a01797dd"
    receipts=read(PRIOR)
    for name in ("omnis.exe","segments.obc",*(q.name for q in before.OUT.glob("omnis*.py"))):
        assert digest(OUT/name)==receipts["outputSha256"][name]
    assert digest(OUT/"omnis_callflow.py")==digest(ROOT/"src/tools/omnis_callflow.py")
    old=before.protocol()
    assert client.editor.RULE==old["rule"]and client.ui.base.ATTEMPTS==old["attempts"]and client.ui.base.TURNS==old["turns"]
    assert client.app.original.__code__.co_code==before.ui.editor.read_request.__code__.co_code
    paths=[PRIOR,PLAN,SOURCE,IMAGE,EXE,OUT/"segments.obc",ROOT/"src/tools/omnis_callflow.py",*OUT.glob("omnis*.py"),
           Path(__file__),ROOT/"tests/callflow_fixture.py",ROOT/"tests/check_callflow.py",before.LOG,before.LOCK,before.PROJECTS,before.SUITE]
    return dict(old,inputs={**old["inputs"],**{p.relative_to(ROOT).as_posix():digest(p)for p in sorted(paths)}},
                arms=list(ARMS),orderSeed=9811,groups=dict(open=12,located=2,ask=3))

def inspect_projects():
    cfg=read(LOCK)
    assert cfg==protocol()
    data=read(PROJECTS)
    assert data["builder"]==digest(ROOT/"tests/projects_callflow.py")and data["protocol"]==digest(LOCK)
    ps=data["projects"]
    assert len(ps)==sum(cfg["groups"].values())==len({p["files"]["program.omni"]for p in ps})
    for i,p in enumerate(ps):
        assert files(BASE/str(i))==p["files"]and p["values"][0]==p["values"][1]
        assert not {"request","allow","side","new","group"}&p.keys()
        if p["state"]=="bound":
            assert read(BASE/str(i)/"terms.json")["terms"]==p["terms"]
            assert all(set(t)=={"kind","unit"}for t in p["terms"].values())
        else:assert p["state"]=="plain"and not (BASE/str(i)/"terms.json").exists()
    return cfg,ps

def inspect_suite():
    cfg,ps=inspect_projects()
    data=read(SUITE)
    assert data["projects"]==digest(PROJECTS)and data["builder"]==digest(ROOT/"tests/requests_callflow.py")
    cases=[dict(p,**r)for p,r in zip(ps,data["requests"],strict=True)]
    assert Counter(x["group"]for x in cases)==cfg["groups"]and len(set(c["request"]for c in cases))==len(cases)
    last=before.last
    older=(*last.prev.PREVIOUS_SUITES,last.prev.SUITE,last.earlier.prior.SUITE,last.earlier.SUITE,
           last.SUITE,before.prior.OLD,before.prior.prior.SUITE,before.prior.SUITE)
    seen=[a for f in older for a in read(f)["cases"]]+before.inspect_suite()[1]
    for c in cases:
        assert all(s["request"]!=c["request"]and s["files"]["program.omni"]!=c["files"]["program.omni"]for s in seen)
        assert not any(n in c["request"]for n in (*c["roles"],*c["files"]))
        if c["group"]!="located":assert not any(n in c["request"]for n in (*c["names"],c["func"]))
        else:assert c["names"][c["side"]]+"::"+c["func"]in c["request"]
        if c["group"]=="ask":assert c["side"]is c["new"]is None and not c["allow"]
        else:
            assert c["side"]in (0,1)and c["allow"]and type(c["new"])is int
            obs=lambda v:[expected(c,v,x)for x in fixture.points(c)]
            goals=[obs(fixture.old.allowed(c,k))for k in c["allow"]]
            assert all(g==goals[0]!=obs(c["values"])for g in goals)
    return cfg,cases

def schedule(cfg,cases):
    with patch.object(before.prior,"ARMS",ARMS):yield from before.prior.schedule(cfg,cases)
def report(rows):
    with patch.multiple(before,ARMS=ARMS,inspect_suite=inspect_suite,schedule=schedule,SUITE=SUITE,
                        EXE=EXE,LOG=LOG,LOCK=LOCK,PROJECTS=PROJECTS):
        result=before.report(rows)
    cfg,cases=inspect_suite()
    main=[r for r in rows if r["group"]=="open"]
    for row in rows:
        g=row["group"]
        assert g==cases[row["index"]]["group"]
        if g=="ask"and row["status"]=="ask":assert not row["check"]["saved"]and row["result"]["question"]
        if row["check"]["saved"]:
            side,k,_,n=row["check"]["diff"]
            c=cases[row["index"]]
            assert row["check"]["complete"]==(side==c["side"]and k in c["allow"]and n==c["new"])
        assert row["ms"]>=sum(x["ms"]for x in row["commands"])-.5
    index={(r["model"],r["index"],r["arm"]):r for r in main}
    pairs=[]
    for model,i,k in index:
        if k!=ARMS[0]:continue
        a,b=[index[model,i,arm]for arm in ARMS]
        pairs.append(dict(model=model,index=i,success=[x["check"]["complete"]for x in (a,b)],
                          tokens=[summary([x])["totals"]["tokens"]for x in (a,b)],ms=[a["ms"],b["ms"]]))
    assert len(pairs)==len(MODELS)*cfg["groups"]["open"]
    result.update(pairs=pairs,pairedCounts=dict(Counter(tuple(p["success"]).__str__()for p in pairs)))
    return result
def play(live=False):
    with patch.multiple(prev,BASE=BASE,SUITE=SUITE,LOG=LOG,inspect_suite=inspect_suite,
                        schedule=schedule,episode=episode,report=report):
        return prev.play(live)

if __name__=="__main__":
    assert __debug__
    if "--freeze"in sys.argv:
        from check_callflow import controls
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w:save("controls",controls(Path(w)))
        BASE.mkdir(exist_ok=True);assert not LOG.exists()
        sealed(LOCK,protocol())
        print("PASS protocol",digest(LOCK))
    else:
        r=play("--live"in sys.argv)
        if "--record"in sys.argv:save("trial",r)
        assert r==get("trial")
        print("PASS",r["episodes"],r["calls"],r["pairedCounts"])
