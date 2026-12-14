"""Replay multi-revision consumers using the shipped example and previous compiler."""
import argparse
import hashlib
import json
from pathlib import Path
import statistics
import subprocess
import tempfile
import time
import zipfile

from source_fixture import fixed_id, pin

ROOT=Path(__file__).resolve().parents[1]
EXE=ROOT/"build/omnis.exe"
EXAMPLES=ROOT/"examples/upgrades"
PREVIOUS=ROOT/"output/linked-impact-0.23"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def call(exe,*args,status=0):
    proc=subprocess.run([exe,*args],capture_output=True,timeout=45)
    if proc.returncode!=status:
        raise RuntimeError(f"{args[0]} returned {proc.returncode}: {proc.stderr.decode()}")
    return proc


def old_and_new_images(work,old,label,lock,src,pkg):
    hashes=[]; outputs=[]
    for i,exe in enumerate((old,EXE)):
        image=work/(label+str(i)+".obc")
        call(exe,"link",image,lock,src,pkg)
        hashes.append(sha(image.read_bytes()))
        for reader in (old,EXE):
            call(reader,"verify-link",image,lock,src,pkg)
            outputs.append(call(reader,"run",image).stdout.decode().strip())
    assert len(set(hashes))==len(set(outputs))==1
    return {"same_image_sha256":hashes[0],"result":outputs[0],"cross_checks":len(outputs)}


def score(work,old):
    field=fixed_id("omnis-upgrade-score-example/1/1-1")
    v1,v2,candidate=(EXAMPLES/n for n in ("v1.ons","v2.ons","후보.ons"))
    a,b=(EXAMPLES/(n+".lock") for n in ("전광판","안내판"))
    one,two=(EXAMPLES/(n+".omni") for n in ("전광판","안내판"))
    result=json.loads(call(EXE,"review-upgrade",candidate,field,"--consumer","전광판",a,one,v1,
                           "--consumer","안내판",b,two,v2,status=1).stdout)
    broken,ok=result["consumers"]
    assert broken["status"]=="candidate-error" and broken["diagnostic"]["code"]=="E_TYPE"
    assert ok["status"]=="checked" and ok["before"]==ok["after"]
    checks={}
    for n,src,lib,base,alias,row in (("board",one,v1,a,"리그",broken),("notice",two,v2,b,"기록실",ok)):
        checks[n+"-before"]=old_and_new_images(work,old,n+"-before",base,src,lib)
        lock=work/(n+".lock")
        call(EXE,"lock",lock,candidate,"경기",alias)
        assert sha(lock.read_bytes())==row["candidateLockSha256"]
        if row["status"]=="checked":
            checks[n+"-after"]=old_and_new_images(work,old,n+"-after",lock,src,candidate)
        else:
            for exe in (old,EXE):
                bad=work/"bad.obc"
                error=call(exe,"link",bad,lock,src,candidate,status=2)
                assert b" E_TYPE:" in error.stderr and not bad.exists()
            checks[n+"-after"]={"rejected_by_both":"E_TYPE"}
    assert checks["board-before"]["result"]=="7" and checks["notice-after"]["result"]=="합격"
    # Keep the report portable without losing its specific diagnostic location.
    broken["diagnostic"]["file"]=Path(broken["diagnostic"]["file"]).name
    return {"report":result,"independent_builds":checks}


def names_and_scale(work,old):
    def function(i,name,body):
        return f"{i} function {name} module:M visibility:public\n{i}-1 output integer\n{i}-2 return {body}\n"
    packages=[]
    for i,labels in enumerate((("가","나"),("나","가"))):
        code=function(1,labels[0],10)+function(2,labels[1],20)
        code+="".join(function(n,f"f{n}",n) for n in range(3,98))
        src=work/f"lib{i}.omni"
        src.write_bytes(pin(code,"upgrade-97",1,True).encode())
        pkg=work/f"lib{i}.ons"; call(EXE,"pack",pkg,src); packages.append(pkg)
    first,next_pkg=packages
    old_lock,new_lock=work/"old.lock",work/"new.lock"
    call(EXE,"lock",old_lock,first,"M","경기")
    call(EXE,"lock",new_lock,next_pkg,"M","경기")
    src=work/"original.omni"
    src.write_bytes(b'\xef\xbb\xbf'+pin("1 function main\n1-1 output integer\n1-2 return 경기::가()*100+경기::나()\n",
                                        "upgrade-raw-consumer",1,True).encode())
    bound=work/"bound.omni"; call(EXE,"bind",bound,old_lock,src,first)
    focus=fixed_id("upgrade-97/1/1")
    observations={}
    for label,source in (("raw",src),("bound",bound)):
        for stage,lock,lib in (("before",old_lock,first),("after",new_lock,next_pkg)):
            observations[label+"-"+stage]=old_and_new_images(work,old,label+stage,lock,source,lib)
    assert [v["result"] for v in observations.values()]==["1020","2010","1020","1020"]
    group=["--consumer","원문",old_lock,src,first,"--consumer","고정",old_lock,bound,first]
    reports=json.loads(call(EXE,"review-upgrade",next_pkg,focus,*group,status=1).stdout)
    raw,pinned=reports["consumers"]
    assert raw["status"]=="reference-changed" and len(raw["changedReferences"])==2 and pinned["status"]=="checked"
    timings={}
    for n in (1,8,32):
        args=[]
        for i in range(n):
            args.extend(("--consumer",str(i),old_lock,bound,first))
        samples=[]
        for _ in range(3):
            start=time.perf_counter_ns()
            data=call(EXE,"review-upgrade",next_pkg,focus,*args).stdout
            samples.append((time.perf_counter_ns()-start)/1e6)
            multi=json.loads(data)
            assert len(multi["consumers"])==n and not multi["needsReview"]
            for i,row in enumerate(multi["consumers"]):
                assert row=={**pinned,"label":str(i)}
        timings[str(n)]={"wall_ms":samples,"median_ms":statistics.median(samples),"stdout_bytes":len(data)}
    return {"report":reports,"independent_builds":observations,"library_functions":97,"repeated_consumer_times":timings}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    out=parser.parse_args().out
    out.mkdir(parents=True,exist_ok=True)
    fingerprints={p.name:sha(p.read_bytes()) for p in EXAMPLES.iterdir() if p.is_file()}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        work=Path(tmp)
        with zipfile.ZipFile(PREVIOUS/"trial-runtime.zip") as z:
            old=work/"previous.exe"; old.write_bytes(z.read("build/omnis.exe"))
        assert sha(old.read_bytes())==json.loads((PREVIOUS/"config.json").read_bytes())["exe_sha256"]
        evidence={"executable":sha(EXE.read_bytes()),"previous_executable":sha(old.read_bytes()),
                  "score":score(work,old),"same_name":names_and_scale(work,old),"inputs":fingerprints}
    assert fingerprints=={p.name:sha(p.read_bytes()) for p in EXAMPLES.iterdir() if p.is_file()}
    (out/"verification.json").write_text(json.dumps(evidence,ensure_ascii=False,indent=2),encoding="utf8")
    print("Public type, swapped names, old/new bytecode and repeated groups verified.")


if __name__=="__main__":
    main()
