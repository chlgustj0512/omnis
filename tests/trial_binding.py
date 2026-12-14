"""Compare the same draft UI with and without the cost-item relation."""
from collections import Counter
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import sys,json
import trial_draft as prev
from trial_draft import ROOT,read,digest,seal,lines,old,f,ARMS,SEEDS,BIN,on_host
import transfer_draft as shapes
import local_draft
from build_binding import OUT,SOURCES,PKG,IMG

BASE=OUT/"trial"
HERE=Path(__file__).resolve().parent
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/k for k in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/BINDING-PLAN.md"
PROOF=prev.OUT/"verification.json"
DATA=HERE/"layouts_binding.py"
SOURCE=prev.SOURCE.with_name("binding_policy.py")
HISTORY=[*prev.HISTORY,prev.BASE,shapes.BASE]
loader=f.module("binding137",SOURCE)
binding=loader.policy(IMG)
retry=prev.last.last

class Candidate(prev.draft.Draft,binding.AmountGuard,retry.last.Candidate):
    suggestion=prev.proposal.Suggestion
    amount_reader=staticmethod(binding.inspect)

def protocol():
    assert digest(PROOF)=="d744f56cd3cb5f078efa1c13861fe2479ff045600b5a85fff747210382af236f"
    cfg=read(prev.LOCK)
    assert len(HISTORY)==len(set(HISTORY))==46
    assert digest(IMG)==binding.POLICY and prev.amount.POLICY!=binding.POLICY
    for key,h in read(PROOF)["files"].items():assert digest(ROOT/key)==h,key
    assets=[PROOF,PLAN,Path(__file__).resolve(),SOURCE,IMG,PKG,*SOURCES,OUT/"build.json",
            HERE/"local_draft.py",HERE/"trial_draft.py",HERE/"build_binding.py",HERE/"test_binding.py",
            HERE/"transfer_draft.py",HERE/"count_binding.py",HERE/"cost_approval.py"]
    cfg["files"].update({p.relative_to(ROOT).as_posix():digest(p) for p in assets})
    cfg.update(format="omnis-binding/1",order=13737,groups=dict(open=8,located=2,ask=6),
               kinds=dict(item=6,plain=2,named=2,mismatch=2,foreign=4),
               bindings=dict(focus="draft",split="draft+costItem"),
               candidate=digest(SOURCE),comparison=binding.POLICY,previousImage=prev.amount.POLICY)
    for k,h in cfg["files"].items():assert digest(ROOT/k)==h,k
    return cfg

def inspect():
    cfg=protocol()
    assert read(LOCK)==cfg
    batch=read(PROJECTS)
    suite=read(SUITE)
    assert batch["builder"]==suite["builder"]==digest(DATA)
    assert batch["protocol"]==digest(LOCK) and suite["projects"]==digest(PROJECTS)
    projects,cases=batch["projects"],suite["cases"]
    assert len(cases)==len(projects)==len({c["steps"][0]["request"] for c in cases})==16
    assert Counter(c["group"] for c in cases)==cfg["groups"]
    assert Counter(c["reason"] for c in cases)==cfg["kinds"]
    assert Counter(c["side"] for c in cases if c["group"]=="open")=={0:4,1:4}
    assert 1<sum(len(c["allow"])>1 for c in cases if c["group"]=="open")<7
    audit,seen=shapes.audit()
    seen.update(map(shapes.layout,read(shapes.PROJECTS)["projects"]))
    layouts=list(map(shapes.layout,projects))
    assert len(set(layouts))==16 and not seen.intersection(layouts)
    for i,(p,c) in enumerate(zip(projects,cases,strict=True)):
        assert prev.literal.files(BASE/str(i))==p["files"]
        assert p["branches"][0][0][0]==p["branches"][1][0][0] and all(p["shared"])
        (step,)=c["steps"]
        q=step["request"]
        assert set(step)=={"request"} and str(c["new"])+"원" in q
        assert p["labels"][c["role"]] in q and p["old"]!=c["new"]
        if c["group"]!="located":
            assert all(v not in q for v in [*p["names"],p["func"],p["audit"],".omni","::","@id",
                *(v for side in p["branches"] for b in side for v in b)])
        if c["group"]=="ask":
            assert c["side"] is None and not c["allow"]
            if c["reason"]=="mismatch":assert c["expected"]!=p["old"]
        else:
            side=c["side"]
            assert side==c["role"]
            allowed=set(range(len(p["branches"][side])))-{p["shared"][side]}
            assert allowed==set(c["allow"])
            if c["group"]=="located":
                j,=allowed
                assert p["names"][side]+"::"+p["branches"][side][j][0] in q
        if c["reason"]!="plain":
            assert str(c.get("expected",p["old"]))+"원짜리" in q
    overlap=old.run.overlap.compare(BASE,HISTORY)
    assert not any(overlap[k] for k in ("acrossProjects","repeatedSources","repeatedRequests"))
    overlap.update(olderProfiles=audit["scanned"],plusProjects=20,layoutsCompared=len(seen),
                   layouts=json.loads(json.dumps(layouts)),repeatedLayouts=[])
    return cfg,projects,cases,overlap

