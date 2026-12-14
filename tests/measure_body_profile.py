"""Alternate profiles and real runs over the same input. Include process startup."""
from test_requirements import ROOT,EXE,BEFORE,get,save,Path,digest,json,sys,tempfile,checked
from review_fold_file import sample
from statistics import median
def summarize(rows):
    result={}
    for name in ("small","generator"):
        result[name]={}
        for key in sorted({r["key"]for r in rows if r["case"]==name}):
            group=[x for x in rows if x["key"]==key and x["case"]==name]
            assert len(group)==10 and {r["order"]for r in group}==set(range(5))
            result[name][key]=dict(ms=round(median(x["ms"]for x in group),3),
                                   maxBytes=max(x["peakWorkingSet"]for x in group))
    return result
def run(w):
    small=w/"small.obc";checked(BEFORE,"build",ROOT/"src/tools/첫계산.omni",small)
    rows=[]
    for name,program,case in (("small",small,"simple"),("generator",EXE.parent/"generator.obc","generator")):
        reason=get("evidence")["cases"][case]["report"]
        assert reason["sha256"]==digest(program)
        action="run"if name=="small"else"check"
        args=[("prior",BEFORE,action),("now",EXE,action),("profile-prior",BEFORE,"profile"),
              ("profile-now",EXE,"profile"),("why",EXE,"profile","--why")]
        original=checked(BEFORE,action,program).stdout
        for i in range(10):
            j=i%5
            for pos,(key,exe,cmd,*tail)in enumerate(args[j:]+args[:j]):
                code,data,err,perf=sample([exe,cmd,program,*tail]);assert not code and not err
                if cmd==action:
                    assert data.replace(b"\r\n",b"\n")==original.replace(b"\r\n",b"\n")
                else:
                    doc=json.loads(data)
                    if key=="why":assert doc==reason
                    else:
                        reader=doc.pop("readerSha256")
                        assert reader==(digest(exe.parent/"profile.obc") if exe==EXE else get_old())
                        assert doc=={k:v for k,v in reason.items()if k not in ("reasons","readerSha256","bodyFacts")}
                rows.append(dict(case=name,round=i,key=key,order=pos,**perf))
    return dict(binary=digest(EXE),prior=digest(BEFORE),samples=rows,summary=summarize(rows))
def get_old():
    return digest(ROOT/"build/wire-profile/profile.obc")
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:r=run(Path(d))
    save("commands",r)
    print(r["summary"])
