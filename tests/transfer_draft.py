"""Separate matched replication with unseen call-path layouts. No tuning or pooling."""
from collections import Counter
from pathlib import Path
from unittest.mock import patch
import sys,json
import trial_draft as t

BASE=t.OUT/"transfer"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/k for k in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
DATA=Path(__file__).with_name("layouts_draft.py")
RESULT=BASE/"scores.json"

def protocol():
    assert t.protocol()==t.read(t.LOCK)
    cfg=t.read(t.LOCK)
    cfg.update(order=13660,kinds=dict(layout=4),groups={"open":4},parent=t.digest(t.LOCK),
               method=t.digest(Path(__file__)),plan=t.digest(t.PLAN.with_name("DRAFT-TRANSFER.md")))
    return cfg

def layout(p):
    # For this two-library fixture, branch length, public caller, protected
    # branch and rate mode determine the shape. Also compare after permuting
    # the two libraries and the declaration order of the branches.
    return tuple(sorted((len(xs[shared]),tuple(sorted(len(branch) for j,branch in enumerate(xs) if j!=shared)))
                        for xs,shared in zip(p["branches"],p["shared"],strict=True)))

def audit():
    shapes=set()
    exact=set()
    def key(p):
        return p["rate"],tuple(tuple(map(len,xs)) for xs in p["branches"]),tuple(p["shared"])
    scanned={}
    for folder in t.HISTORY:
        if not (folder/"projects.json").exists():continue
        projects=[p for p in t.read(folder/"projects.json")["projects"] if "branches" in p and "shared" in p]
        if projects:
            scanned[folder.relative_to(t.ROOT).as_posix()]=len(projects)
            shapes.update(map(layout,projects))
            exact.update(map(key,projects))
    original=t.read(t.PROJECTS)["projects"]
    matches=[i+1 for i,p in enumerate(original) if key(p) in exact]
    shapes.update(map(layout,original))
    return dict(scanned=scanned,distinctPrior=len(shapes),mainExactLayoutMatches=matches),shapes

def inspect():
    cfg=protocol()
    assert cfg==t.read(LOCK)
    src=t.read(PROJECTS)
    suite=t.read(SUITE)
    assert src["protocol"]==t.digest(LOCK) and src["builder"]==t.digest(DATA)
    assert suite["projects"]==t.digest(PROJECTS) and suite["builder"]==t.digest(DATA)
    projects=src["projects"]
    cases=suite["cases"]
    assert len(projects)==len(cases)==4 and Counter(c["side"] for c in cases)=={0:2,1:2}
    report,seen=audit()
    assert len({layout(p) for p in projects})==4
    for i,(p,c) in enumerate(zip(projects,cases,strict=True)):
        assert layout(p) not in seen and t.literal.files(BASE/str(i))==p["files"]
        assert c["reason"]=="layout" and c["group"]=="open" and len(c["steps"])==1
        (step,)=c["steps"]
        q=step["request"]
        assert set(step)=={"request"} and p["labels"][c["side"]] in q
        assert str(c["new"])+"원" in q and p["old"]!=c["new"]
        assert all(s not in q for s in [*p["names"],p["func"],p["audit"],".omni","::","@id",
                              *(v for lib in p["branches"] for branch in lib for v in branch)])
        side=c["side"]
        allowed=set(range(len(p["branches"][side])))-{p["shared"][side]}
        assert allowed==set(c["allow"])
        assert p["branches"][0][0][0]==p["branches"][1][0][0]
    overlap=t.old.run.overlap.compare(BASE,[*t.HISTORY,t.BASE])
    assert not any(overlap[k] for k in ("acrossProjects","repeatedSources","repeatedRequests"))
    return cfg,projects,cases,dict(report,overlap=overlap,layouts=json.loads(json.dumps(list(map(layout,projects)))))

def execute(p,*args):
    return t.execute(p,*args)

def play(live):
    params=inspect()
    with t.on_host(),patch.multiple(t.old,OUT=BASE,BASE=BASE,LOCK=LOCK,SUITE=SUITE,LOG=LOG,
           RESPONSES=RESPONSES,inspect=lambda:params,execute=execute):
        t.old.play(live)

