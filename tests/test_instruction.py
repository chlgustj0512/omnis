"""Verify the new production path against the last shipped executable."""
import test_layout as previous
import test_layout_trace as trace
import test_layout_guards as guards
import trial_layout as lookup
import review_layout as review
from verify_layout import stable
from test_layout import (ROOT,SOURCE,Path,OUT as PRIOR,EXE as OLD_BUILD,ALL,prior,base,perf,wire,calls,
    tempfile,shutil,sys,patch,json,read,checked,digest,sha256,ExitStack,contextmanager,OUTPUTS)
OUT=ROOT/"output/instruction-0.23"
EXE=ROOT/"build/instruction/omnis.exe"
BEFORE=PRIOR/"omnis.exe"
def get(k):return read(OUT/(k+".json"))
def save(k,data):
    p=OUT/(k+".json")
    if p.exists():assert get(k)==data,k
    else:p.write_bytes((json.dumps(data,ensure_ascii=False,indent=2)+"\n").encode())

def inspect(r):
    assert r["instructions"]==r["writer"]==r["layout"]=="omnis"
    assert r["instructionRows"]==r["writerTags"] and r["instructionKinds"]==45
    assert r["callEdges"]==r["callReferences"] and r["newTargets"]+r["entryRoots"]==r["keptFunctions"]
    assert 0<=r["newTargets"]<=r["callEdges"]
    assert r["callEdges"]<=64*r["callBatches"] and r["callBatches"]<=r["callEdges"]
    assert r["instructionBytes"]>=r["instructionRows"]
    header=r["bytes"]-64-r["instructionBytes"]-r["declarationBytes"]
    assert 9<=header<=15
    return {k:r[k]for k in ("instructionRows","instructionBytes","callBatches","callEdges","newTargets")}

def stats(exe,src,dest,*args):
    results=[]
    def capture(*a,**kw):
        p=checked(*a,**kw)
        results.append(inspect(json.loads(p.stdout)))
        return p
    with patch.object(previous,"checked",capture):
        data=previous.stats(exe,src,dest,*args)
    assert len(results)==1
    return dict(data,**results[0])

@contextmanager
def setup():
    with ExitStack()as stack:
        for module in (previous,trace,guards,lookup):
            stack.enter_context(patch.object(module,"EXE",EXE))
        for module in (previous,trace,guards):
            stack.enter_context(patch.object(module,"BEFORE",BEFORE))
        stack.enter_context(patch.object(previous,"OUT",OUT))
        stack.enter_context(previous.setup())
        stack.enter_context(patch.object(wire,"compile_stats",stats))
        yield

def rebuild(w):
    exe=base.copy_exe(w)
    root=w/"원문 & 조립"
    before=read(PRIOR/"renew-positive.json")["source"]
    src={k:digest(SOURCE/k)for k in sorted(set(before)|{"lower/명령배치.omni"})}
    assert len(src)==49 and [k for k in before if before[k]!=src[k]]==["lower/원문조립.omni"]
    for k in src:
        dest=root/k;dest.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(SOURCE/k,dest)
    a=w/"첫 결과";b=w/"둘째 결과"
    receipt=json.loads(checked(exe,"rebuild",root,a).stdout)
    files={p.name:digest(p)for p in a.iterdir()}
    assert set(files)==set(OUTPUTS)
    assert receipt==dict(format="omnis-rebuild/1",passes=2,sources=49,plans=[3,16,31],files=files)
    for key in OUTPUTS[3:]:
        assert files[key]==digest(EXE.parent/key)==digest(EXE.parent/"fresh"/key)
    actual={}
    for i,key in enumerate(("첫조립","조립","generator","contracts")):
        f=root/"lower/첫조립.omni"if i==0 else a/(key+".omni")
        ref=w/f"old{i}.obc";direct=w/f"direct{i}.obc"
        checked(BEFORE,"build",f,ref)
        actual[key]=stats(exe,f,direct,"--using",a)
        assert digest(ref)==digest(direct)==files[key+".obc"]
    second=json.loads(checked(exe,"rebuild",root,b,"--using",a).stdout)
    assert second==receipt and files=={p.name:digest(p)for p in b.iterdir()}
    assert all(digest(root/k)==h for k,h in src.items()) and list(exe.parent.iterdir())==[exe]
    return dict(binary=digest(exe),initial=receipt,second=second,source=src,stats=actual)

def run(w,key):
    with setup():
        if key=="renew-positive":return rebuild(w)
        if key=="wire":
            data=wire.check(w);old=read(PRIOR/"wire.json")
            for name,fields in old["programs"].items():
                assert all(data["programs"][name][k]==v for k,v in fields.items()),name
            assert data["direct"]==old["direct"] and set(data["faults"]["rejected"])==set(old["faults"]["rejected"])
            return data
        if key=="performance":return perf.measure(w)
        if key=="trace":
            r=trace.run(w)
            assert stable(r)==stable(dict(read(PRIOR/"trace.json"),binary=digest(EXE)))
            return r
        if key=="guards":
            r=guards.run(w)
            old=read(PRIOR/"guards.json")
            assert r["limits"]==old["limits"] and set(r["refused"])==set(old["refused"])
            return r
        if key=="lookup":
            r=lookup.generate(w)
            assert stable(r)==stable(dict(read(PRIOR/"lookup.json"),binary=digest(EXE)))
            with patch.object(previous,"OUT",PRIOR):
                for grouped,k in [(False,"discovery"),(True,"grouped")]:
                    assert review.evaluate(grouped)==read(PRIOR/(k+".json"))
            return dict(r,replayed=144,newModelCalls=0)
        data=previous.replay_models(w,key=="typed")if key in ("count","typed")else prior.run(w,key)
        if key!="ordinary":assert data==dict(read(PRIOR/(key+".json")),binary=digest(EXE)),key
        return data
CHECKS=(*ALL,"trace","guards","lookup")
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    for k in sys.argv[1:] or CHECKS:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:data=run(Path(d),k)
        assert data["binary"]==digest(EXE)
        save(k,data)
        print("PASS",k,flush=True)
