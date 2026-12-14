"""Replay existing tests in a directory with only one native executable.
No fallback to a library or external generator/checker from the release."""
from test_assembly import (ROOT,STAGE,SOURCE,FILES,BASE,LAST,OUT as PRIOR,Path,tempfile,digest,
                           sys,json,shutil,os,subprocess,OUTPUTS,single_process)
from concurrent.futures import ThreadPoolExecutor
import test_standalone_build as suites
from test_standalone_build import execute
from test_bootstrap_expr import PAD,SCORE
from hashlib import sha256
import re
OUT=ROOT/"output/portable-0.23"
EXE=ROOT/"build/portable/omnis.exe"
def read(p):return json.loads(p.read_bytes())
def get(k):return read(OUT/(k+".json"))
def save(k,v):
    f=OUT/(k+".json")
    if f.exists():assert get(k)==v,k
    else:f.write_bytes((json.dumps(v,ensure_ascii=False,indent=2)+"\n").encode())

def copy_exe(w):
    folder=w/"옴니스 (독립 실행)";folder.mkdir()
    exe=folder/"omnis.exe";shutil.copyfile(EXE,exe)
    return exe

def checked(exe,*args,fail=None,cwd=None):
    p=execute(exe,*args,cwd=cwd or exe.parent)
    if fail:
        assert p.returncode and not p.stdout and fail.encode() in p.stderr,(args,p.returncode,p.stdout,p.stderr)
    else:assert not p.returncode and not p.stderr,(args,p.returncode,p.stdout,p.stderr)
    return p

def native_run(exe,src,image,args):
    a=execute(exe,"go",src,*args,cwd=exe.parent)
    b=execute(exe,"run",image,*args,cwd=exe.parent)
    assert (a.returncode,a.stdout)==(b.returncode,b.stdout),(src,args,a,b)
    if b.returncode:
        match=lambda p:re.search(rb":\d+ \[.*",p.stderr).group()
        assert match(a)==match(b),(src,args,a.stderr,b.stderr)
    else:assert not a.stderr and not b.stderr
    return [a.returncode,(a.stderr if a.returncode else a.stdout).decode().strip().replace(str(src),src.name)]

def examples(w,out,exe):
    pairs={}
    def build(src,dest,**kwargs):
        info=suites.build(src,dest,**kwargs)
        pairs[src.name]=(src,dest)
        return info
    observed=suites.run_examples(w,None,out,build)
    values={}
    for name,program in observed["programs"].items():
        src,image=pairs[name]
        values[name]=[native_run(exe,src,image,args)for args,_ in program["cases"]]
    name,=pairs.keys()-observed["programs"].keys()
    values[name]=[native_run(exe,*pairs[name],[])]
    assert values[name][0][0]==3 and observed["runtimeBudget"]["id"] in values[name][0][1]
    return observed,values

def regress(root,suite):
    exe=copy_exe(root)
    work=root/"work";work.mkdir()
    out=root/"기록";out.mkdir()
    before=suites.STAGE,suites.FILES
    suites.STAGE=exe.parent;suites.FILES=(exe.name,)
    direct={}
    try:
        if suite=="examples":data,direct=examples(work,out,exe)
        elif suite=="native":data=suites.native(work,suites.build,out)
        elif suite=="hardware":data=suites.hardware(work,suites.build,out)
        elif suite=="links":data=suites.links(work,STAGE/"contracts.obc",suites.build,out)
        elif suite=="errors":
            # Original tests read inputs from this folder to construct deliberately
            # broken/custom variants. They never supply an implicit default.
            for name in ("generator.omni","contracts.obc","generator.obc"):shutil.copyfile(STAGE/name,exe.parent/name)
            data=suites.boundaries(work,out)
        elif suite=="reviews":data=suites.reviewed_edits(work,out)
        else:assert suite=="corpus";data=suites.compatibility(work,out)
    finally:suites.STAGE,suites.FILES=before
    if suite!="errors":assert list(exe.parent.iterdir())==[exe]
    earlier=read(BASE/f"checked/{suite}.json");earlier.pop("toolSha256")
    data=json.loads(json.dumps(data,ensure_ascii=False))
    assert data==earlier,(suite,[k for k in data if data[k]!=earlier.get(k)])
    return dict(binary=digest(exe),observations=data,direct=direct)

def ordinary(w):
    exe=copy_exe(w)
    expected=read(PRIOR/"assembly.json")["stage"]["files"]
    info=json.loads(checked(exe,"builtins").stdout)
    assert info==dict(format="omnis-portable/1",**{k:expected[k] for k in FILES[-2:]})
    assert checked(exe,"--version").stdout.strip()==b"omnis-build/1"
    checks={}
    for i,(src,opts) in enumerate([
        (ROOT/"examples/files/읽기인계.omni",["--read-file",ROOT/"examples/files/인사.txt"]),
        (ROOT/"examples/files/첫바이트.omni",["--read-file",ROOT/"examples/files/인사.txt"]),
        (SOURCE/"lower/첫조립.omni",["첫목록"]),
        (ROOT/"src/tools/번호보존.omni",[]),
        (PAD,["경기::읽기","--arg","0b00000011","--arg","0"]),
        (ROOT/"examples/tasks/한칸전달.omni",[]),
        (SCORE,["기록충족","--arg","2","--arg","3"]),
    ]):
        dest=w/f"stage{i}.obc"
        single_process([exe,"build",src,dest],w)
        single_process([exe,"go",src,*opts],w)
        single_process([exe,"run",dest,*opts],w)
        checks[src.name]=native_run(exe,src,dest,opts)
        assert checks[src.name][0]==0
    sample=next((ROOT/"examples").glob("01-*.omni"))
    for name in FILES[1:]:
        (exe.parent/name).write_bytes(b"not a program")
    assert checked(exe,"go",sample).stdout.strip()==b"5"
    x=w/"never.obc"
    checked(exe,"build",sample,x,"--using",exe.parent,fail="E_OBC")
    assert not x.exists()
    invalid=w/"오류.omni";invalid.write_bytes(b'1 function main\n1-1 output integer\n1-2 return "x"\n')
    checked(exe,"go",invalid,fail="E_TYPE")
    checked(exe,"go",SCORE,"기록충족","--arg","main()","--arg","2",fail="E_ENTRY_DATA")
    checked(exe,"go",SCORE,"기록충족","--read-file",w/"missing","--arg","2",fail="E_ENTRY")
    checked(exe,"go",SCORE,"기록충족","--arg","1",fail="E_ENTRY")
    checked(exe,"go",SCORE,"--write-text",w/"never.obc",fail="E_ARGUMENT")
    assert not x.exists() and len(list(exe.parent.iterdir()))==5
    # Positive and negative controls for the one-active-process limit.
    single_process([sys.executable,"-c","pass"],w)
    single_process([sys.executable,"-c","import subprocess,sys;subprocess.check_call([sys.executable,'-c','pass'])"],w,success=False)
    return dict(binary=digest(exe),builtins=info,values=checks,blockedChild=True,ignoredNeighbors=4,guards=6)

SUITES=("corpus","links","examples","errors","native","reviews","hardware")
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    for suite in (sys.argv[1:] if len(sys.argv)>1 else (*SUITES,"ordinary")):
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
            result=ordinary(Path(tmp)) if suite=="ordinary" else regress(Path(tmp),suite)
        save(suite,result)
        print("PASS",suite,flush=True)
