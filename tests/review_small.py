"""Measure build and board separately on the same host tool, alternating order."""
import small_release as rel
rel.setup()
from test_build_small import ROOT,TOOL,ok,read,save,tools,digest,Path,tempfile,json,program,SMALL,full
from statistics import median
from review_fold_file import sample

def collect(w):
    out={}
    cases=read("exact")["cases"]
    compact=read("small")["cases"]
    for name in ("literal1","third","power","loop10000"):
        d=w/name;d.mkdir();src=d/"source.omni";case=cases[name]
        body=full.loop(10000) if name=="loop10000" else program(case["expression"],"integer" if name=="power" else "rational")
        src.write_bytes(body.encode())
        assert digest(src)==case["source"]
        groups=out[name]={}
        for mode in ("full","small"):
            groups[mode]=dict(code=case["code"] if mode=="full" else compact[name]["sha256"],build=[],run=[])
        for i in range(12):
            order=("small","full") if i%2 else ("full","small")
            for phase in ("build","run"):
                for mode in order:
                    f=d/f"{mode}{i}.bin"
                    cmd=["build",src,f,"--rv64",SMALL if mode=="small" else "--exact"] if phase=="build" else ["run-rv64",f]
                    rc,value,err,cost=sample([TOOL,*cmd])
                    assert rc==0 and not err and digest(f)==groups[mode]["code"]
                    if phase=="run":assert value.decode().strip()==case["expected"]
                    else:assert json.loads(value)["bytes"]==compact[name][mode]
                    groups[mode][phase].append(cost)
        for group in groups.values():
            for phase in ("build","run"):
                group[phase+"Median"]={k:round(median(r[k] for r in group[phase]),3) for k in ("ms","peakWorkingSet")}
        print(name,[(row["buildMedian"],row["runMedian"]) for row in groups.values()],flush=True)
    return dict(toolSha256=tools(),cases=out)

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:save("performance",collect(Path(folder)))
