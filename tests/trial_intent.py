"""Locked protocol, cross-model pairing, and replay with the previous trial driver."""
from intent_lab import *
import order_intent as diagnostic

PLAN=ROOT/"docs/implementation/INTENT-PLAN.md"
def protocol():
    prior=read(old.PROTOCOL)
    assert {**driver.model_trials.OPTIONS,"seed":lab.SEED}==prior["options"]
    src=[PREVIOUS,PLAN,EXE,old.PROTOCOL,old.LOG,old.SUITE,IMAGE,OUT/"checks.json",OUT/"order.json",diagnostic.DIAG,
         *(TOOLS/s for s in ("요청근거.omni","omnis_intent.py")),
         *(ROOT/"tests"/(f+".py")for f in ("trial_intent","intent_lab","check_intent","order_intent",
             "goals_lab","trial_goals","trial_segments","trial_probes"))]
    return dict(models=prior["models"],options=prior["options"],arms=list(ARMS),reference="direct",
        groups=GROUPS,orderSeed=10107,turns=1,edits=1,points=[list(x)for x in ui.POINTS],
        grading=[list(x) for x in INPUTS],files={p.relative_to(ROOT).as_posix():digest(p) for p in src})

def projects():
    cfg=read(LOCK);assert cfg==protocol()
    ps=read(PROJECTS)
    assert ps["protocol"]==digest(LOCK) and ps["builder"]==digest(ROOT/"tests/projects_intent.py")
    assert len(ps["projects"])==sum(GROUPS.values())
    for i,c in enumerate(ps["projects"]):
        p=BASE/str(i)
        assert set(c)==set(development())|{"files"}
        assert sorted(c["order"])==[0,1,2,3]and c["equal"] in (None,0,1,2,3)
        assert signature(p)==c["files"]and app(c)==(p/"program.omni").read_bytes()
        assert wire(lab.book(c))==(p/"goals.json").read_text("utf8")
        for j in range(2):assert lib(c,j,values(c))==(p/f"unit{j}.omni").read_bytes()
    return cfg,ps["projects"]

def inspect_suite():
    cfg,ps=projects();d=read(SUITE)
    assert d["projects"]==digest(PROJECTS)and d["builder"]==digest(ROOT/"tests/requests_intent.py")
    cases=[dict(c,**s)for c,s in zip(ps,d["requests"],strict=True)]
    assert Counter(c["group"]for c in cases)==GROUPS
    past={*diagnostic.QUEST};hashes={read(OUT/"checks.json")["dev"]["program.omni"]}
    # No repeated request, unit source or program from preceding local task sets.
    for folder in (ROOT/"output").glob("*/trial"):
        if folder==BASE:continue
        for p in folder.glob("*/[pu]*.omni"):hashes.add(digest(p))
        for filename in ("suite.json","cases.json"):
            f=folder/filename
            if f.exists():
                data=read(f)
                if type(data)==dict:
                    past.update(c.get("request")for c in data.get("cases",data.get("requests",[]))if type(c)==dict)
    for c in cases:
        q=c["request"]
        assert q not in past
        past.add(q)
        for f,h in c["files"].items():
            if f.endswith(".omni"):
                assert h not in hashes
                hashes.add(h)
        assert not any(k in q for k in [*c["roles"],*c["files"],c["uid"]])
        if c["group"]=="located":assert c["names"][c["side"]]+"::"+c["func"]in q
        else:assert not any(k in q for k in (*c["names"],c["func"]))
        assert len(re.findall(r"[0-9]+",q))==2
        if c["group"]=="ask":assert c["question"]in lab.QUESTIONS and c["side"]is c["new"]is c["index"]is None
        else:
            assert c["side"]in (0,1)and c["index"]in range(4)and c["new"]!=c["amount"]
            assert list(map(int,re.findall("[0-9]+",q)))==[c["amount"],c["new"]]
    primary=[c for c in cases if c["group"]=="open"]
    assert any(c["shared"]for c in primary)and any(c["index"]==c["equal"]for c in primary)
    assert set(c["index"]for c in primary)==set(range(4))
    return cfg,cases

def schedule(cfg,cs):
    with patch.object(old.standard,"ARMS",ARMS):yield from old.standard.schedule(cfg,cs)

def report(rows,refs,cfg,cs):
    assert [(r["model"],r["index"],r["arm"])for r in rows]==list(schedule(cfg,cs))
    assert [(r["model"],r["index"],r["arm"])for r in refs]==[("none",i,"direct")for i in range(len(cs))]
    for r in rows+refs:
        assert r["seal"]==digest(SUITE)and len(r["turns"])==int(r["arm"]!="direct")and r["edits"]<=1
        assert r["group"]==cs[r["index"]]["group"]
        assert sum(v["command"].startswith("save-")for v in r["commands"])==int(r["check"]["saved"])
        for t in r["turns"]:
            q=t["reply"]
            assert 0<q["input"]<cfg["options"]["num_ctx"]-cfg["options"]["num_predict"]
            assert 0<q["output"]<=cfg["options"]["num_predict"] and q["ms"]<=r["ms"]+.1
    stats={g:{m:{a:summary([r for r in rows if r["group"]==g and r["arm"]==a and m in ("pool",r["model"])])
            for a in ARMS}for m in (*MODELS,"pool")}for g in GROUPS}
    direct={g:summary([r for r in refs if r["group"]==g])for g in GROUPS}
    counts=Counter()
    for m in MODELS:
        for i,c in enumerate(cs):
            if c["group"]!="open":continue
            pair={r["arm"]:r["check"]["complete"]for r in rows if (r["model"],r["index"])==(m,i)}
            counts["both"if all(pair.values())else "number"if pair["number"]else "quote"if pair["quote"]else "neither"]+=1
    return dict(episodes=len(rows),directEpisodes=len(refs),summary=stats,direct=direct,pairs=dict(counts),
                protocol=digest(LOCK),projects=digest(PROJECTS),suite=digest(SUITE),raw=digest(LOG),
                stages=digest(STAGES),reference=digest(BASE/"direct.jsonl"))

def run(live=False):
    cfg,cs=inspect_suite()
    ref=BASE/"direct.jsonl"
    if live:assert not STAGES.exists() and not LOG.exists()and not ref.exists()
    with patch.multiple(lab,LOGGING=live,STAGES=STAGES):
        with patch.multiple(driver,BASE=BASE,SUITE=SUITE,LOG=LOG,inspect_suite=lambda:(cfg,cs),
                           schedule=schedule,episode=episode,report=lambda rows:rows):
            rows=driver.play(live)
        with patch.multiple(driver,BASE=BASE,SUITE=SUITE,LOG=ref,inspect_suite=lambda:(cfg,cs),
                           schedule=lambda a,b:[("none",i,"direct")for i in range(len(cs))],
                           episode=episode,report=lambda x:x):
            if live:
                for i,c in enumerate(cs):
                    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as tmp:
                        r=episode(BASE/str(i),Path(tmp),c,"direct","none",None)
                    r.update(index=i,seal=digest(SUITE))
                    with ref.open("ab")as f:f.write(wire(r).encode()+b"\n")
            refs=[json.loads(s)for s in ref.read_bytes().splitlines()]if live else driver.play()
    assert (cfg,cs)==inspect_suite()
    return report(rows,refs,cfg,cs)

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
        print("PASS",result["episodes"],result["directEpisodes"],result["pairs"])
