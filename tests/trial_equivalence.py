"""Precommitted task set and one-response, paired fallback experiment."""
from equivalence_lab import *
PLAN=ROOT/"docs/implementation/EQUIVALENCE-PLAN.md"
ROUTES=(*MODES[:-1],*MODELS)
def protocol():
    old=read(prev.LOCK)
    assert {**driver.model_trials.OPTIONS,"seed":lab.SEED}==old["options"]
    src=[PREVIOUS,PLAN,ROOT/"build-equivalence.ps1",EXE,IMAGE,OUT/"근거확장.omni",OUT/"checks.json",
         *(TOOLS/x for x in ("대안선택.omni","요청근거.omni","omnis_intent.py","omnis_review_intent.py","omnis_alternatives.py")),
         *(ROOT/"src/bootstrap/portable"/x for x in ("equivalence.c","equivalence.inc")),
         *(ROOT/"tests"/(x+".py")for x in ("regress_equivalence","check_equivalence","equivalence_lab","trial_equivalence",
             "intent_lab","goals_lab","trial_probes","trial_segments"))]
    return dict(models=old["models"],options=old["options"],arms=list(MODES),groups=GROUPS,
        orderSeed=10607,prompt=policy.PROMPT,schema=policy.SCHEMA,turns=1,edits=1,
        files={p.relative_to(ROOT).as_posix():digest(p) for p in src})
def projects():
    cfg=read(LOCK);assert cfg==protocol()
    ps=read(PROJECTS)
    assert ps["protocol"]==digest(LOCK)and ps["builder"]==digest(ROOT/"tests/projects_equivalence.py")
    assert len(ps["projects"])==sum(GROUPS.values())
    for i,c in enumerate(ps["projects"]):
        p=BASE/str(i)
        assert set(c)==set(dev())|{"files"}
        assert sorted(c["order"])==[0,1,2,3] and c["equal"]in (None,0,1,2,3)
        assert signature(p)==c["files"]and prev.app(c)==(p/"program.omni").read_bytes()
        assert wire(lab.book(c))==(p/"goals.json").read_text("utf8")
        for j in range(2):assert prev.lib(c,j,prev.values(c))==(p/f"unit{j}.omni").read_bytes()
    return cfg,ps["projects"]
def inspect_suite():
    cfg,ps=projects();d=read(SUITE)
    assert d["projects"]==digest(PROJECTS)and d["builder"]==digest(ROOT/"tests/requests_equivalence.py")
    cs=[dict(c,**s)for c,s in zip(ps,d["requests"],strict=True)]
    assert Counter(c["group"]for c in cs)==GROUPS
    excluded={DEVQ,MULTI,PHRASE}
    history=set(read(OUT/"checks.json")["files"].values())
    for folder in (ROOT/"output").glob("*/trial"):
        if folder==BASE:continue
        for f in folder.glob("*/[up]*.omni"):history.add(digest(f))
        for name in ("cases.json","suite.json"):
            if not (folder/name).exists():continue
            data=read(folder/name)
            if type(data)==dict:
                excluded.update(x.get("request")for x in data.get("requests",data.get("cases",[]))if type(x)==dict)
    for c in cs:
        q=c["request"]
        assert q not in excluded
        excluded.add(q)
        for f,h in c["files"].items():
            if f.endswith(".omni"):
                assert h not in history
                history.add(h)
        assert not any(k in q for k in [*c["roles"],*c["files"],c["uid"]])
        if c["group"]=="located":assert c["names"][c["side"]]+"::"+c["func"]in q
        else:assert not any(k in q for k in (*c["names"],c["func"]))
        if c["group"]=="ask":assert c["question"]in lab.QUESTIONS and c["side"]is c["new"]is c["index"]is None
        else:
            assert c["side"]in (0,1)and c["index"]in range(4)and c["new"]!=c["amount"]
            assert list(map(int,re.findall("[0-9]+",q)))==[c["amount"],c["new"]]
    primary=[c for c in cs if c["group"]=="open"]
    assert any(c["shared"]for c in primary)and all(any(c["index"]==c["equal"]and c["allow"]==b for c in primary)for b in (False,True))
    assert set(c["index"]for c in primary)==set(range(4))
    return cfg,cs

