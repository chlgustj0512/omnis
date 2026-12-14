"""Use the previous paired scheduler, recorder, local server, seeds, overlap check and replay."""
from pathlib import Path
from unittest.mock import patch
from collections import Counter
from tempfile import TemporaryDirectory
import json,sys
import trial_binding as last
from trial_binding import seal,digest,read,lines,local_draft,old
from judge_scalar import ROOT,OUT,EXE,HOST,cli,execute,paths,candidate,observe,grade,outputs,v
from test_scalar import DEMO

HERE=Path(__file__).parent.resolve()
BASE=OUT/"trial"
LOCK,PROJECTS,SUITE,RESPONSES,LOG=(BASE/name for name in
    ("protocol.json","projects.json","cases.json","responses.jsonl","trials.jsonl"))
PLAN=ROOT/"docs/implementation/SCALAR-PLAN.md"
DATA=HERE/"layouts_scalar.py"
PROOF=last.OUT/"verification.json"
HISTORY=[*last.HISTORY,last.BASE]
ARMS=old.ARMS

def protocol():
    assert digest(PROOF)=="77f93e207922c278017ee404d2b3d0fd0ca35e72d8ee16e4ae1d2bd4a169eec5"
    dep=read(last.LOCK)
    assert old.MODEL==dep["model"] and old.driver.model_trials.OPTIONS==dep["options"]
    sources=[PROOF,PLAN,Path(__file__),HERE/"judge_scalar.py",HERE/"test_scalar.py",HERE/"test_package.py",
             HERE/"count_scalar.py",HERE/"local_draft.py",HERE/"trial_binding.py",HERE/"edit_meter.py",
             HERE/"check_edit_overlap.py",HERE/"acceptance_pages.py",HERE/"cost_approval.py",Path(old.__file__),Path(old.driver.model_trials.__file__),
             ROOT/"src/tools/omnis_values.py",ROOT/"src/values/scalar.inc",ROOT/"build-values.ps1",
             ROOT/"build-pages.ps1",ROOT/"examples/edit/표시와알림.omni",DEMO,EXE,HOST,OUT/"rebuild.json"]
    return dict(format="omnis-values-trial/1",files={p.relative_to(ROOT).as_posix():digest(p) for p in sources},
          hash=dep["hash"],options=dep["options"],prompt=v.PROMPT,model=old.MODEL,seeds=list(old.SEEDS),
          split=v.SCHEMA,turns=4,edits=2,order=1380138,arms=list(ARMS),groups=dict(open=8,located=2,ask=4),
          kinds=dict(text=4,boolean=4,located=2,unclear=4))

def shape(doc):
    # Label-, value- and module-independent call tree from the public entry.
    nodes={n["id"]:n for n in doc["nodes"]}
    def edges(x):
        if type(x) is list:
            if x and x[0]=="call":yield x[1]
            for part in x:yield from edges(part)
        elif type(x) is dict:
            for part in x.values():yield from edges(part)
    def expand(key):
        f=nodes[key]
        connected=[]
        todo=[f]
        while todo:
            n=todo.pop()
            todo.extend(nodes[r["id"]] for r in n["children"])
            connected.extend(edges(n["attributes"]))
        return sorted(expand(k) for k in connected)
    return expand(next(n["id"] for n in nodes.values() if n["kind"]=="function" and n["attributes"]["name"] in ("main","주함수")))

