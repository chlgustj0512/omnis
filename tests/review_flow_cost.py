"""Measure optional validation separately from default build and the guest program."""
from statistics import median
from test_build_flowcheck import (ROOT,OUT,LAST,TOOL,STAGE,FILES,FRESH,PRIOR,Path,tools,ok,json,prior,
                                  save,digest,previous,tempfile,packed)
from review_build_paths import Counts,sample,SIZES
from review_task_audit import source
from review_task_controls import python_case,omnibus
def compare(w,old,n,count):
    ref=prior.read("cost")["cases"][str(n)]
    tag=f"batch{n}";p=packed(w,tag,source(n));image=w/"sample.obc"
    ok(TOOL,"build",p,image)
    assert digest(p)==ref["package"] and digest(image)==ref["image"]
    common={"previous":[old,"build",p],"current":[TOOL,"build",p],"review":[TOOL,"build",p],
            "standalone":[TOOL,"check-tasks",image],"runBefore":[old,"run",image],"run":[TOOL,"run",image]}
    order=list(common)
    raw={};times={k:[] for k in order}
    for i in range(2*len(order)):
        j=i%len(order)
        seq=order[j:]+order[:j]
        for key in seq[::1 if i<len(order) else -1]:
            args=common[key].copy();target=w/f"case-{key}-{i}.obc"
            if args[1]=="build":args.append(target)
            if key=="review":args.append("--review-tasks")
            status,out,err,stats=sample(args)
            assert status==0 and not err and raw.setdefault(key,out)==out,(key,err)
            if args[1]=="build":assert digest(target)==ref["image"]
            times[key].append(stats)
    assert raw["previous"]==raw["current"] and raw["run"]==raw["runBefore"]
    assert raw["run"].decode().strip()==f"성공({3*n})"
    report=json.loads(raw["review"]);flow=report.pop("taskFlow")
    assert flow==json.loads(raw["standalone"]) and report==json.loads(raw["current"])
    assert flow["counts"]["wait"]==flow["counts"]["drop"]==1
    assert ok(TOOL,"audit-tasks",image,"--events","--responsibility")==prior.capture(tag).read_bytes()
    stats={k:dict(samples=values,ms=round(median(x["ms"] for x in values),3),
                  peakWorkingSet=median(x["peakWorkingSet"] for x in values),
                  bytes=len(raw[k]),tokens=count(raw[k].decode().strip())) for k,values in times.items()}
    return dict(package=digest(p),image=digest(image),measurements=stats,sourceBytes=len(source(n).encode()),
                packageBytes=p.stat().st_size,imageBytes=image.stat().st_size)
def controls(w,n,count):
    # Same checked source, selected edit, Python AST, git patch and expected counters as #26.
    plain,typed=[python_case(w,n,t,count) for t in (False,True)]
    omni=omnibus(w,n,count,prior.read("cost")["cases"][str(n)])
    assert omni["after"]==plain["after"]==typed["after"]
    return dict(plain=plain,typed=typed,omnis=omni)
def main():
    count=Counts();data={};comparisons={}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as f:
        work=Path(f);old=previous(work)
        for n in SIZES:
            w=work/str(n);w.mkdir()
            data[str(n)]=compare(w,old,n,count)
            print(n,{k:v["ms"] for k,v in data[str(n)]["measurements"].items()},flush=True)
        sizes={f:[(old.parent/f).stat().st_size,(STAGE/f).stat().st_size] for f in FILES}
        save("cost",dict(toolSha256=tools(),prior=digest(PRIOR),modelCalls=0,sizes=sizes,cases=data))
        for n in SIZES:
            w=work/f"controls{n}";w.mkdir()
            comparisons[str(n)]=controls(w,n,count)
        baseline=ROOT/"output/build-audit-0.23/controls.json"
        assert json.loads(baseline.read_bytes())["cases"]==comparisons
        save("controls",dict(toolSha256=tools(),modelCalls=0,reference=digest(baseline),cases=comparisons))
        print("PASS same checked edits and prior controls")
if __name__=="__main__":main()