def build():
    assert t.read(LOCK)==protocol()
    import layouts_draft as data
    projects,cases=data.make()
    with t.on_host():
        for i,p in enumerate(projects):p["files"]=t.f.build(BASE/str(i),p)
    t.seal(PROJECTS,dict(protocol=t.digest(LOCK),builder=t.digest(DATA),projects=projects))
    t.seal(SUITE,dict(projects=t.digest(PROJECTS),builder=t.digest(DATA),cases=cases))
    t.seal(BASE/"overlap.json",inspect()[3])

def report():
    cfg,projects,cases,summary=inspect()
    assert t.read(BASE/"overlap.json")==summary
    assert t.read(BASE/"load.json")["model"]==cfg["hash"]
    assert t.read(BASE/"started.json")==dict(protocol=t.digest(LOCK),suite=t.digest(SUITE))
    rows,raw=t.lines(LOG),t.lines(RESPONSES)
    assert len(rows)==16
    records=[]
    n=0
    for idx,(r,(seed,i,arm)) in enumerate(zip(rows,t.schedule(cfg,cases),strict=True)):
        assert (seed,i,arm)==(r["seed"],r["project"],r["arm"]) and r["suite"]==t.digest(SUITE)
        t.checked(r)
        v=r["verdict"]
        stats=r["stats"]
        assert stats["ms"]>0 and stats["modelCalls"]==stats["tools"]==len(r["turns"])
        assert stats["builds"]==r["commands"].count("build") and stats["native"]==len(r["commands"])
        hints=[]
        for j,s in enumerate(r["turns"]):
            call=raw[n]
            n+=1
            assert (call["seed"],call["project"],call["arm"],call["turn"])==(seed,i,arm,j)
            assert call["schema"]==cfg["split"] and call["suite"]==r["suite"]
            rep=call["reply"]
            encoded=t.meter.payload(t.MODEL,cfg["split"],call["messages"],seed)
            assert rep["requestHash"]==t.amount.sha256(encoded).hexdigest() and rep["requestBytes"]==len(encoded)
            folder=BASE/"usage"/f"{idx:02d}-{j}"
            meta=dict(seed=seed,model=t.MODEL,requestHash=rep["requestHash"],requestBytes=len(encoded))
            assert t.read(folder/"planned.json")==t.read(folder/"dispatch.json")==meta
            meter=t.read(folder/"meter.json")
            assert meter["sent"] and (rep["input"],rep["output"],rep["ms"])==(meter["input"],meter["output"],meter["modelMs"])
            if isinstance(s["result"],dict) and "검토안" in s["result"] and j+1<len(r["turns"]):
                assert arm=="split" and json.loads(raw[n]["messages"][-1]["content"])["검토안"]==s["result"]["검토안"]
                hints.append(s["result"]["검토안"])
        for k in ("input","output"):assert stats[k]==sum(s["reply"][k] for s in r["turns"])
        if v["saved"]:assert v["complete"]==(v["scope"] and v["behavior"]) and len(v["observed"]["conditional"])==6
        records.append(dict(case=i+1,seed=seed,arm=arm,ok=v["complete"],wrong=v["saved"] and not v["complete"],
            asked=v["asked"],listOnly=bool(r["turns"]) and all(s["action"]==dict(tool="list") for s in r["turns"]),
            status=r["status"],presented=bool(hints),stats=stats))
    assert n==len(raw)
    arms={}
    for a in t.ARMS:
        part=[r for r in records if r["arm"]==a]
        result=t.count_retry.roll(part)
        result["allRepeatsCorrect"]=sum(all(r["ok"] for r in part if r["case"]==i) for i in range(1,5))
        result["presented"]=sum(r["presented"] for r in part)
        if not result["done"]:assert result["perSuccess"] is None
        arms[a]=result
    return dict(protocol=t.digest(LOCK),suite=t.digest(SUITE),responses=n,arms=arms,records=records)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    mode,=sys.argv[1:]
    if mode=="--plan":
        assert not DATA.exists()
        cfg=protocol()
        BASE.mkdir()
        t.seal(LOCK,cfg)
    elif mode=="--build":build()
    elif mode=="--live":
        assert len(t.lines(t.LOG))==128
        play(True)
        data=report()
        t.seal(RESULT,data)
        print(data["arms"])
    elif mode=="--replay":
        play(False)
        assert t.read(RESULT)==report()
    else:raise ValueError(mode)
