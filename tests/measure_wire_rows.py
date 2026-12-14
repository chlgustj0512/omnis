"""The only build switch changed for the negative control is OMNIS_STREAM_ONLY."""
from test_wire_profile import (EXE,BEFORE,ROOT,Path,tempfile,sys,save,get,checked,patch,digest,perf,json)
from test_wire_rules import STREAM,SINGLE,report
from review_fold_file import sample
from statistics import median
def summary(samples):
    data={}
    for name in ("new-run","new-check","profile","old-run","old-check"):
        group=[r for r in samples if r["test"]==name]
        assert sorted(r["order"]for r in group)==sorted(list(range(5))*2)
        data[name]=dict(ms=round(median(r["ms"]for r in group),3),maxBytes=max(r["peakWorkingSet"]for r in group))
    return data
def run(w):
    with patch.object(perf,"BEFORE",STREAM),patch.object(perf,"EXE",EXE):result=perf.measure(w)
    assert result["files"]==get("performance")["files"]
    direct={}
    for name,path in perf.jobs():
        dst=w/(name+".obc")
        info=json.loads(checked(EXE,"build",path,dst,"--stats").stdout)
        assert digest(dst)==result["files"][name]["image"] and info["directRows"]>0
        direct[name]={k:info[k]for k in ("directRows","wordReads","wordReuses","wordRestores")}
    p=w/"file.obc";checked(EXE,"build",SINGLE,p)
    modes=[("old-run",BEFORE,"run"),("new-run",EXE,"run"),("old-check",BEFORE,"check"),
          ("new-check",EXE,"check"),("profile",EXE,"profile")]
    ready=report(p);rows=[]
    expected={k:checked(BEFORE,k,p).stdout for k in ("run","check")}
    assert expected["run"].decode().strip()=="성공(2/3)"
    for i in range(10):
        order=i%5
        for j,(name,exe,cmd)in enumerate(modes[order:]+modes[:order]):
            rc,data,err,usage=sample([exe,cmd,p])
            assert not rc and not err
            if cmd=="profile":assert json.loads(data)==ready
            else:assert data.replace(b"\r\n",b"\n")==expected[cmd].replace(b"\r\n",b"\n")
            rows.append(dict(test=name,order=j,round=i,**usage))
    return dict(result,direct=direct,startup=rows,commands=summary(rows),example=ready)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    save("contrast",r)
    print(r["summary"],r["commands"])