def schedule(cfg,cs):
    rng=random.Random(cfg["orderSeed"])
    order=rng.sample(list(range(len(cs))),len(cs))
    # Warm each model once. Interleave the model-free controls and rotate
    # their order across requests. Each control runs once per request.
    for j,m in enumerate(MODELS):
        for k,i in enumerate(order if not j else order[::-1]):
            arms=["model"]+(list(MODES[:-1])if order.index(i)%2==j else [])
            rng.shuffle(arms)
            for mode in arms:yield m,i,mode

def key(r):return r["arm"]if r["arm"]!="model"else r["model"]
def report(rows,cfg,cs):
    assert [(r["model"],r["index"],r["arm"])for r in rows]==list(schedule(cfg,cs))
    assert len(set((key(r),r["index"])for r in rows))==len(rows)==len(cs)*len(ROUTES)
    for r in rows:
        assert r["seal"]==digest(SUITE)and r["group"]==cs[r["index"]]["group"]
        assert len(r["turns"])==r["actions"].count("extract")<=int(r["arm"]=="model")
        assert r["edits"]<=1 and sum(c["command"]=="save-goals"for c in r["commands"])==int(r["check"]["saved"])
        for t in r["turns"]:
            reply=t["reply"]
            assert 0<reply["input"]<cfg["options"]["num_ctx"]-cfg["options"]["num_predict"]
            assert 0<reply["output"]<=cfg["options"]["num_predict"] and reply["ms"]<=r["ms"]+.1
    stats={g:{a:summary([r for r in rows if r["group"]==g and key(r)==a])for a in ROUTES}for g in GROUPS}
    primary={a:{r["index"]:r for r in rows if r["group"]=="open"and key(r)==a} for a in ROUTES}
    correct={a:{i for i,r in group.items()if r["check"]["complete"]}for a,group in primary.items()}
    pairs={}
    for a in ROUTES[1:]:
        base="baseline"if a=="proof"else "proof"
        pairs[a]=dict(reference=base,gained=sorted(correct[a]-correct[base]),lost=sorted(correct[base]-correct[a]),
            onlyBeyondBoth=sorted(correct[a]-correct["clauses"]-correct["proof"])if a in MODELS else [])
    for m in MODELS:
        for i,r in primary[m].items():
            if r["turns"]:assert not primary["proof"][i]["check"]["saved"]
            if primary["proof"][i]["check"]["saved"]:assert r["check"]==primary["proof"][i]["check"]
    return dict(summary=stats,paired=pairs,episodes=len(rows),calls=sum(len(r["turns"])for r in rows),
        binary=digest(EXE),suite=digest(SUITE),projects=digest(PROJECTS),config=digest(LOCK),raw=digest(LOG),stages=digest(STAGES))
def run(live=False):
    cfg,cs=inspect_suite()
    if live:assert not LOG.exists() and not STAGES.exists()
    with patch.multiple(lab,LOGGING=live,STAGES=STAGES),patch.multiple(driver,BASE=BASE,SUITE=SUITE,
            LOG=LOG,inspect_suite=lambda:(cfg,cs),schedule=schedule,episode=episode,report=lambda rows:rows):
        rows=driver.play(live)
    assert (cfg,cs)==inspect_suite()
    return report(rows,cfg,cs)
if __name__=="__main__":
    assert __debug__
    if "--freeze"in sys.argv:
        previous();BASE.mkdir(exist_ok=True)
        assert not PROJECTS.exists()
        driver.sealed(LOCK,protocol());print(digest(LOCK))
    else:
        result=run("--live"in sys.argv)
        if "--record"in sys.argv:save("trial",result)
        assert result==read(OUT/"trial.json")
        print("PASS",result["episodes"],result["calls"],result["paired"])