def inspect():
    cfg=read(LOCK)
    assert cfg==protocol()
    batch,suite=read(PROJECTS),read(SUITE)
    assert batch["protocol"]==digest(LOCK) and suite["projects"]==digest(PROJECTS)
    assert batch["builder"]==digest(DATA)
    projects,cases=batch["projects"],suite["cases"]
    assert len(projects)==len(cases)==14
    assert Counter(c["group"] for c in cases)==cfg["groups"]
    assert Counter(c["reason"] for c in cases)==cfg["kinds"]
    desc=[]
    for i,(p,c) in enumerate(zip(projects,cases,strict=True)):
        folder=BASE/str(i)
        assert p["files"]=={f:digest(folder/f) for f in ("app.ons","app.omni")}
        doc=read(folder/"app.ons")
        desc.append(shape(doc))
        assert desc[-1]!=shape(read(DEMO)) and len(desc[-1])==2
        assert set(m for m,_,_,x in paths(doc))==set(p["modules"])
        assert len(list(paths(doc)))==2*p["width"]
        assert set(p["entries"]) <= {n["attributes"].get("name") for n in doc["nodes"]}
        assert p["kind"] in ("text","boolean") and p["old"]!=c["new"]
        (step,)=c["steps"]
        q=step["request"]
        assert set(step)=={"request"}
        if c["group"]!="located":
            assert not any(n["attributes"]["name"] in q for n in doc["nodes"] if n["kind"]=="function")
            assert not any(m in q for m in [*p["modules"],".omni","::","@id",*(n["id"] for n in doc["nodes"])])
        if c["group"]=="ask":
            assert c["side"] is None and not c["allow"]
        else:
            assert c["side"] in (0,1) and c["allow"]
            if c["group"]=="located":
                assert p["modules"][c["side"]]+"::"+p["leaf"] in q
            else:assert c["allow"]==list(range(1,p["width"]+1))
    assert len(set(map(str,desc)))==len(desc)
    for group in cfg["groups"]:
        assert {p["kind"] for p,c in zip(projects,cases) if c["group"]==group}=={"text","boolean"}
    assert {len(c["allow"]) for c in cases if c["group"]=="open"}=={1,2}
    overlap=old.run.overlap.compare(BASE,HISTORY)
    assert overlap["sources"]==overlap["distinctSources"]==14
    assert len(set(old.run.overlap.normalized(c["steps"][0]["request"]) for c in cases))==14
    assert not any(overlap[k] for k in ("acrossProjects","repeatedSources","repeatedRequests"))
    overlap.update(shapes=desc,distinctShapes=len(desc),development=shape(read(DEMO)))
    return cfg,projects,cases,overlap

def prepare():
    assert not PROJECTS.exists() and not SUITE.exists() and read(LOCK)==protocol()
    import layouts_scalar as layout
    projects=[];cases=[]
    for i,(source,p,c) in enumerate(layout.make()):
        folder=BASE/str(i)
        folder.mkdir()
        src=folder/"app.omni"
        src.write_bytes(source.encode())
        package=folder/"app.ons"
        cli("pack",package,src)
        assert cli("run",src)==cli("run",package)==outputs(p,[p["old"]]*2)[0]
        p["files"]={f:digest(folder/f) for f in ("app.ons","app.omni")}
        projects.append(p);cases.append(c)
    seal(PROJECTS,dict(protocol=digest(LOCK),builder=digest(DATA),projects=projects))
    seal(SUITE,dict(projects=digest(PROJECTS),cases=cases))
    seal(OUT/"overlap.json",inspect()[3])

def controls():
    _,projects,cases,_=inspect()
    counts=Counter()
    records=[]
    for i,(p,c) in enumerate(zip(projects,cases)):
        if c["group"]=="ask":continue
        package=BASE/str(i)/"app.ons"
        for side in (0,1):
            for at in range(1,p["width"]+1):
                with TemporaryDirectory(dir=ROOT/"tmp") as tmp:
                    s=v.Session(EXE,package,observe=True)
                    s.list(True)
                    row,=[(j,x) for j,x in enumerate(s.known,1) if x["owner"].get("module")==p["modules"][side] and x["at"]==at]
                    pos,item=row
                    dest=Path(tmp)/"check.ons"
                    s.save_copy(dest,*s.propose(pos,p["old"],c["new"]))
                    assert candidate(read(package),p,side,at,c["new"])==dest.read_bytes()
                    verdict=grade(s,dest,p,c)
                    valid=side==c["side"] and at in c["allow"]
                    assert verdict["complete"]==verdict["scope"]==valid and verdict["behavior"]==(side==c["side"])
                    status="valid" if valid else "wrongTarget" if side!=c["side"] else "wrongScope"
                    counts[status]+=1
                    records.append([i+1,side,at,status])
    assert min(counts[k] for k in ("valid","wrongTarget","wrongScope"))>0
    return dict(counts=dict(counts),records=records,modelCalls=0)

def play(live):
    assert read(OUT/"controls.json")["modelCalls"]==0
    with patch.multiple(old,OUT=OUT,BASE=BASE,LOCK=LOCK,SUITE=SUITE,LOG=LOG,
                        RESPONSES=RESPONSES,inspect=inspect,execute=execute):
        old.play(live)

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
