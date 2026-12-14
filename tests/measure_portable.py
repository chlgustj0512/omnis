"""Compare per-edit invocation, one-shot compile/run and cached execution.
Timing includes startup. The existing old compiler is copied with both DLLs.
"""
from test_portable import ROOT,OUT,EXE,STAGE,FILES,Path,tempfile,digest,copy_exe,save,get,sys,shutil,checked,json,sha256
from review_fold_file import sample
from statistics import median

def jobs():
    return [
        ("add",next((ROOT/"examples").glob("01-*.omni")),[]),
        ("game",ROOT/"examples/tasks/게임입력전달.omni",[]),
        ("assembler",ROOT/"output/self-assemble-0.23/release/조립.omni",["검사기목록"])
    ]
MODES=["previous","portable","go","saved"]
def summary(rows):
    result={}
    for job,_,_ in jobs():
        stats={}
        for mode in MODES:
            subset=[row for row in rows if row["job"]==job and row["mode"]==mode]
            assert sorted(row["round"]for row in subset)==list(range(1,8))
            assert all(len(t["calls"])==(2 if mode in MODES[:2] else 1)for t in subset)
            stats[mode]=dict(ms=round(median(sum(c["ms"]for c in r["calls"])for r in subset),3),
                maxWorkingSet=max(c["peakWorkingSet"] for r in subset for c in r["calls"]))
        result[job]=stats
    return result

def measure(w):
    exe=copy_exe(w);old=w/"분리형";old.mkdir()
    for f in FILES:shutil.copyfile(STAGE/f,old/f)
    initial=old/FILES[0];rows=[];manifest={}
    for job,path,args in jobs():
        saved=w/(job+".obc")
        checked(initial,"build",path,saved)
        reference=checked(initial,"run",saved,*args).stdout
        manifest[job]=dict(source=digest(path),obc=digest(saved),output=sha256(reference).hexdigest())
        for n in range(7):
            for mode in MODES[n%4:]+MODES[:n%4]:
                times=[]
                def call(*args):
                    code,out,err,stats=sample(list(args))
                    assert code==0 and not err,(code,err)
                    times.append(stats)
                    return out
                if mode in MODES[:2]:
                    target=exe if mode=="portable" else initial
                    image=w/f"{job}_{mode}_{n}.obc"
                    call(target,"build",path,image)
                    response=call(target,"run",image,*args)
                    assert digest(image)==digest(saved)
                elif mode=="go":response=call(exe,"go",path,*args)
                else:response=call(exe,"run",saved,*args)
                assert response==reference
                rows.append(dict(job=job,mode=mode,round=n+1,calls=times))
        print("PASS",job,flush=True)
    return dict(binary=digest(exe),previous={k:digest(old/k)for k in FILES},
        sizes=[sum((old/k).stat().st_size for k in FILES),exe.stat().st_size],
        inputs=manifest,runs=rows,summary=summary(rows))

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:r=measure(Path(d))
    if "--record" in sys.argv:save("performance",r)
    print(r["summary"])
