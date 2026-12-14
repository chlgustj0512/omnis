"""Verify live trial, replay, old and new release identities, native calculations and docs."""
from pathlib import Path
from unittest.mock import patch
from zipfile import ZipFile
import sys,re
import trial_echo as t
from trial_echo import ROOT,HERE,OUT,digest,lines,read,seal
import verify_side,post_echo,post_side,page_echo,kit_echo,native_echo,regress_echo,clean_echo
import count_echo,visit_echo,challenge_echo,test_echo,ledger_echo,refusal_echo
from native_echo import EXE,LIB
BUILD=ROOT/"build/trace145a"
PROOF=OUT/"verification.json"
PAPER=ROOT/"docs/implementation/AI-EDIT-145.md"
MANUAL=ROOT/"docs/implementation/TRACE-EXAMPLES.md"

def prior():
    assert read(t.LOCK)==t.protocol()
    for key,h in read(t.PROOF)["files"].items():
        assert digest(ROOT/key)==h,key
    cfg,projects,cases,overlap=t.inspect()
    assert overlap==read(OUT/"overlap.json")
    assert overlap["previousSuites"]==54 and overlap["priorShapes"]==98
    import layouts_echo
    for i,(source,p,c) in enumerate(layouts_echo.make()):
        assert (t.BASE/str(i)/"app.omni").read_bytes()==source.encode()
        assert {k:v for k,v in projects[i].items() if k not in ["files","revision"]}==p and cases[i]==c
    controls=read(OUT/"controls.json")
    assert controls==dict(counts={"0":10,"-1":4,"wrong":8,"shared":8,"outside":2},suite=digest(t.SUITE),modelCalls=0)
    assert test_echo.check()==read(OUT/"precheck.json")
    return cfg

def build():
    raw=clean_echo.archive()
    clean=read(OUT/"clean.json")
    assert clean["archive"]==raw["archive"] and clean["priorExecutableCount"]==0
    assert clean["compiler"]==digest(EXE) and clean["library"]==digest(LIB)
    assert clean["emptyCache"] and not clean["usedPrepared"] and clean["tracedCases"]==2
    meta=read(OUT/"rebuild.json")
    assert meta==read(BUILD/"rebuild.json")
    assert meta["format"]=="omnis-trace-build/1"
    for key,f in [("visits","visits.inc"),("emit","emit_visits.inc")]:
        assert meta[key].lower()==digest(ROOT/"src/trace"/f)
    assert [v.lower() for v in meta["compiler"]]==[digest(EXE)]*2
    for name in ("first","second"):
        assert digest(BUILD/name/"omnis.exe")==digest(EXE)==digest(BUILD/"omnis.exe")
        assert digest(BUILD/name/"모으기.obc")==meta["groups"]
    assert read(OUT/"native.json")["executable"]==read(OUT/"kit.json")["native"]==read(OUT/"regression.json")["host"]==digest(EXE)
    assert read(OUT/"native.json")["library"]==digest(LIB)
    assert read(OUT/"regression.json")["matched"]==read(t.prior.OUT/"native.json")["native"]
    assert read(OUT/"regression.json")["previousGuardRejections"]==89
    assert read(OUT/"counterexamples.json")==challenge_echo.challenge()
    assert read(OUT/"visit.json")==visit_echo.check()
    assert read(OUT/"samples.json")==kit_echo.samples()
    assert kit_echo.VIEW.read_bytes()==kit_echo.render()
    kit_echo.archive(False)
    assert read(OUT/"kit.json")["kit"]==digest(kit_echo.KIT)
    assert read(OUT/"viewer.json")==dict(view=digest(kit_echo.VIEW),widths=[360,1120],combinations=1458,invalidPerWidth=9,external=0)
    return raw

