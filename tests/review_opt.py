"""Alternate regular and optimized runs. Include the workload with no integer sites."""
from test_build_opt import (ROOT,TOOL,ok,read,save,tools,digest,Path,tempfile,json,program,SMALL,OPT,small)
import test_opt_edges as edges
from statistics import median
from review_fold_file import sample

def cohort():
    cases=read("exact")["cases"]
    opt=read("opt")["cases"];compact=read("small")["cases"]
    for name in ("factorial","third","power","sign"):
        old=cases[name]
        body=next(s for tag,s,_ in small.full.extra_cases() if tag==name) if name=="factorial" else program(old["expression"],"integer" if name=="power" else "rational")
        yield name,body,old["source"],old["expected"],{SMALL:compact[name]["sha256"],OPT:opt[name]["sha256"]}
    case=read("opt-edges")["cases"]["loop"]
    yield "loop",edges.loop(10000),case["source"],case["value"],{k:d["sha256"] for k,d in case["images"].items()}

def measure(w):
    out={}
    for name,body,source,want,expected in cohort():
        d=w/name;d.mkdir();src=d/"source.omni";src.write_bytes(body.encode())
        assert digest(src)==source,name
        groups=out[name]={k:dict(code=h,build=[],run=[]) for k,h in expected.items()}
        for i in range(12):
            for phase in ("build","run"):
                for mode in ((SMALL,OPT) if i%2==0 else (OPT,SMALL)):
                    f=d/f"{mode}{i}.bin"
                    cmd=["build",src,f,"--rv64",mode] if phase=="build" else ["run-rv64",f]
                    rc,value,err,cost=sample([TOOL,*cmd])
                    assert rc==0 and not err and digest(f)==expected[mode]
                    if phase=="run":assert value.decode().strip()==want
                    else:assert json.loads(value)["bytes"]==f.stat().st_size
                    groups[mode][phase].append(cost)
        for group in groups.values():
            for phase in ("build","run"):
                group[phase+"Median"]={k:round(median(r[k] for r in group[phase]),3) for k in ("ms","peakWorkingSet")}
        print(name,[x["runMedian"] for x in groups.values()],flush=True)
    return dict(toolSha256=tools(),cases=out)
if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:save("opt-cost",measure(Path(folder)))
