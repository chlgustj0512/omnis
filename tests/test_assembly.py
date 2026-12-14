"""Compare ordered fragments with the previous assembler on identical sources.
Only the tests use Python. A job with no PATH and a child-process ban rebuilds
the assembler and both compiler images starting from the five runtime files.
"""
from test_number_reader import ROOT,STAGE,FILES,TOOL,SEED,STRESS,Path,tempfile,wire,run,digest,json,sys,sha256
from test_standalone_build import single_process
from check_number_history import tools,PROBE
import shutil, subprocess, re, os
from zipfile import ZipFile,ZipInfo,ZIP_DEFLATED

BASE=ROOT/"output/self-assemble-0.23"
OUT=BASE/"release"
OUT.mkdir(exist_ok=True)
PRE=BASE/"previous";PV=PRE/"build/standalone"
LAST=ROOT/"output/number-reader-0.23"
SOURCE=ROOT/"src/bootstrap";HOST=SOURCE/"lower/prepare_stage.ps1"
FIRST="lower/첫조립.omni"
STAGES=[("첫","첫","조립"),("생성기","조립","generator"),("검사기","조립","contracts")]
OUTPUTS=("첫조립.obc","조립.omni","조립.obc","generator.omni","generator.obc","contracts.omni","contracts.obc")
def get(name):return json.loads((OUT/(name+".json")).read_bytes())
def save(name,value):
    path=OUT/(name+".json")
    if path.exists():assert get(name)==value,name
    else:path.write_bytes((json.dumps(value,ensure_ascii=False,indent=2)+"\n").encode())
def check(condition,context):
    if not condition:raise AssertionError(context)
def fold_cmd(tool,program,plan,reducer,inputs,target):
    return [tool,"fold-files",program,plan+"시작",reducer+"누적",reducer+"완료",
            *(arg for path in inputs for arg in ["--read-file",path]),"--write-text",target]