def reconcile(cfg):
    scores=count_echo.report()
    assert scores==read(OUT/"scores.json")
    with patch.multiple(verify_side,t=t,OUT=OUT,EXE=EXE):
        verify_side.costs(scores,cfg)
    post_echo.report("--results",False)
    assert refusal_echo.audit()==read(refusal_echo.FILE)
    replay=read(OUT/"replay.json")
    assert replay["sessions"]==56 and replay["modelCalls"]==0 and replay["originalTime"]
    for key,path in [("log",t.LOG),("responses",t.RESPONSES),("cases",t.SUITE),("trialHost",t.EXE),("releaseHost",EXE)]:
        assert replay[key]==digest(path)
    assert len(replay["public"])==14 and sum(r["examples"] for r in replay["public"])==84
    assert replay["rows"]==6*len(replay["previews"])==6*sum(s["proposals"] for s in scores["sessions"])
    assert sum(s["status"]=="saved" for s in scores["sessions"])==sum(x["applied"] for x in replay["previews"])
    assert ledger_echo.FILE.read_bytes()==ledger_echo.render()
    assert page_echo.VIEW.read_bytes()==page_echo.render()
    assert read(OUT/"screen.json")==dict(view=digest(page_echo.VIEW),widths=[360,1120],requests=14,attemptsPerWidth=56,external=0,mapChecks=28)
    return scores,replay

def verify(deep):
    cfg=prior()
    raw=build()
    if deep:
        assert t.controls()==read(OUT/"controls.json")
        assert post_echo.replay()==read(OUT/"replay.json")
        assert regress_echo.check()==read(OUT/"regression.json")
        assert native_echo.check()==read(OUT/"native.json")
        assert kit_echo.check()==read(OUT/"kit.json")
    scores,replay=reconcile(cfg)
    for doc in (MANUAL,PAPER,t.PLAN):
        for url in re.findall(r"\]\(([^)]+)\)",doc.read_text("utf8")):
            if url.startswith(("https://","#")):continue
            dest=(doc.parent/url).resolve()
            assert dest==PROOF or dest.is_file(),dest
    for zipfile in (kit_echo.KIT,clean_echo.ARCHIVE):
        with ZipFile(zipfile) as z:assert z.testzip() is None
    extra=["native_side.py","verify_side.py","count_side.py","post_side.py","path_side.py","page_side.py",
           "side_trials.html","contrast_side.py","clean_side.py","clean_pages.py","clean_diagnostics.py","display_side.py",
           "native_public.py","gates_public.py","inspect_public.py","stream_edit.py","stream_guards.py","test_side.py"]
    files=[*OUT.rglob("*"),*HERE.glob("*_echo.py"),*[HERE/n for n in extra],MANUAL,PAPER,
        *kit_echo.SRC.glob("*"),ROOT/"src/tools/visit_review.py",native_echo.BOOK,
        kit_echo.MUSEUM,kit_echo.MUSEUM.with_suffix(".examples"),BUILD/"rebuild.json",BUILD/"omnis.exe",
        *[p for folder in ("first","second") for p in (BUILD/folder).glob("*")],
        ROOT/"output/draft-0.23"/count_echo.cost.IMAGE.name,*count_echo.cost.MODULES]
    current={p.relative_to(ROOT).as_posix():digest(p) for p in sorted(set(files)) if p.is_file() and p!=PROOF}
    for source in (cfg["files"],raw["sources"],current):
        for key,h in source.items():assert digest(ROOT/key)==h,key
    return dict(format="omnis-visit-verification/1",previous=digest(t.PROOF),protocol=digest(t.LOCK),
        compiler=digest(EXE),trialCompiler=digest(t.EXE),sessions=56,receipts=scores["receipts"],model=cfg["hash"],
        checkedPreviews=len(replay["previews"]),exact=scores["native"],groups=scores["groups"],
        holds=read(OUT/"holds.json")["byArm"],files={**cfg["files"],**raw["sources"],**current})

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=verify("--deep" in sys.argv)
    if "--record" in sys.argv and not PROOF.exists():seal(PROOF,result)
    assert read(PROOF)==result
    print("PASS",len(result["files"]),digest(PROOF))
