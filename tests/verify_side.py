"""Verify old and released hosts, model receipts, cost denominators, perspectives and deliverables."""
from fractions import Fraction
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile
import re,sys
import trial_side as t
from trial_side import ROOT,OUT,read,digest,lines,seal
import clean_side,native_side,layouts_side,kit_side,test_side
import count_side,post_side,contrast_side,page_side,path_side,traffic_side
import stream_guards,stream_edit
from native_side import EXE
DOC=ROOT/"docs/implementation/AI-EDIT-144.md"
GUIDE=ROOT/"docs/implementation/GROUP-EXAMPLES.md"
PROOF=OUT/"verification.json"
STAGES=ROOT/"build/side144"

def costs(scores,cfg):
    assert len(scores["sessions"])==56 and scores["receipts"]==len(lines(t.RESPONSES))
    assert scores["currency"] is None
    cost=count_side.cost
    image=ROOT/"output/draft-0.23"/cost.IMAGE.name
    for group,summary in scores["groups"].items():
        for arm,rec in summary["arms"].items():
            rows=[r for r in lines(t.LOG) if r["group"]==group and r["arm"]==arm]
            def passes(row):
                v=row["verdict"]
                return v["asked"] and not v["saved"] if group=="ask" else v["behavior"] and v["scope"] and v["saved"]
            done=sum(map(passes,rows))
            assert rec["done"]==done and rec["count"]==len(rows)==2*cfg["groups"][group]
            assert (rec["perSuccess"] is None)==(done==0)
            assert rec["wrong"]==sum(row["verdict"]["saved"] and not passes(row) for row in rows)
            assert rec["rate"]==done/len(rows)
            native=cost.query(EXE,image,OUT/"시도기록.csv",cost.NAMES[group],cost.ARMS[arm],scores["plans"][group])
            assert native==scores["native"][group][arm]
            for key in rec["totals"]:
                total=sum(Fraction(str(row["stats"][key])) for row in rows)
                failed=sum(Fraction(str(row["stats"][key])) for row in rows if not passes(row))
                assert total==Fraction(str(rec["totals"][key])) and failed==Fraction(str(rec["failed"][key]))
                if done:assert abs(float(total/done)-rec["perSuccess"][key])<0.000051
                field={"input":"건당입력","output":"건당출력","tools":"건당도구","ms":"건당초"}.get(key)
                if field:
                    if done:assert Fraction(native[field])==total/done/(1000 if key=="ms" else 1)
                    else:assert native[field] is None

def regress():
    assert native_side.check()==read(OUT/"native.json")
    with patch.object(test_side,"EXE",EXE):
        assert test_side.check()==read(OUT/"precheck.json")
    assert kit_side.check()==read(OUT/"kit.json")
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="이전 명령 ") as tmp,patch.object(stream_edit,"EXE",EXE),patch.object(stream_guards,"EXE",EXE):
        result=stream_guards.check(Path(tmp))
        assert result==read(t.EXE.parent/"guards.json")
        stream_edit.scenario(Path(tmp),"긴이모지","봄"+"👨‍👩‍👧‍👦"*1060+"날",
            [0,*[3+25*j for j in range(1061)],26506],3,1057,"꽃")
    return dict(native=True,previousGuardRejections=result["failedSavesWithoutFiles"],
                previousHost=digest(t.EXE),releaseHost=digest(EXE),previousStream=True,
                demoArchive=digest(kit_side.KIT))

