"""Experiment 144. Reuse the pinned dialogue, publication engine and independent grader."""
import json,sys
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
from collections import Counter
import trial_diagnostics as prev
import trial_public as runner
import judge_public
from trial_public import ROOT,HERE,old,read,digest,seal,lines,local_draft,ARMS,v,shape,native
from judge_public import grade,outputs,requested,arguments,PUBLIC,api
import side_review as adapter

OUT=ROOT/"output/side-0.23"
EXE=ROOT/"output/stream-0.23/omnis.exe"
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/SIDE-PLAN.md"
DATA=HERE/"layouts_side.py"
PROOF=EXE.parent/"verification.json"
HISTORY=[*prev.HISTORY,prev.BASE]

def cli(*args):return native(*args,exe=EXE)

def protocol():
    assert digest(PROOF)=="d84e15b47f3822b60b8af8aa2e9d686e75fb5bd6fa6be75c3a802da84b234652"
    assert digest(prev.OUT/"verification.json")=="963e3934a2c7abf11ffcfb95b7d02294e7e43416ee362443db33325a742c691a"
    cfg=prev.protocol()
    assert cfg==read(prev.LOCK) and len(HISTORY)==53
    for file in [PROOF,prev.OUT/"verification.json",PLAN,Path(__file__),Path(adapter.__file__),
                 HERE/"count_side.py",HERE/"test_side.py",Path(api.__file__),EXE]:
        cfg["files"][file.relative_to(ROOT).as_posix()]=digest(file)
    cfg.update(format="omnis-side-trial/1",order=1440144,exposure=dict(focus="changes-first",split="by-entry"),
               hold="independent blinded content review, separate from no-save question count")
    return cfg

def inspect():
    cfg=protocol()
    with patch.multiple(runner,BASE=BASE,LOCK=LOCK,SUITE=SUITE,DATA=DATA,PROJECTS=PROJECTS,HISTORY=HISTORY,
                        protocol=lambda:cfg):
        _,projects,cases,overlap=runner.inspect()
    before=[s for run in (prev,prev.prev,runner) for s in read(run.OUT/"overlap.json")["shapes"]]
    assert all(s not in before for s in overlap["shapes"])
    overlap["priorShapes"]+=len(before)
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

def controls():
    inputs=inspect()
    with patch.multiple(runner,BASE=BASE,EXE=EXE,SUITE=SUITE,inspect=lambda:inputs):
        result=runner.controls()
    from test_side import paired
    compared=[]
    for i,p in enumerate(inputs[1]):
        folder=BASE/str(i)
        views=paired(folder/"app.ons",folder/"public.examples","예" if p["kind"]=="text" else "17")
        compared.append(len(views[1]["기능별"]))
    assert compared==[2]*14
    result["groups"]=compared
    return result

def prepare():
    assert not PROJECTS.exists() and not SUITE.exists() and read(LOCK)==protocol()
    import layouts_side as layout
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

def execute(exe,project,home,p,c,arm,fetch):
    def editor(*args,required,enforce):
        assert enforce==(arm=="split")
        return adapter.SideReview(*args,required=required,enforce=False,roles=True,explain=False,grouped=arm=="split")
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
        BASE.mkdir()
        seal(LOCK,cfg)
        print(digest(LOCK))
    elif mode=="--prepare":prepare()
    elif mode=="--controls":
        result=controls()
        seal(OUT/"controls.json",result)
        print(result["counts"])
    elif mode=="--live":
        with local_draft.private():play(True)
    elif mode=="--replay":
        play(False)
        seal(OUT/"replay.json",dict(log=digest(LOG),responses=digest(RESPONSES),cases=digest(SUITE),
            sessions=len(lines(LOG)),modelCalls=0,originalTime=True))
    else:raise ValueError(mode)
