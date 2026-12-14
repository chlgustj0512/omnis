"""Check the five-file Windows compiler, without Python in its build path."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import tempfile
import time
from uuid import uuid4

from test_bootstrap_expr import EXE, ROOT, corpus, digest, run, run_examples
from test_bootstrap_calls import links
from test_bootstrap_widths import PAD, hardware, native
from build_expr import FLOW_SOURCE, compile_program, prepare, prepare_binder

STAGE=ROOT/"build/standalone"
FILES=("omnis-build.exe","omnis-local-vm.dll","omnis-generator-vm.dll","generator.obc","contracts.obc")
OUT=ROOT/"output/standalone-build-0.23"


def execute(exe, *args, cwd=None):
    return subprocess.run([exe,*args],env={**os.environ,"PATH":""},cwd=cwd,capture_output=True,timeout=180)


def build(src,dest,*,exe=None,compiler=None,lock=None,libraries=(),rv64=None,circuit=None,kernels=()):
    args=["build",src,dest,*kernels]
    if lock: args.extend(["--lock",lock])
    for lib in libraries: args.extend(["--library",lib])
    if rv64 is not None: args.extend(["--rv64",*([rv64] if rv64 else [])])
    if circuit is not None: args.extend(["--circuit",circuit])
    p=execute(exe or STAGE/FILES[0],*args)
    if p.returncode: raise ValueError(p.stderr.decode().strip())
    return json.loads(p.stdout)


def compatibility(work,out):
    data=corpus(work,None,EXE,build)
    errors={}
    for name,code in data["seedRejectedStandalone"].items():
        answers=[]
        for exe in (EXE,STAGE/FILES[0]):
            dest=work/"invalid.obc"
            p=execute(exe,"build",ROOT/name,dest)
            assert p.returncode and not p.stdout and code.encode() in p.stderr and not dest.exists()
            answers.append((p.returncode,p.stderr))
        assert answers[0]==answers[1],(name,answers)
        errors[name]=answers[0][0]
    data["comparedRejections"]=errors
    return data


def single_process(args,work,*,success=True):
    # Suspend before the first user instruction, then let Windows enforce one
    # active process. The compiler cannot start even an absolute-path helper.
    import win32api, win32con, win32event, win32job, win32process
    job=win32job.CreateJobObject(None,"omnis-build-"+uuid4().hex)
    info=win32job.QueryInformationJobObject(job,win32job.JobObjectExtendedLimitInformation)
    basic=info["BasicLimitInformation"]
    basic["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_ACTIVE_PROCESS | win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    basic["ActiveProcessLimit"]=1
    win32job.SetInformationJobObject(job,win32job.JobObjectExtendedLimitInformation,info)
    proc,thread,_,_=win32process.CreateProcess(str(args[0]),subprocess.list2cmdline(list(map(str,args))),None,None,False,
        win32con.CREATE_SUSPENDED | win32con.CREATE_NO_WINDOW,{**os.environ,"PATH":""},str(work),win32process.STARTUPINFO())
    try:
        win32job.AssignProcessToJobObject(job,proc)
        win32process.ResumeThread(thread)
        assert win32event.WaitForSingleObject(proc,180000)==win32con.WAIT_OBJECT_0
        status=win32process.GetExitCodeProcess(proc)
        assert (status==0)==success,(status,args)
        return status
    finally:
        if win32process.GetExitCodeProcess(proc)==win32con.STILL_ACTIVE:
            win32api.TerminateProcess(proc,1)
        thread.Close(); proc.Close(); job.Close()


def standalone(work,out):
    tools=work/"옮긴 도구"
    tools.mkdir()
    for name in FILES: shutil.copyfile(STAGE/name,tools/name)
    exe=tools/FILES[0]
    assert execute(exe,"--version",cwd=work).stdout.strip()==b"omnis-build/1"
    # A known child launch demonstrates that the process limit really applies here.
    import sys
    child="import subprocess,sys; subprocess.run([sys.executable,'-c','pass'],check=True)"
    single_process([sys.executable,"-c","pass"],work)
    single_process([sys.executable,"-c",child],work,success=False)
    kernels=[]
    history=[]
    for stage in (2,3):
        images=[]
        for name in ("generator","contracts"):
            dest=work/f"{name}-{stage}.obc"
            single_process([exe,"build",STAGE/(name+".omni"),dest,*kernels],work)
            assert dest.read_bytes()==(tools/(name+".obc")).read_bytes()
            images.append(dest)
        history.append([digest(f) for f in images])
        kernels=["--generator",images[0],"--checker",images[1]]
    runs={}
    old=ROOT/"output/bootstrap-widths-0.23"
    for source in (PAD,old/"패드원본.ons",old/"패드후보.ons"):
        for ext,flags in (("obc",[]),("elf",["--rv64"]),("bin",["--rv64"]),("v",["--circuit","가로방향" if "후보" in source.name else "방향읽기"])):
            dest=work/f"{source.stem}.{ext}"
            single_process([exe,"build",source,dest,*flags,*kernels],work)
            # Compare each representation to a seed build of that same input.
            expected=work/(source.stem+"-seed."+ext)
            if ext=="obc":
                run([EXE,"build",source,expected])
                assert execute(exe,"check",dest,cwd=work).returncode==0
                assert execute(exe,"run",dest,cwd=work).stdout.decode().strip()=="성공(-1)"
                name="가로방향" if "후보" in source.name else "방향읽기"
                error=execute(exe,"run",dest,name,"--arg","0b11110010","--arg","5",cwd=work)
                assert error.returncode==0 and error.stdout.decode().strip()=='실패("E_RANGE")'
            else:
                if ext in ("bin","elf"):
                    run([EXE,"build-rv64",source,expected])
                    assert execute(exe,"run-rv64",dest,cwd=work).stdout.decode().strip()=="성공(-1)"
                else:
                    run([EXE,"build-circuit",source,flags[1],expected])
            assert dest.read_bytes()==expected.read_bytes(),(source,ext)
            runs[dest.name]=digest(dest)
    return {"files":{n:digest(tools/n) for n in FILES},"generations":history,"outputs":runs,
            "activeProcessLimit":1,"childLaunchControlRejected":True,"path":"","workingDirectoryOutsideToolFolder":True}


def boundaries(work,out):
    long=work/"경계.omni"
    # The first UTF-8 syllable straddles the decoder's 512-byte boundary.
    token='return "'+'x'*503+'한글'+'q'*550
    assert token.encode().index("한".encode())==511
    long.write_text('1 function main\n1-1 output text\n1-2 '+token+'"\n',encoding="utf8")
    actual=work/"text.obc"; reference=work/"ref.obc"
    build(long,actual); run([EXE,"build",long,reference])
    assert actual.read_bytes()==reference.read_bytes()
    assert execute(STAGE/FILES[0],"run",actual).stdout.decode().strip()==token[8:]
    original=(STAGE/"generator.omni").read_text(encoding="utf8")
    marker="721-7-1-1 바꾸기 대상:expr 값:전파(글자분석::명령완료(state))"
    assert original.count(marker)==1
    variants={
        "reject":(original.replace(marker,'721-7-1-1 반환 실패(글자분석::낱말오류(code:"E_PLAN_CHECK",byteOffset:0,line:1))'),"E_PLAN_CHECK"),
        "effect":(original.replace("721-7 조건 값:hasExpression","721-7 조건 값:hasExpression 그리고 probe()")+
                  "\n722 function probe module:빌드계획\n722-1 output boolean\n722-2 match value:task.start(worker())\n"
                  "722-2-1 case pattern:err(why)\n722-2-1-1 return false\n722-2-2 case pattern:ok(handle)\n"
                  "722-2-2-1 match value:task.wait(handle)\n722-2-2-1-1 case pattern:ok(v)\n722-2-2-1-1-1 return true\n"
                  "722-2-2-1-2 case pattern:err(why)\n722-2-2-1-2-1 return false\n"
                  "723 function worker module:빌드계획\n723-1 output result<integer,text>\n723-2 return ok(1)\n","E_FOLD_EFFECT"),
    }
    errors={}
    for label,(src,code) in variants.items():
        f=work/(label+".omni"); image=f.with_suffix(".obc"); dest=work/(label+"-out.obc")
        f.write_text(src,encoding="utf8"); run([EXE,"build",f,image])
        p=execute(STAGE/FILES[0],"build",PAD,dest,"--generator",image)
        assert p.returncode and code.encode() in p.stderr and not dest.exists(),p.stderr.decode()
        if label=="reject": assert f"{PAD}:5 [1-4]".encode() in p.stderr,p.stderr.decode()
        errors[label]=code
    bad=work/"broken.obc"; bad.write_bytes(b"corrupt")
    for option,image in (("--generator",STAGE/"contracts.obc"),("--checker",STAGE/"generator.obc"),("--generator",bad)):
        p=execute(STAGE/FILES[0],"build",PAD,actual,option,image)
        assert p.returncode and not p.stdout and actual.read_bytes()==reference.read_bytes()
    race=work/"one.obc"
    with ThreadPoolExecutor(max_workers=2) as pool:
        pair=list(pool.map(lambda _:execute(STAGE/FILES[0],"build",PAD,race),range(2)))
    assert sum(p.returncode==0 for p in pair)==1
    assert any(b"E_IO" in p.stderr for p in pair) and race.read_bytes()==(ROOT/"output/bootstrap-widths-0.23/패드방향.obc").read_bytes()
    return {"multibyteBoundary":511,"sourceBytes":len(token.encode())+1,"rejectedGenerators":errors,
            "wrongOrBrokenKernelRejected":3,"concurrentWriters":2,"published":1}


def timings(work,out):
    expr=prepare(work); flow=work/"flow.obc"; run([EXE,"build",FLOW_SOURCE,flow])
    binder=prepare_binder(work,None,EXE,widths=True)
    result={}
    for source in (PAD,STAGE/"contracts.omni"):
        rows={"seed":[],"python":[],"standalone":[]}
        for i in range(5):
            order=list(rows); digests=set()
            for mode in order[i%3:]+order[:i%3]:
                dest=work/f"{source.stem}-{i}-{mode}.obc"
                start=time.perf_counter()
                if mode=="seed": run([EXE,"build",source,dest])
                elif mode=="python": compile_program(source,dest,compiler=expr,flow_compiler=flow,binding_compiler=binder,widths=True)
                else: build(source,dest)
                rows[mode].append(round((time.perf_counter()-start)*1000,2))
                digests.add(digest(dest))
            assert len(digests)==1
        result[source.name]={"samplesMs":rows,"medianMs":{k:statistics.median(v) for k,v in rows.items()}}
    return {"inputs":result,"prepared":True}


def reviewed_edits(work,out):
    import sys
    tool=ROOT/"experiments/ai_view/operator_owners.py"
    original=ROOT/"output/bootstrap-widths-0.23/패드원본.ons"
    known=original.with_name("패드후보.ons")
    candidate=work/known.name
    source_bytes=original.read_bytes()
    def request(package, *options):
        args=[sys.executable,"-X","utf8",tool,package,"--op","reinterpret","--input","bits<4>",
              "--result","signed<4>","--widths",*options]
        result=subprocess.run(args,capture_output=True,timeout=90)
        return result.returncode,json.loads(result.stdout)
    edit=["--rename","가로방향","--out",candidate]
    status,read=request(original)
    assert status==0 and read["status"]=="unique"
    status,missing=request(original,*edit)
    assert status==1 and missing["status"]=="revision-required" and not candidate.exists()
    assert missing["matches"]==read["matches"] and missing["revision"]==read["revision"]
    status,stale=request(known,*edit,"--revision",read["revision"])
    assert status==1 and stale["status"]=="stale" and not candidate.exists()
    status,accepted=request(original,*edit,"--revision",read["revision"])
    assert status==0 and accepted["status"]=="renamed"
    assert original.read_bytes()==source_bytes and candidate.read_bytes()==known.read_bytes()
    artifact=work/"candidate.obc"
    build(candidate,artifact)
    reference=work/"reference.obc"
    run([EXE,"build",known,reference])
    assert artifact.read_bytes()==reference.read_bytes()
    value=execute(STAGE/FILES[0],"run",artifact,"가로방향","--arg","0b11110010","--arg","5")
    assert value.returncode==0 and value.stdout.decode().strip()=='실패("E_RANGE")'
    return {"read":read["status"],"noBase":missing["status"],"wrongBase":stale["status"],
            "matchingBase":accepted["status"],"originalSha256":digest(original),"candidateSha256":digest(candidate),
            "bytecodeSha256":digest(artifact),"checkedFailure":value.stdout.decode().strip()}


def main():
    global STAGE
    parser=argparse.ArgumentParser(description=__doc__)
    suites={"self":standalone,"corpus":compatibility,"errors":boundaries,"time":timings,"reviews":reviewed_edits,
            "hardware":lambda w,o:hardware(w,build,o),"native":lambda w,o:native(w,build,o),
            "links":lambda w,o:links(w,STAGE/"contracts.obc",build,o),"examples":lambda w,o:run_examples(w,None,o,build)}
    parser.add_argument("suite",choices=suites)
    parser.add_argument("--out",type=Path,default=OUT)
    parser.add_argument("--stage",type=Path,default=STAGE,help="시험할 독립 빌드 도구 폴더")
    args=parser.parse_args(); args.out.mkdir(parents=True,exist_ok=True)
    STAGE=args.stage.resolve()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        result=suites[args.suite](Path(d),args.out)
    result["toolSha256"]={name:digest(STAGE/name) for name in FILES}
    (args.out/(args.suite+".json")).write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",args.suite)


if __name__=="__main__":
    main()
