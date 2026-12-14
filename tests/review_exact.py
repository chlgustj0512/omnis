"""Alternate before/after measurement order. Every process must return the independently checked result."""
from test_build_exact import ROOT,TOOL,REF,FILES,REFERENCE,digest,read,save,tools,Path,tempfile,program,loop,json,ok
from review_fold_file import sample
from statistics import median
from test_rv64 import independent

def results(w):
    data=read("exact")["cases"]
    control=REF/FILES[0]
    assert {n:digest(REF/n) for n in FILES}==REFERENCE
    out={}
    for name in ("decimal","loop10000","power","third"):
        d=w/name;d.mkdir();src=d/"program.omni"
        s=loop(10000) if name.startswith("loop") else program(data[name]["expression"],"integer" if name=="power" else "rational")
        src.write_bytes(s.encode())
        assert digest(src)==data[name]["source"]
        obc=d/"vm.obc";ok(TOOL,"build",src,obc)
        assert digest(obc)==data[name]["image"]
        files=[d/"before.bin",d/"after.bin"]
        for exe,b in zip((control,TOOL),files,strict=True):
            ok(exe,"build",src,b,"--rv64","--exact")
            assert independent(b.read_bytes())[0]==data[name]["expected"]
        assert digest(files[1])==data[name]["code"]
        # Use ONE identical board for both files. No checking or recompile in the timed command.
        args={"before":["run-rv64",files[0]],"after":["run-rv64",files[1]],"general":["run",obc]}
        groups={k:[] for k in args}
        order=list(args)
        for i in range(12):
            names=order[i%3:]+order[:i%3]
            for k in (names[::-1] if i%2 else names):
                rc,value,err,cost=sample([TOOL,*args[k]])
                assert rc==0 and not err and value.decode().strip()==data[name]["expected"]
                groups[k].append(cost)
        out[name]={k:dict(samples=rows,ms=round(median(r["ms"] for r in rows),3),
                        peakWorkingSet=median(r["peakWorkingSet"] for r in rows),
                        bytes=args[k][-1].stat().st_size,sha256=digest(args[k][-1])) for k,rows in groups.items()}
        print(name,{k:r["ms"] for k,r in out[name].items()},flush=True)
    return dict(toolSha256=tools(),reference=REFERENCE,cases=out)
if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:save("timings",results(Path(folder)))
