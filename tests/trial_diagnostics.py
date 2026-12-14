"""Paired trial. Reuse the frozen 141 / 142 runner, verifier, scheduler and grader."""
import json,sys
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from pathlib import Path
from unittest.mock import patch
import trial_roles as prev
import trial_public as runner
import judge_public
from trial_public import ROOT,HERE,old,read,digest,seal,lines,local_draft,ARMS,v,shape,native
from judge_public import grade,outputs,requested,arguments,PUBLIC,api
import role_review,diagnostic_review as adapter

OUT=ROOT/"output/diagnostics-0.23"
EXE=OUT/"omnis.exe"
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/DIAGNOSTICS-PLAN.md"
DATA=HERE/"layouts_diagnostics.py"
PROOF=prev.OUT/"verification.json"
HISTORY=[*prev.HISTORY,prev.BASE]

def cli(*args):return native(*args,exe=EXE)

def protocol():
    assert digest(PROOF)=="da1d7fb42f2daeae237733ac8a30fe93407f0f62e791ed7dc1fbd389bb05d357"
    cfg=prev.protocol()
    assert cfg==read(prev.LOCK) and len(HISTORY)==52
    for file in [PROOF,PLAN,Path(__file__),Path(adapter.__file__),HERE/"count_diagnostics.py",HERE/"test_diagnostics.py",
                 Path(api.__file__),ROOT/"src/values/diagnostic_state.h",ROOT/"src/values/diagnostic.inc",ROOT/"build-diagnostics.ps1",OUT/"rebuild.json",EXE]:
        cfg["files"][file.relative_to(ROOT).as_posix()]=digest(file)
    cfg.update(format="omnis-diagnostic-trial/1",order=1430143,kinds=dict(text=4,integer=4,located=2,unclear=4),prompt=api.PROMPT,turns=api.TURNS,edits=api.EDITS,
               initial=api.menu(0,0,False),exposure=dict(focus="roles-code",split="roles-detail"))
    return cfg

def inspect():
    cfg=protocol()
    with patch.multiple(runner,BASE=BASE,LOCK=LOCK,SUITE=SUITE,DATA=DATA,PROJECTS=PROJECTS,HISTORY=HISTORY,
                        protocol=lambda:cfg):
        _,projects,cases,overlap=runner.inspect()
    before=[s for run in (prev,runner) for s in read(run.OUT/"overlap.json")["shapes"]]
    assert all(s not in before for s in overlap["shapes"])
    overlap["priorShapes"]+=len(before)
    for i in range(len(cases)):
        doc=read(BASE/str(i)/"app.ons")
        assert len([n for n in doc["nodes"] if n["kind"]=="if"])>=2
    return cfg,projects,cases,overlap

def controls():
    inputs=inspect()
    with patch.multiple(runner,BASE=BASE,EXE=EXE,SUITE=SUITE,inspect=lambda:inputs):
        result=runner.controls()
    checks=[]
    for i,p in enumerate(inputs[1]):
        folder=BASE/str(i)
        with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
            args=(EXE,folder/"app.ons",p["revision"],folder/"public.examples",p["files"]["public.examples"],tmp)
            a=adapter.DiagnosticReview(*args,roles=True,enforce=False).act(dict(tool="list"))
            b=adapter.DiagnosticReview(*args,roles=True,enforce=False,explain=True).act(dict(tool="list"))
            labels=[r["역할"] for r in b["값목록"]]
            assert a==b and all(labels)
            assert sum(x.startswith("조건식") for x in labels)>=2
            checks.append(len(labels))
    result["sites"]=checks
    return result

def prepare():
    assert not PROJECTS.exists() and not SUITE.exists() and read(LOCK)==protocol()
    import layouts_diagnostics as layout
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
    # The unmodified 141 dialogue chooses an enforcement flag by arm.
    # Both arms here receive identical advisory policy and tool permissions.
    def editor(*args,required,enforce):
        assert enforce==(arm=="split")
        return adapter.DiagnosticReview(*args,required=required,enforce=False,roles=True,explain=arm=="split")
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
