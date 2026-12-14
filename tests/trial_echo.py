"""145. An optional verbatim reminder. Freeze target, checks and costs before test design."""
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import trial_side as prior
import trial_public as runner
import judge_public
from trial_side import ROOT,HERE,old,read,digest,seal,lines,local_draft,ARMS,v,shape,native
from judge_public import outputs,requested,arguments,PUBLIC,api
import echo_review as adapter

OUT=ROOT/"output/echo-0.23"
EXE=prior.OUT/"omnis.exe"
PROOF=prior.OUT/"verification.json"
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/ECHO-PLAN.md"
DATA=HERE/"layouts_echo.py"
HISTORY=[*prior.HISTORY,prior.BASE]

def protocol():
    assert digest(PROOF)=="7d927c2cd094a81f5a53646b4bcad8dc3532c00ec8a2bc1ce5af99348da01a41"
    cfg=prior.protocol()
    assert cfg==read(prior.LOCK) and len(HISTORY)==54
    assert digest(EXE)==read(PROOF)["compiler"]
    for file in (PROOF,PLAN,EXE,Path(__file__),Path(adapter.__file__),HERE/"count_echo.py",
                 HERE/"test_echo.py",HERE/"count_diagnostics.py",HERE/"post_side.py",HERE/"path_side.py"):
        cfg["files"][file.relative_to(ROOT).as_posix()]=digest(file)
    cfg.update(format="omnis-echo-trial/1",order=1450145,
               exposure=dict(focus="source",split="source+original-request"))
    return cfg

def inspect():
    cfg=protocol()
    with patch.multiple(runner,BASE=BASE,LOCK=LOCK,SUITE=SUITE,DATA=DATA,PROJECTS=PROJECTS,HISTORY=HISTORY,
                       protocol=lambda:cfg):
        _,projects,cases,overlap=runner.inspect()
    extra=[s for run in (prior,prior.prev,prior.prev.prev,runner)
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
    assert not PROJECTS.exists() and not SUITE.exists() and read(LOCK)==protocol()
    import layouts_echo as layout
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
        return adapter.RequestReview(*args,required=required,enforce=False,roles=True,explain=False,
                  request=c["steps"][0]["request"],repeat=(arm=="split"))
    interface=SimpleNamespace(PublicReview=editor,PROMPT=api.PROMPT,TURNS=api.TURNS,parse=api.parse)
    with patch.object(judge_public,"api",interface):
        return judge_public.execute(exe,project,home,p,c,arm,fetch)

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
