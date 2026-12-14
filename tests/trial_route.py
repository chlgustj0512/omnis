"""146. Compare identical editing sessions with and without statement execution evidence."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import sys
import trial_echo as prior
import trial_public as runner
import judge_public
import visit_review as adapter
from trial_echo import ROOT,HERE,old,read,digest,seal,lines,local_draft,ARMS,v,shape,native
from judge_public import outputs,requested,arguments,PUBLIC,api

OUT=ROOT/"output/route-0.23"
EXE=prior.OUT/"omnis.exe"
PROOF=prior.OUT/"verification.json"
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/ROUTE-PLAN.md"
DATA=HERE/"layouts_route.py"
HISTORY=[*prior.HISTORY,prior.BASE]

def protocol():
    assert digest(PROOF)=="cdd2e0eb02cbd0c737d22f3151acee37ae74f96d404276d75de24672631a81db"
    cfg=prior.protocol()
    assert cfg==read(prior.LOCK) and len(HISTORY)==55
    assert digest(EXE)==read(PROOF)["compiler"]
    for file in (PROOF,PLAN,EXE,Path(__file__),Path(adapter.__file__),HERE/"count_route.py",
                 HERE/"test_route.py",OUT/"precheck.json",ROOT/"build-trace.ps1"):
        cfg["files"][file.relative_to(ROOT).as_posix()]=digest(file)
    assert len(read(OUT/"precheck.json")["checks"])==6
    cfg.update(format="omnis-route-trial/1",order=1460146,
               exposure=dict(focus="all sites",split="all sites and statement visits"),
               charge={"trace-examples":{"native":1,"builds":1,"per":"first list only"}})
    return cfg

def inspect():
    cfg=protocol()
    with patch.multiple(runner,BASE=BASE,LOCK=LOCK,SUITE=SUITE,DATA=DATA,PROJECTS=PROJECTS,HISTORY=HISTORY,
                        protocol=lambda:cfg):
        _,projects,cases,overlap=runner.inspect()
    extra=[s for run in (prior,prior.prior,prior.prior.prev,prior.prior.prev.prev,runner)
             for s in read(run.OUT/"overlap.json")["shapes"]]
    assert all(s not in extra for s in overlap["shapes"])
    overlap["priorShapes"]+=len(extra)
    for i,(p,c) in enumerate(zip(projects,cases,strict=True)):
        doc=read(BASE/str(i)/"app.ons")
        assert sum(n["kind"]=="if" for n in doc["nodes"])>=2
        assert {n["attributes"]["module"] for n in doc["nodes"] if n["kind"]=="function"
                and n["attributes"]["name"]==p["leaf"]}==set(p["modules"])
        if c["group"]=="ask":
            assert len(c["choice"])==2 and all(c["choice"])
            assert all(option in name for name,option in zip(p["entries"],c["choice"],strict=True))
            assert c["missing"] and c["accept"]
    return cfg,projects,cases,overlap

def prepare():
    import layouts_route as layout
    assert read(LOCK)==protocol() and not SUITE.exists() and not PROJECTS.exists()
    def cli(*args):return native(*args,exe=EXE)
    projects=[];cases=[]
    for i,(source,p,c) in enumerate(layout.make()):
        folder=BASE/str(i)
        folder.mkdir()
        src=folder/"app.omni"
        src.write_bytes(source.encode())
        package=folder/"app.ons"
        cli("pack",package,src)
        assert cli("run",src)==cli("run",package)==outputs(p,[p["old"]]*2)[0]
        p["revision"]=read(package)["revision"]
        cli("pin-examples",package,p["revision"],folder/"public.examples",*arguments(p["entries"],PUBLIC))
        p["files"]={f:digest(folder/f) for f in ("app.ons","app.omni","public.examples")}
        projects.append(p);cases.append(c)
    seal(PROJECTS,dict(protocol=digest(LOCK),builder=digest(DATA),projects=projects))
    seal(SUITE,dict(projects=digest(PROJECTS),cases=cases))
    seal(OUT/"overlap.json",inspect()[3])

def controls():
    inputs=inspect()
    with patch.multiple(runner,BASE=BASE,EXE=EXE,SUITE=SUITE,inspect=lambda:inputs):
        return runner.controls()

def execute(exe,project,home,p,c,arm,fetch):
    def editor(*args,required,enforce):
        assert enforce==(arm=="split")
        return adapter.VisitReview(*args,required=required,enforce=False,roles=True,explain=False,visits=enforce)
    interface=SimpleNamespace(PublicReview=editor,PROMPT=api.PROMPT,TURNS=api.TURNS,parse=api.parse)
    with patch.object(judge_public,"api",interface):
        row=judge_public.execute(exe,project,home,p,c,arm,fetch)
    traces=row["commands"].count("trace-examples")
    # trace-examples follows the same single-image execution path as run-examples.
    assert traces==int(arm=="split" and "value-roles" in row["commands"])
    row["stats"]["builds"]+=traces
    return row

def play(live):
    inputs=inspect()
    with patch.multiple(runner,BASE=BASE,EXE=EXE,SUITE=SUITE,RESPONSES=RESPONSES,LOG=LOG,OUT=OUT,
                        LOCK=LOCK,execute=execute,inspect=lambda:inputs):
        runner.play(live)

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    mode,=sys.argv[1:]
    if mode=="--freeze":
        assert not BASE.exists() and not DATA.exists()
        cfg=protocol()
        BASE.mkdir(parents=True)
        seal(LOCK,cfg)
        print(digest(LOCK))
    elif mode=="--prepare":prepare()
    elif mode=="--controls":
        result=controls()
        seal(OUT/"controls.json",result)
        print(result["counts"])
    elif mode=="--live":
        with local_draft.private():play(True)
    else:raise ValueError(mode)