def produce(tool,src,target,isolated=False):
    target.mkdir()
    def command(*args):
        if isolated:single_process([tool,*args],target)
        else:return run(tool,*args)
    first=target/"첫조립.obc"
    command("build",src/FIRST,first)
    plan={};refs={}
    for label,reduce,stem in STAGES:
        binary=first if label=="첫" else target/"조립.obc"
        paths=json.loads(run(tool,"run",binary,label+"목록"))
        assert len(paths)==len(set(paths))=={"첫":3,"생성기":16,"검사기":28}[label]
        if isolated:
            # Also execute the list generation under the same child-process ban.
            command("run",binary,label+"목록")
        sources=[src/p for p in paths]
        assert all(p.resolve().is_relative_to(src.resolve()) and p.suffix==".omni" for p in sources)
        dest=target/(stem+".omni")
        args=fold_cmd(tool,binary,label,reduce,sources,dest)
        receipt=command(*args[1:])
        info=dict(format="omnis-fold-files/1",phase="finish",files=len(paths),
            bytesRead=sum(p.stat().st_size for p in sources),
            chunks=sum(max(1,(p.stat().st_size+511)//512)for p in sources),
            bytesWritten=dest.stat().st_size,sha256=digest(dest))
        if not isolated:assert json.loads(receipt)==info
        plan[label]=dict(inputs=paths,output=info)
        refs.update({k:digest(src/k)for k in paths})
        command("build",dest,target/(stem+".obc"))
    outputs={k:digest(target/k) for k in OUTPUTS}
    assert all(digest(STAGE/k)==outputs[k] for k in OUTPUTS[-4:])
    return dict(plan=plan,source=refs,files=outputs)

def comparison(w,record):
    fresh=w/"현재"
    stage=produce(SEED,SOURCE,fresh)
    assert len(stage["source"])==46
    assert stage==produce(TOOL,SOURCE,w/"독립")
    # Old compiler source cannot know the new members. Use the archived
    # PowerShell source joiner with the same current files and the same seed.
    snap=w/"former"/"src/bootstrap";original=PRE/"src/bootstrap/lower/prepare_stage.ps1"
    for rel in stage["source"]:
        dest=snap/rel;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(SOURCE/rel,dest)
    prev=snap/"lower/prepare_stage.ps1";shutil.copyfile(original,prev)
    def ps(script,out,exe,fail=False):
        out.mkdir(exist_ok=True)
        p=subprocess.run(["pwsh","-NoProfile","-NonInteractive","-File",script,
                          "-Directory",out,"-Seed",exe],capture_output=True,timeout=150)
        assert (p.returncode!=0)==fail,(p.stdout[-350:],p.stderr[-850:])
        assert not any(d.is_dir() for d in out.iterdir())
    old=w/"reference";ps(prev,old,SEED)
    equal={k:digest(old/k) for k in OUTPUTS[-4:]}
    assert equal=={k:stage["files"][k] for k in equal}
    # The actual build wrapper must also work without omnis.exe.
    wrapper=w/"wrapper";ps(HOST,wrapper,TOOL)
    assert equal=={k:digest(wrapper/k) for k in equal}
    example=ROOT/"src/tools/번호보존.omni"
    unit=w/"demo.obc"
    run(TOOL,"build",example,unit)
    def answer(path):return int(run(TOOL,"run",path,"주함수"))
    part=snap/"bind/지역계약.omni"
    before=part.read_bytes()
    part.write_bytes(before+b"\n"+example.read_bytes())
    demo=w/"산술"
    ps(prev,demo,SEED)
    incorrect=answer(demo/"contracts.obc")
    shutil.copyfile(HOST,prev)
    ps(prev,demo,SEED)
    observed=dict(original=answer(unit),former=incorrect,current=answer(demo/"contracts.obc"))
    assert observed==dict(original=-3,former=97,current=-3),observed
    part.write_bytes(before)
    for rel in stage["source"]:
        part=snap/rel
        part.write_bytes(b"\xef\xbb\xbf"+part.read_bytes())
    ps(prev,wrapper,SEED)
    assert equal=={k:digest(wrapper/k) for k in equal}
    (snap/"bind/입력편집.omni").write_bytes(b"1-2 input a type:integer\n")
    ps(prev,wrapper,SEED,True)
    assert equal=={k:digest(wrapper/k) for k in equal}
    for k in OUTPUTS[:3]:
        if record and not (OUT/k).exists():shutil.copyfile(fresh/k,OUT/k)
        assert digest(OUT/k)==stage["files"][k]
    return dict(stage=stage,former=equal,wrapper=equal,failedUpdatePreserved=True,
                bomFiles=len(stage["source"]),arithmetic=observed,previous=digest(original),toolSha256=tools(),seed=digest(SEED))

def generations(w,reference):
    current=STAGE;chain=[]
    for generation in (1,2):
        d=w/str(generation);d.mkdir()
        for k in FILES:shutil.copyfile(current/k,d/k)
        assert {k:digest(d/k) for k in FILES}==tools()
        private=d/"원본"
        for rel in reference["source"]:
            dest=private/rel;dest.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(SOURCE/rel,dest)
        out=d/"outputs"
        assert produce(d/FILES[0],private,out,True)==reference
        for name in FILES[:3]:shutil.copyfile(d/name,out/name)
        current=out
        chain.append({k:digest(out/k) for k in OUTPUTS})
    return dict(generations=chain,activeProcessLimit=1,path="",initial=tools())

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as td:
        work=Path(td);record="--record" in sys.argv
        result=comparison(work,record)
        if record:save("assembly",result)
        assert result==get("assembly")
        print("PASS source comparison",len(result["stage"]["source"]),flush=True)
        iso=generations(work,result["stage"])
        if record:save("generation",iso)
        assert iso==get("generation")
        print("PASS two generations",iso["activeProcessLimit"])
