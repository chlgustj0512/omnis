"""Rotate whole builds in alternating order. Equality includes origin and digest bytes."""
from test_writer import ROOT, OUT, EXE, BEFORE, digest, Path, tempfile, sys, json, save, checked
from measure_portable import jobs as previous
from review_fold_file import sample
from statistics import median

def jobs():
    return [(k,path) for k,path,_ in previous()]+[("numbers",ROOT/"output/number-reader-0.23/합산.ons")]

def summary(rows):
    result={}
    for key,path in jobs():
        result[key]={}
        for mode in ("before","after"):
            group=[r for r in rows if r["case"]==key and r["tool"]==mode]
            assert [r["round"] for r in group]==list(range(7))
            result[key][mode]=dict(ms=round(median(r["ms"]for r in group),3),
                                  maxBytes=max(r["peakWorkingSet"]for r in group))
    return result

def measure(w):
    runs=[];files={}
    for i,(key,path)in enumerate(jobs()):
        ref=w/f"reference{i}.obc"
        checked(BEFORE,"build",path,ref)
        info=json.loads(checked(EXE,"build",path,w/f"verify{i}.obc","--stats").stdout)
        assert info["writer"]=="omnis" and info["bytes"]==ref.stat().st_size
        files[key]=dict(source=digest(path),image=digest(ref),bytes=ref.stat().st_size,cells=info["writerCells"])
        for n in range(7):
            order=[("before",BEFORE),("after",EXE)]
            if (n+i)%2:order.reverse()
            for tool,exe in order:
                dest=w/f"{key}-{n}-{tool}.obc"
                code,out,err,usage=sample([exe,"build",path,dest])
                assert code==0 and not err and json.loads(out)["bytes"]==ref.stat().st_size
                assert dest.read_bytes()==ref.read_bytes()
                runs.append(dict(case=key,tool=tool,round=n,**usage))
    return dict(binary=digest(EXE),before=digest(BEFORE),sizes=[p.stat().st_size for p in (BEFORE,EXE)],
                files=files,runs=runs,summary=summary(runs))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=measure(Path(d))
    if "--record" in sys.argv:save("performance",r)
    print(r["summary"])
