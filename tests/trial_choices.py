"""Freeze code, then vocabulary, then requests. Reuse the recorded trial harness."""
from choices_lab import *
from check_choices import DEV
PLAN=ROOT/"docs/implementation/CHOICES-PLAN.md"

def protocol():
    previous_run=read(earlier.LOCK)
    assert previous_run["options"]=={**driver.model_trials.OPTIONS,"seed":lab.SEED}
    src=[PREVIOUS,PLAN,ROOT/"build-choices.ps1",EXE,IMAGE,ARBITER,OUT/"checks.json",OUT/"compatibility.json",
         *(TOOLS/x for x in ("후보판정.omni","수량근거.omni","omnis_choices.py","omnis_quantities.py","omnis_checked_alternatives.py",
            "omnis_intent.py","omnis_review_intent.py","omnis_alternatives.py")),
         *(ROOT/"src/bootstrap/portable"/x for x in ("choices.c","project_units.inc","quantities.inc","quantity_data.c","units.inc")),
         *(ROOT/"tests"/(x+".py")for x in ("regress_choices","check_choices","choices_lab","trial_choices","quantities_lab",
             "equivalence_lab","intent_lab","goals_lab","trial_probes","trial_segments"))]
    return dict(models=previous_run["models"],options=previous_run["options"],arms=list(ARMS),groups=GROUPS,
        orderSeed=203103,selection=adapter.PROMPT,prompt=adapter.core.PROMPT,schema=adapter.core.SCHEMA,turns=1,edits=1,
        files={p.relative_to(ROOT).as_posix():digest(p) for p in src})
def projects():
    cfg=read(LOCK);assert cfg==protocol()
    ps=read(PROJECTS)
    assert ps["protocol"]==digest(LOCK)and ps["builder"]==digest(ROOT/"tests/projects_choices.py")
    assert len(ps["projects"])==sum(GROUPS.values())
    for i,c in enumerate(ps["projects"]):
        p=BASE/str(i)
        assert set(c)==set(example())|{"files","setup"}
        assert signature(p)==c["files"] and app(c)==(p/"program.omni").read_bytes()
        assert wire(lab.book(c))==(p/"goals.json").read_text("utf8")
        assert c["setup"]["ms"]>0 and c["setup"]["words"]==sum(map(len,c["labels"]))
        for j in range(2):
            assert lib(c,j,prev.values(c))==(p/f"unit{j}.omni").read_bytes()
            assert [s.split()[1:]for s in (p/f"unit{j}.words").read_text("utf8").splitlines()[1:]]==c["labels"]
    return cfg,ps["projects"]
def inspect_suite():
    cfg,ps=projects();d=read(SUITE)
    assert d["projects"]==digest(PROJECTS)and d["builder"]==digest(ROOT/"tests/requests_choices.py")
    assert all(set(r)=={"request","side","index","new","question","group"} for r in d["requests"])
    cs=[dict(c,**s)for c,s in zip(ps,d["requests"],strict=True)]
    assert Counter(c["group"]for c in cs)==GROUPS
    history=set(read(OUT/"checks.json")["controls"]["files"].values())
    excluded={*DEV,last.DEVQ,last.MULTI,last.PHRASE}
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
        assert not re.search(r"@id|[0-9a-f]{8}-|[0-9]-[0-9]",q)
        if c["group"]=="located":assert c["names"][c["side"]]+"::"+c["func"]in q
        else:assert not any(k in q for k in (*c["names"],c["func"]))
        if c["group"]=="ask":assert c["question"]in lab.QUESTIONS and c["side"]is c["new"]is c["index"]is None
        else:
            assert c["side"]in (0,1)and c["index"]in range(4)and c["new"]!=c["amount"]
            assert list(map(int,re.findall("[0-9]+",q)))==[c["amount"],c["new"]]
    primary=[c for c in cs if c["group"]=="open"]
    assert any(c["shared"]for c in primary)and set(c["index"]for c in primary)==set(range(4))
    assert set(c["shape"]for c in primary)=={"mirror","factor","tier"}
    return cfg,cs

