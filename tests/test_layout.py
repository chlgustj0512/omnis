"""Re-run the previous release suites against the new compiler in isolated work directories."""
from test_writer import (ROOT, SOURCE, OUT as PRIOR, EXE as OLD_BUILD, OUTPUTS, base, SUITES,
                         json, digest, tempfile, Path, sha256, checked, read, sys, shutil, patch)
from contextlib import ExitStack,contextmanager
import test_writer as prior
import test_writer_wire as wire
import test_bootstrap_calls as calls
import review_count as ai
import measure_writer as perf
OUT=ROOT/"output/layout-0.23"
EXE=ROOT/"build/layout/omnis.exe"
BEFORE=PRIOR/"omnis.exe"
def get(k):return read(OUT/(k+".json"))
def save(k,r):
    path=OUT/(k+".json")
    if path.exists():assert get(k)==r,k
    else:path.write_bytes((json.dumps(r,ensure_ascii=False,indent=2)+"\n").encode())

def stats(exe,src,dest,*args):
    r=json.loads(checked(exe,"build",src,dest,*args,"--stats").stdout)
    image=dest.read_bytes()
    assert r["writer"]==r["layout"]=="omnis" and r["bytes"]==len(image)
    assert sha256(image[:-64]).hexdigest().encode()==image[-64:]
    assert r["bytes"]==r["writerBytes"]+r["literalBytes"]+64
    assert 0<r["declarationBytes"]<=r["bytes"]-64
    part=r["declarationCells"]
    assert 0<part<=r["writerCells"]
    # A deliberate flush before mirror verification splits the two batches.
    assert r["writerBatches"]==(part+255)//256+(r["writerCells"]-part+255)//256
    assert r["declarationBatches"]==(r["declarationRows"]+63)//64
    assert r["entryRoots"]<=r["keptFunctions"] and r["movedCalls"]<=r["callReferences"]
    return {k:v for k,v in r.items() if k.startswith(("writer","declaration")) or k in
        ("entryRoots","keptFunctions","omittedFunctions","keptLocations","omittedLocations","movedLocations",
         "callReferences","movedCalls","literalBytes","bytes") if k!="writer"}

@contextmanager
def setup():
    with ExitStack()as changes:
        for module in (base,prior,wire,perf,ai):
            changes.enter_context(patch.object(module,"EXE",EXE))
        for module in (prior,wire,perf):
            changes.enter_context(patch.object(module,"BEFORE",BEFORE))
        changes.enter_context(patch.object(prior,"OUT",OUT))
        changes.enter_context(patch.object(wire,"compile_stats",stats))
        yield

def rebuild(w):
    exe=base.copy_exe(w)
    root=w/"원문 & 조립"
    before=read(PRIOR/"renew-positive.json")["source"]
    src={k:digest(SOURCE/k) for k in sorted(set(before)|{"lower/실행배치.omni"})}
    assert len(src)==48 and [k for k in before if before[k]!=src[k]]==["lower/원문조립.omni"]
    for k in src:
        dest=root/k;dest.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(SOURCE/k,dest)
    a=w/"첫 결과";b=w/"둘째 결과"
    receipt=json.loads(checked(exe,"rebuild",root,a).stdout)
    files={p.name:digest(p)for p in a.iterdir()}
    assert set(files)==set(OUTPUTS)
    assert receipt==dict(format="omnis-rebuild/1",passes=2,sources=48,plans=[3,16,30],files=files)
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

def replay_models(w,variant):
    data=ai.evaluate(w,False,variant)[0]
    previous=read(PRIOR/("typed.json"if variant else "count.json"))
    assert data==dict(previous,binary=digest(EXE))
    return dict(binary=digest(EXE),replayed=data["modelCalls"],liveCalls=0,
                outcomes={k:{f:n["both"][f]for f in ("edited","missed","wrong","hold","invalid","toolCalls")}
                          for k,n in data["summary"].items()})

ALL=(*SUITES,"values","entries","renew-positive","ordinary","renew-errors","renew-contention","wire",
     "history","count","typed")
def run(w,key):
    with setup():
        if key=="renew-positive":return rebuild(w)
        if key=="wire":
            r=wire.check(w)
            old=read(PRIOR/"wire.json")
            assert r["direct"]==old["direct"] and set(r["faults"]["rejected"])==set(old["faults"]["rejected"])
            for name,value in old["totals"].items():
                if name!="writerBatches":assert r["totals"][name]==value
            return r
        if key in ("count","typed"):return replay_models(w,key=="typed")
        if key=="performance":return perf.measure(w)
        data=prior.run(w,key)
        if key!="ordinary":assert data==dict(read(PRIOR/(key+".json")),binary=digest(EXE)),key
        return data

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    for k in sys.argv[1:] or ALL:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:data=run(Path(d),k)
        assert data["binary"]==digest(EXE)
        save(k,data)
        print("PASS",k,flush=True)
