"""Pre-registered, single-response experiment. Replay never calls a model."""
from goals_lab import *
import goals_lab as lab
import trial_callflow as last
import trial_segments as standard
from hashlib import sha256

PRIOR_MANIFEST=ROOT/"output/callflow-0.23/verification.json"
PLAN=ROOT/"docs/implementation/GOALS-PLAN.md"
def protocol():
    assert digest(PRIOR_MANIFEST)=="fbaacbdb70b4ba692c558776952e55b9b9cd92c881848f783c612382ef8c6d0e"
    prev=read(last.LOCK)
    inputs=[Path(__file__),PLAN,EXE,ROOT/"build-goals.ps1",PRIOR_MANIFEST,last.SUITE,last.LOG,
            *(ROOT/"tests"/(v+".py")for v in ("regress_goals","goals_lab","check_goals","trial_probes","trial_segments")),
            *(ROOT/"src/bootstrap/portable"/("goals."+v)for v in ("c","inc")),
            *(TOOLS/(v+".omni")for v in ("보관기준","보관목표","연속목표")),OUT/"proof.json"]
    assert {**driver.model_trials.OPTIONS,"seed":SEED}==prev["options"]
    return dict(models=prev["models"],options=prev["options"],groups=dict(open=8,located=2,ask=2),arms=list(ARMS),
                prompts=PROMPTS,rule=RULE,orderSeed=9901,turns=1,edits=1,points=[list(v)for v in POINTS],
                files={p.relative_to(ROOT).as_posix():digest(p)for p in inputs})
def projects():
    cfg=read(PROTOCOL);assert cfg==protocol()
    data=read(PROJECTS)
    assert data["protocol"]==digest(PROTOCOL)and data["builder"]==digest(ROOT/"tests/projects_goals.py")
    ps=data["projects"];assert len(ps)==sum(cfg["groups"].values())
    for i,c in enumerate(ps):
        p=BASE/str(i)
        assert signature(p)==c["files"]and source(c)==(p/"program.omni").read_bytes()
        assert wire(book(c))==(p/"goals.json").read_text("utf8")
        assert not {"request","new","index","side","group","question"}&c.keys()
        assert sorted(c["order"])==list(range(4))and len(set(c["values"]))==1
        for j in range(2):assert (p/f"unit{j}.omni").read_bytes()==library(c,j,c["values"])
    return cfg,ps
def inspect_suite():
    cfg,ps=projects()
    d=read(SUITE);assert d["projects"]==digest(PROJECTS)and d["builder"]==digest(ROOT/"tests/requests_goals.py")
    cases=[dict(c,**s)for c,s in zip(ps,d["requests"],strict=True)]
    assert Counter(c["group"]for c in cases)==cfg["groups"]
    earlier=last.inspect_suite()[1]+last.before.inspect_suite()[1]
    prior=last.before
    history=(*driver.last.prev.PREVIOUS_SUITES,driver.last.prev.SUITE,driver.last.earlier.prior.SUITE,
             driver.last.earlier.SUITE,driver.last.SUITE,driver.SUITE,prior.prior.prior.SUITE,prior.prior.SUITE)
    earlier+=[x for s in history for x in read(s)["cases"]]
    assert len(set(c["request"]for c in cases))==len(set(c["files"]["program.omni"]for c in cases))==len(cases)
    for c in cases:
        q=c["request"]
        assert not any(s["request"]==q or s["files"]["program.omni"]==c["files"]["program.omni"]for s in earlier)
        assert not any(k in q for k in (*c["roles"],*c["files"]))
        if c["group"]=="located":assert c["names"][c["side"]]+"::"+c["func"]in q
        else:assert not any(k in q for k in (*c["names"],c["func"]))
        if c["group"]=="ask":assert c["question"]in QUESTIONS and c["side"]is c["new"]is c["index"]is None
        else:
            assert c["side"]in (0,1)and c["index"]in range(4)and c["new"]!=c["values"][0]
            assert list(map(int,re.findall("[0-9]+",q)))==[c["values"][0],c["new"]]
    return cfg,cases
def schedule(cfg,cases):
    with patch.object(standard,"ARMS",ARMS):yield from standard.schedule(cfg,cases)
def report(rows):
    cfg,cases=inspect_suite()
    assert [(r["model"],r["index"],r["arm"])for r in rows]==list(schedule(cfg,cases))
    for r in rows:
        assert r["seal"]==digest(SUITE)and len(r["turns"])==1 and r["edits"]<=1
        t=r["turns"][0]["reply"]
        assert t["input"]>0 and t["output"]>0 and r["ms"]+.1>=t["ms"]
        assert sum(v["command"].startswith("save-")for v in r["commands"])==int(r["check"]["saved"])
    stats={g:{m:{a:summary([r for r in rows if r["group"]==g and r["arm"]==a and m in ("pool",r["model"])])
                   for a in ARMS}for m in (*MODELS,"pool")}for g in cfg["groups"]}
    wins=Counter()
    for model in MODELS:
        for i,c in enumerate(cases):
            if c["group"]!="open":continue
            pairs={r["arm"]:r["check"]["complete"]for r in rows if (r["index"],r["model"])==(i,model)}
            wins["both"if all(pairs.values())else "slot"if pairs["slot"]else "goal"if pairs["goal"]else "neither"]+=1
    return dict(episodes=len(rows),summary=stats,pairs=dict(wins),binary=digest(EXE),raw=digest(LOG),
                protocol=digest(PROTOCOL),projects=digest(PROJECTS),suite=digest(SUITE))
def run(live=False):
    if live:assert not LOG.exists()and not STAGES.exists()
    with patch.multiple(driver,BASE=BASE,SUITE=SUITE,LOG=LOG,inspect_suite=inspect_suite,
                        schedule=schedule,episode=episode,report=report),patch.object(lab,"LOGGING",live):
        return driver.play(live)
if __name__=="__main__":
    assert __debug__
    if "--freeze"in sys.argv:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:assert controls(Path(d))
        BASE.mkdir(exist_ok=True);assert not LOG.exists()
        driver.sealed(PROTOCOL,protocol())
        print("PASS protocol",digest(PROTOCOL))
    else:
        r=run("--live"in sys.argv)
        if "--record"in sys.argv:save("trial",r)
        assert r==read(OUT/"trial.json")
        print("PASS",r["episodes"],r["pairs"])