def verify(deep=False):
    cfg,projects,cases,overlap=t.inspect()
    assert read(OUT/"overlap.json")==overlap
    assert overlap["priorShapes"]==84 and overlap["previousSuites"]==53
    for proof in [t.PROOF,t.prev.OUT/"verification.json"]:
        for name,h in read(proof)["files"].items():assert digest(ROOT/name)==h,name
    for i,(code,p,c) in enumerate(layouts_side.make()):
        assert c==cases[i] and (t.BASE/str(i)/"app.omni").read_bytes()==code.encode()
        assert p=={k:v for k,v in projects[i].items() if k not in ("files","revision")}
    assert read(OUT/"precheck.json")==test_side.check()
    controls=read(OUT/"controls.json")
    assert controls["suite"]==digest(t.SUITE) and controls["modelCalls"]==0
    assert controls["counts"]=={"0":10,"-1":4,"wrong":8,"shared":8,"outside":2}
    if deep:
        assert t.controls()==controls
        assert post_side.replay()==read(OUT/"replay.json")
        assert regress()==read(OUT/"regression.json")
    scores=count_side.report()
    assert scores==read(OUT/"scores.json")
    costs(scores,cfg)
    holds=post_side.assessed()
    assert holds==read(OUT/"holds.json")
    assert contrast_side.check()==read(OUT/"contrast.json")
    assert path_side.check()==read(OUT/"paths.json")
    assert traffic_side.check()==read(OUT/"traffic.json")
    gates,breakdown=post_side.audits()
    assert gates==read(OUT/"false-positives.json") and breakdown==read(OUT/"diagnosis.json")
    replay=read(OUT/"replay.json")
    assert replay["log"]==digest(t.LOG) and replay["cases"]==digest(t.SUITE) and replay["responses"]==digest(t.RESPONSES)
    assert replay["trialHost"]==digest(t.EXE) and replay["releaseHost"]==digest(EXE)
    assert replay["sessions"]==56 and replay["modelCalls"]==0
    assert replay["rows"]==sum(6*r["proposals"] for r in scores["sessions"])
    for arm in t.ARMS:
        assert sum(r["proposals"] for r in scores["sessions"] if r["arm"]==arm)==sum(p["grouped"]==(arm=="split") for p in replay["previews"])
    raw=clean_side.archive()
    assert read(OUT/"rebuild.json")==read(STAGES/"rebuild.json")
    construct=read(OUT/"clean.json")
    assert construct["archive"]==raw["archive"] and construct["compiler"]==digest(EXE)
    assert construct["emptyCache"] and not construct["usedPrepared"] and construct["priorExecutableCount"]==0
    assert construct["groupProgram"]==digest(native_side.MODULE)
    meta=read(OUT/"rebuild.json")
    assert meta["groupHost"].lower()==digest(native_side.SOURCE.with_name("side.inc"))
    assert meta["groups"]==digest(native_side.MODULE)
    assert meta["stream"]==read(t.EXE.parent/"rebuild.json")["stream"]
    for i,k in enumerate(("first","second")):
        assert digest(STAGES/k/"omnis.exe")==digest(EXE)==meta["compiler"][i].lower()
        assert digest(STAGES/k/"모으기.obc")==meta["groups"]
    assert read(OUT/"native.json")["host"]==read(OUT/"regression.json")["releaseHost"]==digest(EXE)
    assert kit_side.VIEW.read_bytes()==kit_side.render()
    assert page_side.VIEW.read_bytes()==page_side.render()
    assert read(OUT/"viewer.json")==dict(view=digest(kit_side.VIEW),widths=[360,1120],filters=18,malformedPerWidth=7,localOnly=True)
    assert read(OUT/"screen.json")==dict(view=digest(page_side.VIEW),widths=[360,1120],requests=14,attemptsPerWidth=56,external=0,mapChecks=28)
    for doc in (DOC,GUIDE,t.PLAN):
        for url in re.findall(r"\]\(([^)]+)\)",doc.read_text("utf8")):
            if url.startswith(("https://","#")):continue
            target=(doc.parent/url).resolve()
            assert target==PROOF or target.is_file(),target
    for archive in (kit_side.KIT,clean_side.ARCHIVE):
        with ZipFile(archive) as z:assert z.testzip() is None
    files=[*OUT.rglob("*"),*t.HERE.glob("*_side.py"),t.HERE/"side_trials.html",t.HERE/"side_demo.html",
           *native_side.SOURCE.parent.glob("*"),kit_side.CASES,kit_side.DEMO,DOC,GUIDE,
           t.HERE/"native_public.py",t.HERE/"gates_public.py",t.HERE/"inspect_public.py",t.HERE/"stream_guards.py",
           t.HERE/"stream_edit.py",t.HERE/"text16_kit.py",t.HERE/"text16_vectors.py",t.HERE/"clean_pages.py",
           t.HERE/"clean_diagnostics.py",STAGES/"rebuild.json",ROOT/"output/draft-0.23"/count_side.cost.IMAGE.name,
           *count_side.cost.MODULES,*(STAGES/k/f for k in ("first","second") for f in
            ("omnis.exe","compiler.c","모으기.obc","scope.obc","groups_data.h","examples.inc","scope_rules.h","scalar.inc","argument_edits.inc"))]
    entries={p.relative_to(ROOT).as_posix():digest(p) for p in sorted(set(files)) if p.is_file() and p!=PROOF}
    for src in (cfg["files"],raw["sources"],entries):
        for name,h in src.items():assert digest(ROOT/name)==h,name
    return dict(format="omnis-group-verification/1",previous=digest(t.PROOF),compiler=digest(EXE),
                trialCompiler=digest(t.EXE),protocol=digest(t.LOCK),model=cfg["hash"],
                sessions=56,receipts=scores["receipts"],replayedPreviews=len(replay["previews"]),
                exact=scores["native"],groups=scores["groups"],holds=holds["byArm"],
                files={**cfg["files"],**raw["sources"],**entries})

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    if "--regress" in sys.argv:
        doc=regress()
        path=OUT/"regression.json"
    else:
        doc=verify("--deep" in sys.argv)
        path=PROOF
    if "--record" in sys.argv and not path.exists():seal(path,doc)
    assert read(path)==doc,path
    print("PASS",path.name,len(doc.get("files",[])),digest(path))