def execute(p,home,project,case,arm,request):
    with patch.object(retry,"Candidate",Candidate),patch.object(retry.last,"Candidate",prev.Candidate):
        return retry.execute(p,home,project,case,arm,request)

def play(live):
    inputs=inspect()
    assert read(OUT/"controls.json")["modelCalls"]==0
    with on_host(),patch.multiple(old,OUT=OUT,BASE=BASE,LOCK=LOCK,SUITE=SUITE,LOG=LOG,
                                 RESPONSES=RESPONSES,inspect=lambda:inputs,execute=execute):
        old.play(live)

def controls():
    _,projects,cases,_=inspect()
    context=SimpleNamespace(BASE=BASE,ROOT=ROOT,f=f)
    fixed=prev.controls.fixed
    records=[]
    with on_host(),patch.object(prev.controls,"t",context):
        for i,(p,c) in enumerate(zip(projects,cases,strict=True)):
            if c["group"]=="ask":continue
            side=c["side"]
            good=[fixed(p,c,i,side,j) for j in c["allow"]]
            bad=fixed(p,c,i,1-side,0)
            assert bad["function"].split("::")[1]==good[0]["function"].split("::")[1]
            assert not bad["ok"] and not bad["behavior"] and not bad["scope"]
            for r in good:
                assert r["ok"] and r["samples"]==good[0]["samples"]!=bad["samples"] and r["jobs"]==bad["jobs"]
                assert all(sum(x[0])==sum(y[0]) and x[1]==y[1] for x,y in zip(r["samples"],bad["samples"],strict=True))
            strict=None
            if len(good)>1:
                strict=fixed(p,dict(c,allow=c["allow"][1:]),i,side,0,True)
                assert not strict["ok"] and strict["behavior"] and strict["image"]==good[0]["image"]
            records.append(dict(case=i+1,allowed=good,wrongRole=bad,wrongSite=strict))
    return dict(modelCalls=0,cases=records,allowed=sum(len(r["allowed"]) for r in records),
                wrongRole=len(records),contractTests=sum(bool(r["wrongSite"]) for r in records))

def prepare():
    assert not PROJECTS.exists() and not SUITE.exists() and read(LOCK)==protocol()
    import layouts_binding as data
    projects,cases=data.make()
    with on_host():
        for i,p in enumerate(projects):p["files"]=f.build(BASE/str(i),p)
    seal(PROJECTS,dict(protocol=digest(LOCK),builder=digest(DATA),projects=projects))
    seal(SUITE,dict(projects=digest(PROJECTS),builder=digest(DATA),cases=cases))
    overlap=inspect()[3]
    seal(OUT/"overlap.json",overlap)
    print("PASS",overlap["previousSuites"],overlap["sources"],overlap["layoutsCompared"])

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    mode,=sys.argv[1:]
    if mode=="--freeze":
        assert not BASE.exists() and not DATA.exists()
        cfg=protocol()
        BASE.mkdir()
        seal(LOCK,cfg)
        print(digest(LOCK))
    elif mode=="--prepare":prepare()
    elif mode=="--controls":
        report=controls()
        seal(OUT/"controls.json",report)
        print("PASS",report["allowed"],report["wrongRole"],report["contractTests"])
    elif mode=="--live":
        with local_draft.private():play(True)
    elif mode=="--replay":
        play(False)
        seal(OUT/"replay.json",dict(log=digest(LOG),responses=digest(RESPONSES),cases=digest(SUITE),
            sessions=len(lines(LOG)),modelCalls=0,originalTime=True))
    else:raise ValueError(mode)