def schedule(cfg,cs):
    rng=random.Random(cfg["orderSeed"])
    order=rng.sample(list(range(len(cs))),len(cs))
    for j,m in enumerate(MODELS):
        for k,i in enumerate(order if not j else order[::-1]):
            arms=list(ARMS[2:])+(list(ARMS[:2])if order.index(i)%2==j else [])
            rng.shuffle(arms)
            for mode in arms:yield m,i,mode

def key(r):return r["model"]+"/"+r["arm"]if r["arm"]in ARMS[2:]else r["arm"]
def score(rows,cs):
    stats=summary(rows)
    active=True
    prep=[cs[r["index"]]["setup"]for r in rows] if active else []
    cost={k:round(sum(s[k]for s in prep),3)for k in ("ms","words","authoredBytes","addedBytes","nativeCalls")}
    stats["setup"]=cost
    n=stats["success"]
    stats["perNewProjectSuccess"]={k:round((stats["totals"][k]+cost[k])/n,3)if n else None for k in ("ms","nativeCalls")}
    stats["completed"]=[r["index"]for r in rows if r["status"]=="ask" and r["group"]=="ask" or r["check"]["complete"]]
    assert n==len(stats["completed"])
    return stats
def report(rows,cfg,cs):
    assert [(r["model"],r["index"],r["arm"])for r in rows]==list(schedule(cfg,cs))
    routes=list(ARMS[:2])+[m+"/"+a for m in MODELS for a in ARMS[2:]]
    assert len(set((key(r),r["index"])for r in rows))==len(rows)==len(cs)*len(routes)
    for r in rows:
        assert r["seal"]==digest(SUITE)and r["group"]==cs[r["index"]]["group"]
        assert len(r["turns"])==r["actions"].count("extract")+r["actions"].count("select")<=int(r["arm"]in ARMS[2:])
        if r["arm"]=="quote-units":assert len(r["turns"])==1
        assert r["commands"][0]["command"]=="project-units"
        if r["arm"]=="select"and not r["turns"]:
            peer,=[z for z in rows if z["index"]==r["index"]and z["arm"]=="search"]
            assert (peer["check"],peer["result"])==(r["check"],r["result"])
        assert r["edits"]<=1 and sum(c["command"]=="save-goals"for c in r["commands"])==int(r["check"]["saved"])
        if r["check"]["saved"]:
            i=r["index"];c=cs[i]
            k,j,n=r["check"]["diff"]
            positions=[x for x in c["order"]for _ in range(prev.terms(c)[x])]
            assert r["check"]["complete"]==(k==c["side"]and positions[j]==c["index"]and n==c["new"]and r["check"]["behaviorOK"])
        for t in r["turns"]:
            reply=t["reply"]
            assert 0<reply["input"]<cfg["options"]["num_ctx"]-cfg["options"]["num_predict"]
            assert 0<reply["output"]<=cfg["options"]["num_predict"] and reply["ms"]<=r["ms"]+.1
    stats={g:{a:score([r for r in rows if r["group"]==g and key(r)==a],cs)for a in routes}for g in GROUPS}
    pairs={}
    for a,b in zip(routes[::2],routes[1::2]):
        x,y=[set(stats["open"][k]["completed"])for k in (a,b)]
        pairs[b]=dict(reference=a,gained=sorted(y-x),lost=sorted(x-y))
        if "/"in b:
            group=[r for r in rows if key(r)==b and r["group"]=="open"]
            pairs[b]["modelCalled"]=sorted(r["index"]for r in group if r["turns"])
            pairs[b]["modelAssistedHits"]=sorted(r["index"]for r in group if r["turns"] and r["check"]["complete"])
            pairs[b]["extraOverSearch"]=sorted(y-set(stats["open"]["search"]["completed"]))
    shapes={k:{a:score([r for r in rows if r["group"]=="open"and cs[r["index"]]["shape"]==k and key(r)==a],cs)
          for a in routes}for k in ("tier","mirror","factor")}
    return dict(shapes=shapes,summary=stats,paired=pairs,episodes=len(rows),calls=sum(len(r["turns"])for r in rows),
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
        if "--record"in sys.argv:driver.sealed(OUT/"trial.json",result)
        assert result==read(OUT/"trial.json")
        print("PASS",result["episodes"],result["calls"],result["paired"])
