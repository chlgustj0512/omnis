"""Same current source and seed. Include host startup and tool calls in elapsed time."""
from test_assembly import (ROOT,OUT,PRE,PV,SEED,TOOL,STAGE,FILES,SOURCE,HOST,Path,tempfile,shutil,
                           OUTPUTS,get,save,digest,fold_cmd,json,sys)
from review_fold_file import sample
from statistics import median
def summary(runs):
    return {name:dict(ms=round(median(r["ms"]for r in rs),3),peak=max(r["peakWorkingSet"]for r in rs))
            for name in sorted({r["name"] for r in runs})if len(rs:=[r for r in runs if r["name"]==name])==3}
def measure(w):
    a=get("assembly")["stage"];cases=[]
    for mode,script in [("old",PRE/"src/bootstrap/lower/prepare_stage.ps1"),("new",HOST)]:
        tree=w/mode
        for k,h in a["source"].items():
            assert digest(SOURCE/k)==h
            dst=tree/k;dst.parent.mkdir(exist_ok=True,parents=True)
            shutil.copyfile(SOURCE/k,dst)
        recipe=tree/"lower/prepare_stage.ps1";shutil.copyfile(script,recipe)
    for n in range(3):
        for name in (["old","new"] if n%2==0 else ["new","old"]):
            out=w/f"{name}-{n}";out.mkdir()
            p,stdout,stderr,stats=sample(["pwsh","-NoProfile","-NonInteractive","-File",w/name/"lower/prepare_stage.ps1","-Directory",out,"-Seed",SEED])
            assert not p and not stderr,(stdout,stderr)
            assert all(digest(out/k)==a["files"][k]for k in OUTPUTS[-4:])
            cases.append(dict(name=name,round=n+1,**stats))
        for label in ("생성기","검사기"):
            dest=w/(label+str(n)+".omni")
            plan=a["plan"][label]
            args=fold_cmd(TOOL,OUT/"조립.obc",label,"조립",[SOURCE/x for x in plan["inputs"]],dest)
            p,stdout,stderr,stats=sample(args)
            assert not p and not stderr and json.loads(stdout)==plan["output"] and digest(dest)==plan["output"]["sha256"]
            cases.append(dict(name=label,round=n+1,**stats))
        print(n+1,cases[-4:],flush=True)
    return dict(runs=cases,summary=summary(cases),assembly=digest(OUT/"assembly.json"),
                sizes={k:[(d/k).stat().st_size for d in (PV,STAGE)]for k in FILES})
if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:r=measure(Path(d))
    if "--record" in sys.argv:save("performance",r)
    print(r["summary"])
