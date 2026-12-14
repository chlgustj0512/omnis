"""The executable alone and an explicitly supplied set of .omni files should
suffice to rebuild both kernels. Check the fixed point and non-publication."""
from test_portable import (ROOT,OUT,PRIOR,SOURCE,EXE,digest,get,save,read,sys,json,shutil,tempfile,
                           Path,checked,copy_exe,execute,ThreadPoolExecutor,single_process)
from test_assembly import OUTPUTS
from uuid import uuid4

def install(src):
    stage=read(PRIOR/"assembly.json")["stage"]
    for path,h in stage["source"].items():
        assert digest(SOURCE/path)==h
        dest=src/path;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(SOURCE/path,dest)
    return stage

def check(exe,root,dest,*args):
    p=checked(exe,"rebuild",root,dest,*args)
    actual=json.loads(p.stdout)
    expected=read(PRIOR/"assembly.json")["stage"]
    assert actual==dict(format="omnis-rebuild/1",passes=2,sources=46,plans=[3,16,28],files=expected["files"])
    assert {f.name:digest(f)for f in dest.iterdir()}==actual["files"]
    q=dest.parent/("사용"+uuid4().hex+".obc")
    checked(exe,"build",root/"lower/첫조립.omni",q,"--using",dest)
    assert digest(q)==actual["files"]["첫조립.obc"]
    return actual

def positive(w):
    exe=copy_exe(w);root=w/"부품 (확인) & 100%";stage=install(root)
    first=w/"첫 결과 & 검토";next_=w/"둘째 결과"
    a=check(exe,root,first)
    b=check(exe,root,next_,"--using",first)
    assert a==b
    assert list(exe.parent.iterdir())==[exe]
    for path,h in stage["source"].items():assert digest(root/path)==h
    assert not list(w.glob("*.omnis-*"))
    return dict(binary=digest(exe),initial=a,second=b,unchanged=len(stage["source"]))

def errors(w):
    exe=copy_exe(w);root=w/"원본";install(root)
    bad=w/"실패 결과";seen={}
    def fail(tag,code,extra=(),inner=None):
        p=checked(exe,"rebuild",root,bad,*extra,fail=code)
        if inner:assert inner.encode() in p.stderr,p.stderr
        assert not bad.exists() and not list(w.glob("*.omnis-*"))
        seen[tag]=[code,inner]
    checked(exe,"rebuild",root,fail="E_ARGUMENT")
    checked(exe,"rebuild",root,bad,"--using","",fail="E_ARGUMENT")
    fail("previousMissing","E_REBUILD_STEP",["--using",w/"missing"],"E_IO")
    fixed=root/"lower/첫조립.omni";menu=fixed.read_text(encoding="utf8")
    def mutation(first):
        fixed.write_bytes(menu.replace("원문위치.omni",first).encode())
    for k,s,code in [("parent","../원문위치.omni","E_REBUILD_PATH"),
                     ("absolute","D:/원문위치.omni","E_REBUILD_PATH"),
                     ("extension","lower/검사.txt","E_REBUILD_PATH"),
                     ("missing","lower/없음.omni","E_FILE_GRANT"),
                     ("duplicate","lower/첫조립.omni","E_REBUILD_PLAN"),
                     ("emptyName","lower/.omni","E_REBUILD_PATH")]:
        mutation(s);fail(k,code)
    fixed.write_bytes(menu.encode())
    # Even though the first pass with the old generator compiles this new
    # generator, using it for the second pass must fail before publication.
    gen=root/"lower/빌드계획.omni"
    marker="721-7-1-1 바꾸기 대상:expr 값:전파(글자분석::명령완료(state))"
    orig=gen.read_text(encoding="utf8");assert orig.count(marker)==1
    gen.write_bytes(orig.replace(marker,'721-7-1-1 반환 실패(글자분석::낱말오류(code:"E_SECOND_PASS",byteOffset:0,line:1))').encode())
    fail("newGeneratorUsed","E_REBUILD_STEP",inner="E_SECOND_PASS")
    gen.write_bytes(orig.encode())
    fn=root/"bind/입력편집.omni";saved=fn.read_bytes()
    fn.write_bytes(b"1-2 return 3\n")
    fail("brokenEnd","E_REBUILD_STEP",inner="E_PATH")
    fn.write_bytes(saved)
    bad.mkdir();sentinel=bad/"메모";sentinel.write_bytes(b"preserve")
    checked(exe,"rebuild",root,bad,fail="E_IO")
    assert list(bad.iterdir())==[sentinel] and sentinel.read_bytes()==b"preserve"
    # A child-process prohibition may stop rebuilding but not ordinary go/build.
    denied=w/"blocked"
    single_process([exe,"rebuild",root,denied],w,success=False)
    assert not denied.exists() and not list(w.glob("*.omnis-*"))
    return dict(binary=digest(exe),failure=seen,initialArgs=2,untouched=True,noChildBlocked=True)

def contention(w):
    tool=copy_exe(w);root=w/"입력";stage=install(root)
    out=w/"동일 결과"
    with ThreadPoolExecutor(max_workers=2)as pool:
        pair=list(pool.map(lambda _:execute(tool,"rebuild",root,out,cwd=tool.parent),range(2)))
    ok=[r for r in pair if not r.returncode]
    fail=[r for r in pair if r.returncode]
    assert len(ok)==len(fail)==1 and b"E_IO" in fail[0].stderr and not fail[0].stdout,pair
    assert json.loads(ok[0].stdout)["files"]==stage["files"]=={p.name:digest(p) for p in out.iterdir()}
    assert not list(w.glob("*.omnis-*"))
    return dict(binary=digest(tool),attempts=2,complete=1,partial=0)

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    for name in (sys.argv[1:] or ["errors","positive","contention"]):
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            report={"positive":positive,"errors":errors,"contention":contention}[name](Path(d))
        save("renew-"+name,report)
        print("PASS",name,flush=True)
