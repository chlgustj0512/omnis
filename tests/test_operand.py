"""Run the existing independent suites with the new host and the pinned prior release."""
import test_instruction as driver
import test_instruction_cover as cover
import test_instruction_guards as guards
import test_instruction_links as links
import test_instruction_runtime as runtime
import test_instruction_games as games
import measure_instruction as measure
from test_instruction import (ROOT,SOURCE,EXE as OLD_BUILD,OUT as PRIOR,CHECKS,base,trace,perf,
    tempfile,shutil,sys,patch,json,read,checked,digest,sha256,ExitStack,contextmanager,OUTPUTS,Path)
OUT=ROOT/"output/operand-0.23"
EXE=ROOT/"build/operand/omnis.exe"
BEFORE=PRIOR/"omnis.exe"
EXTRAS={"coverage":cover.run,"runtime":runtime.run,"edge-tests":guards.run,
        "callers":links.run,"games":games.run,"linked-times":measure.measure}
def get(k):return read(OUT/(k+".json"))
def save(k,data):
    with patch.object(driver,"OUT",OUT):driver.save(k,data)

original=driver.inspect
def inspect(r):
    prev=original(r)
    assert r["operands"]=="omnis" and r["primitiveKinds"]==43 and r["literalPlans"]==69
    extra={k:r[k]for k in ("unaryRows","binaryRows","literalRows")}
    assert sum(extra.values())<=r["instructionRows"] and extra["literalRows"]>=r["writerBits"]
    return dict(prev,**extra)

stats=driver.stats
@contextmanager
def setup():
    with ExitStack()as stack:
        for module in (driver,cover,guards,links,runtime,games,measure):
            for name,value in (("OUT",OUT),("EXE",EXE),("BEFORE",BEFORE),("OLD_BUILD",OLD_BUILD)):
                if hasattr(module,name):stack.enter_context(patch.object(module,name,value))
        stack.enter_context(patch.object(driver,"inspect",inspect))
        stack.enter_context(patch.object(driver,"rebuild",rebuild))
        yield

def rebuild(w):
    exe=base.copy_exe(w)
    root=w/"원문 & 조립"
    before=read(PRIOR/"renew-positive.json")["source"]
    src={k:digest(SOURCE/k)for k in sorted(set(before)|{"lower/피연산자.omni"})}
    assert len(src)==50 and [k for k in before if before[k]!=src[k]]==["lower/원문조립.omni"]
    for k in src:
        dest=root/k;dest.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(SOURCE/k,dest)
    a=w/"첫 결과";b=w/"둘째 결과"
    receipt=json.loads(checked(exe,"rebuild",root,a).stdout)
    files={p.name:digest(p)for p in a.iterdir()}
    assert set(files)==set(OUTPUTS)
    assert receipt==dict(format="omnis-rebuild/1",passes=2,sources=50,plans=[3,16,32],files=files)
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


def run(w,k):
    with setup():
        if k in EXTRAS:return EXTRAS[k](w)
        return driver.run(w,k)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    for key in sys.argv[1:] or (*CHECKS,*tuple(EXTRAS)[:-1]):
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:data=run(Path(d),key)
        assert data["binary"]==digest(EXE)
        if key in ("performance","linked-times") and (OUT/(key+".json")).exists():
            print("New samples (archive unchanged)",data.get("summary",data.get("results")))
        else:save(key,data)
        print("PASS",key,flush=True)
