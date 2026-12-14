"""Audit content, regrade every final state independently and replay the frozen model responses."""
from item_actions import *
from pypdf import PdfReader
from verify_portable import hashes
from zipfile import ZipFile
from decimal import Decimal
from collections import Counter
import trial_actions as trial
import holdout_actions as unseen
import package_actions as bundle
import check_item_actions as direct
import action_boundaries as boundaries
import check_actions_map as web
import bench_actions as perf
import regress_actions as previous

PDF=ROOT/"output/pdf/OMNIS_증감수정_0.23-dev.pdf"
DOC=ROOT/"docs/implementation/ITEM-ACTIONS.md"
OUTPUT=OUT/"verification.json"
def pinned():
    v=read(PRIOR/"verification.json");history=get("previous/manifest")
    assert len(history["files"])==3
    assert history["prior"]==digest(PRIOR/"verification.json") and v["binary"]==digest(BEFORE)
    for k,h in v["sourceSha256"].items():
        p=OUT/"previous"/k if k in history["files"]else ROOT/k
        assert digest(p)==h==history["files"].get(k,h),k
    for k,h in v["outputSha256"].items():assert digest(PRIOR/k)==h,k
    assert set(v["outputSha256"])=={p.relative_to(PRIOR).as_posix()for p in PRIOR.rglob("*")if p.is_file()and p!=PRIOR/"verification.json"}
    return v

def recompute():
    cfg,cs=trial.inspect_suite()
    r=get("trial")
    data=[json.loads(s)for s in trial.LOG.read_bytes().splitlines()]
    assert r==trial.report(data)and r["episodes"]==64
    for row in data:
        c=cs[row["index"]];z=row["check"]
        assert c["group"]==row["group"]and row["edits"]<=2 and 0<len(row["turns"])<=4
        assert z["saved"]==(row["status"]=="saved")
        if not z["saved"]:
            assert not z["complete"]
            continue
        after=[list(x)for x in c["values"]]
        (i,pos,src,dst),=z["diff"]
        assert src==after[i][pos-1]and dst!=src
        after[i][pos-1]=dst
        assert z["observed"]==[*after,sum(map(sum,after))]
        failure=any(v<0 for part in after for v in part)
        assert z["asyncResult"]==('성공(실패(실행실패("음수 항목")))'if failure else f'성공(성공({len(after[0])+len(after[1])}))')
        assert z["complete"]==(i==c["side"]and pos in c["allow"]and dst-src==c["delta"])
        assert [v["command"]for v in row["commands"]][-7:]==["preview-items","save-items","build","run","run","run","run"]
        action=row["turns"][-1]["action"]
        if "delta"in action:assert row["arm"]=="choice"and dst==src+action["delta"]
        else:assert dst==action["new"]
    groups=0
    for g,results in r["summary"].items():
        for m,stats in results.items():
            for a in cfg["arms"]:
                rows=[x for x in data if x["arm"]==a and m in ("pool",x["model"])and (
                    g==x["group"]or (x["group"]=="open"and g==cs[x["index"]]["intent"]))]
                success=sum(x["status"]=="ask" if g=="ask"else x["check"]["complete"]for x in rows)
                budget=Counter()
                for x in rows:
                    budget["ms"]+=Decimal(str(x["ms"]))
                    budget["nativeCalls"]+=len(x["commands"])
                    for step in x["turns"]:
                        budget["modelCalls"]+=1
                        budget["toolCalls"]+=int((step["action"]or{}).get("tool")in ("list","edit","source"))
                        for k in ("input","output"):
                            budget[k]+=step["reply"][k]
                            budget["tokens"]+=step["reply"][k]
                z=stats[a]
                assert z["success"]==success and z["tasks"]==len(rows)and set(budget)==set(z["totals"])
                for k,value in budget.items():
                    assert float(value)==z["totals"][k]
                    assert z["perSuccess"][k]==(round(float(value)/success,3)if success else None)
                groups+=1
    assert groups==30
    return dict(cases=len(cs),episodes=len(data),totals=groups,modelCalls=r["calls"])
def check(w):
    def work(n):
        p=w/n;p.mkdir();return p
    prior=pinned()
    raw=OUT/"omnis.exe"
    assert digest(EXE)==digest(raw)
    assert previous.audit()==39
    for filename in ("generator.omni","contracts.omni","generator.obc","contracts.obc","profile.obc"):
        assert digest(EXE.parent/filename)==digest(EXE.parent/"fresh"/filename)==digest(OLD.parent/filename)
    assert direct.check(work("signed"))==get("actions")
    assert len(get("actions")["refused"])==25
    assert boundaries.run(work("pages"))==get("boundaries")
    for item in get("bench")["cases"].values():assert perf.aggregate(item["rows"])==item["summary"]
    print("PASS pinned predecessor, exact change transactions and historical suites",flush=True)
    unseen.prepare()
    assert len(trial.controls(work("gold")))==6
    assert trial.play(False)==get("trial")
    evidence=recompute()
    print("PASS offline replay",evidence,flush=True)
    assert bundle.PAGE.read_bytes()==web.render()
    assert get("screen")==dict(widths=[360,1080],episodes=64,tasks=16,externalRequests=0,page=digest(bundle.PAGE))
    package=bundle.inspect(work("release"))
    assert package==get("package")and package["numberPairs"]==48 and len(package["files"])==100
    with ZipFile(bundle.ARCHIVE)as z:
        assert z.testzip()is None
        assert all(z.read(k)==p.read_bytes()for k,p in bundle.sources().items())
    pages=[p.extract_text()for p in PdfReader(PDF).pages]
    assert len(pages)==2 and all(s in pages[0]for s in bundle.steps())and "2-3-1-88"in pages[1]
    print("PASS archive, guide, PDF and local comparison",flush=True)
    code=[*(ROOT/k for k in prior["sourceSha256"]),*(ROOT/k for k in read(trial.LOCK)["inputs"]),
          *(ROOT/"tests"/(k+".py")for k in ("verify_actions","package_actions","check_item_actions","regress_actions",
            "check_actions_map","bench_actions","holdout_actions","action_boundaries")),DOC,PDF,ROOT/"tmp/pdfs/review_actions.py",
          ROOT/"tests/build-item-actions-stream.ps1",ROOT/"tests/actions_map.html",EXE.parent/"stream.exe",
          EXE.parent/"fresh/seed.exe",*(p for p in EXE.parent.rglob("*")if p.suffix in (".omni",".obc"))]
    return dict(format="omnis-item-actions-review/1",binary=digest(EXE),archive=digest(bundle.ARCHIVE),
             previous=digest(PRIOR/"verification.json"),priorSources=len(prior["sourceSha256"]),priorOutputs=len(prior["outputSha256"]),
             regression=previous.audit(),trial=evidence,sourceSha256=hashes(ROOT,code),
             outputSha256=hashes(OUT,[p for p in OUT.rglob("*")if p.is_file()and p!=OUTPUT]))
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:v=check(Path(d))
    if "--record"in sys.argv:save("verification",v)
    assert v==get("verification")
    print("PASS",digest(OUTPUT),len(v["sourceSha256"]),len(v["outputSha256"]))
