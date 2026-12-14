"""Run the existing release checks with the body requirement oracle enabled."""
import test_wire_profile as previous
import test_wire_rules as rules
import test_wire_rows as rows
import test_wire_controls as controls
import test_operand as old
import test_operand_codec as codec
import test_operand_view as view
from test_operand import (ROOT,CHECKS,EXTRAS,base,stats,
    tempfile,shutil,sys,patch,json,read,checked,digest,sha256,ExitStack,contextmanager,OUTPUTS,Path,
    SOURCE,links,measure,perf,driver)
OLD_BUILD=previous.EXE
PRIOR=previous.OUT
OUT=ROOT/"output/requirements-0.23"
EXE=ROOT/"build/requirements/omnis.exe"
BEFORE=PRIOR/"omnis.exe"
def get(k):return read(OUT/(k+".json"))
def save(k,data):
    with patch.object(driver,"OUT",OUT):driver.save(k,data)

original=old.inspect
def inspect(r):
    prev=original(r)
    assert r["bodyReader"]=="omnis" and 0<r["bodyFacts"]<=1024
    assert r["profileReader"]=="omnis" and 0<=r["directRows"]<=r["wordReads"]
    return prev

@contextmanager
def setup():
    with patch.multiple(old,EXE=EXE,BEFORE=BEFORE,OUT=OUT,PRIOR=PRIOR,OLD_BUILD=OLD_BUILD,
                        inspect=inspect,rebuild=rebuild),patch.multiple(codec,EXE=EXE,BEFORE=BEFORE),\
            patch.multiple(view,EXE=EXE,BEFORE=BEFORE):
        yield

def rebuild(w):
    exe=base.copy_exe(w)
    root=w/"원문 & 조립"
    before=read(PRIOR/"renew-positive.json")["source"]
    src={k:digest(SOURCE/k)for k in sorted(before)}
    assert len(src)==51 and [k for k in before if before[k]!=src[k]]==["lower/실행규격.omni"]
    for k in src:
        dest=root/k;dest.parent.mkdir(exist_ok=True,parents=True);shutil.copyfile(SOURCE/k,dest)
    a=w/"첫 결과";b=w/"둘째 결과"
    receipt=json.loads(checked(exe,"rebuild",root,a).stdout)
    files={p.name:digest(p)for p in a.iterdir()}
    assert set(files)==set(OUTPUTS)
    assert receipt==dict(format="omnis-rebuild/1",passes=2,sources=51,plans=[3,16,33],files=files)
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
    reader=digest(EXE.parent/"profile.obc")
    assert digest(EXE.parent/"fresh/profile.obc")==reader
    for n,tool in enumerate((exe,BEFORE)):
        out=w/f"reader{n}.obc"
        checked(tool,"build",root/"lower/실행규격.omni",out)
        assert reader==digest(out)
        assert json.loads(checked(exe,"profile",out).stdout)["readerSha256"]==reader
    return dict(binary=digest(exe),reader=reader,initial=receipt,second=second,source=src,stats=actual)


def run(w,k):
    if k=="controls":
        with patch.multiple(controls,EXE=EXE,BEFORE=BEFORE):return controls.run(w)
    if k=="rows":
        with patch.multiple(rows,EXE=EXE,BEFORE=BEFORE,STREAM=EXE.parent/"stream.exe"):return rows.run(w)
    if k=="rules":
        with patch.multiple(rules,EXE=EXE,BEFORE=BEFORE,READER=EXE.parent/"profile.obc"):return rules.run(w)
    with setup():
        if k=="codec":return codec.run(w)
        if k=="operand-view":return view.queries(w)
        return old.run(w,k)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    for key in sys.argv[1:] or (*CHECKS,*tuple(EXTRAS)[:-1],"operand-view","codec","controls","rows","rules"):
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:data=run(Path(d),key)
        assert data["binary"]==digest(EXE)
        if key in ("performance","linked-times","controls","operand-view") and (OUT/(key+".json")).exists():
            print("New samples (archive unchanged)",data.get("summary",data.get("results")))
        else:save(key,data)
        print("PASS",key,flush=True)
