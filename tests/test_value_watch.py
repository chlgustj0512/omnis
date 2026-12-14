"""Exercise dynamic reaching writes on source, stored packages and archived bytecode."""
import argparse
import io
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

from test_file_sites import ROOT,call,forms,repair,sha
from test_files import fn,entry,OPEN
from test_chunk_budget import retained
from source_fixture import fixed_id
from value_history import history

PRIOR=ROOT/"output/value-flow-0.23"
EXAMPLE=ROOT/"examples/files/규격별표식.omni"
FILES=["--read-file",ROOT/"examples/files/인사.txt"]
BEFORE="성공(성공([없음, 있음(79), 없음]))"
AFTER="성공(성공([있음(83), 있음(79), 있음(83)]))"


def suite(exe,work,out):
    prior=work/"prior.exe"
    with zipfile.ZipFile(PRIOR/"trial-runtime.zip") as z: prior.write_bytes(z.read("build/omnis.exe"))
    assert sha(prior.read_bytes())==json.loads((PRIOR/"manifest.json").read_bytes())["executable"]
    cases={}
    errors=[]
    def uid(name,source_path): return fixed_id(f"{name}/0/{source_path}")
    def run(name,source,binding,opts=(),want=None):
        raw,pkg,image=forms(exe,work,name,source)
        old=work/(name+"-prior.obc")
        call(prior,"build",pkg,old)
        assert old.read_bytes()==image.read_bytes()
        old_pkg=work/(name+"-prior.ons")
        call(prior,"pack",old_pkg,raw)
        assert pkg.read_bytes()==old_pkg.read_bytes()
        data=[]
        selector=uid(name,binding)
        for file in (raw,pkg,old):
            value=call(prior,"run",file,*opts).decode().strip()
            assert call(exe,"run",file,*opts).decode().strip()==value and (want is None or value==want)
            # Earlier trace modes retain their byte-level public contract.
            for mode in ("trace-files","trace-tasks","trace-waits"):
                assert call(exe,mode,file,*opts)==call(prior,mode,file,*opts)
            select=["--slot",header["functionId"],str(header["slot"])] if file==old else [selector]
            capture=call(exe,"trace-value",file,*select,*opts)
            header,*events=map(json.loads,capture.splitlines())
            assert header["artifactSha256"]==sha(file.read_bytes()) and events[-1]["value"]==value
            history(io.BytesIO(capture))
            # Paths may be repacked. Source UUIDs carry identity across all three forms.
            lookup={e["site"]:e.get("id") for e in events if e["event"]=="site"}
            stable=[{**{k:v for k,v in e.items() if k not in ("site","pc")} ,
                     **({"sourceId":lookup[e["site"]]} if "site" in e else {})}
                    for e in events if e["event"]!="site"]
            if file!=raw: assert data[0]==stable,(name,file)
            data.append(stable)
            if file==pkg:
                captured=capture
                report=events[-1]
        cases[name]={"value":value,"reads":report["valueReads"],"writes":report["valueWrites"],
                     "fileObservations":report["fileObservations"],"programRevision":json.loads(pkg.read_bytes())["revision"]}
        if out and name=="branch":
            (out/"branch.ons").write_bytes(pkg.read_bytes())
            (out/"branch.obc").write_bytes(old.read_bytes())
            (out/"branch.watch.jsonl").write_bytes(captured)
            (out/"branch.files.jsonl").write_bytes(call(exe,"trace-files",pkg,*opts))
        return pkg,captured
    def reject(label,op):
        try: op()
        except ValueError as e: errors.append({"case":label,"reason":str(e)}); return
        raise AssertionError(label)
    def get(raw,**query): return history(io.BytesIO(raw),**query)
    def at(raw,n,**query): return get(raw,occurrence=n,**query)["selected"]

    source=EXAMPLE.read_text(encoding="utf8")
    pkg,trace=run("branch",source,"1-4",FILES,BEFORE)
    site=uid("branch","1-6-2")
    false,true="1-6-1-2-1","1-6-1-1-1"
    for i,(writer,offset,state) in enumerate(((false,8,"end"),(true,0,"data"),(false,8,"end")),1):
        event=at(trace,i,at=site,file_state="all")
        assert event["writer"]["id"]==uid("branch",writer) and event["file"]["state"]==state and event["file"]["offset"]==offset
    eofs=get(trace,at=site,file_state="end",grant=1)
    assert eofs["matched"]==2 and len(eofs["groups"])==1
    original=work/"orig.jsonl"
    original.write_bytes(call(exe,"trace-files",pkg,*FILES))
    candidate=work/"repaired.ons"
    receipt=repair(original,pkg,candidate,1,4,AFTER,FILES,from_write=True,exe=exe)
    assert receipt["editedStatement"]==uid("branch",false) and receipt["watchSha256"]==sha(trace)
    assert call(prior,"run",candidate,*FILES).decode().strip()==AFTER
    cases["branch"]["edit"]=receipt
    if out:
        (out/"branch-edited.ons").write_bytes(candidate.read_bytes())
        (out/"branch-ends.json").write_text(json.dumps(eofs,ensure_ascii=False,indent=2),encoding="utf8")
    never=work/"unpublished.ons"
    reject("wrong expected result",lambda:repair(original,pkg,never,1,4,BEFORE,FILES,from_write=True,exe=exe))
    reject("out-of-range occurrence",lambda:get(trace,at=site,occurrence=4))
    reject("changed capture",lambda:get(trace,digest="0"*64))
    reject("incomplete capture",lambda:history(trace.splitlines(keepends=True)[:-1]))
    for label,args in (("nonbinding",["trace-value",pkg,uid("branch","1-2")]),
                       ("missing input selector",["trace-value",pkg]),
                       ("unknown slot",["trace-value",pkg,"--slot",uid("branch","1"),"256"]),
                       ("negative slot",["trace-value",pkg,"--slot",uid("branch","1"),"-1"]),
                       ("bytecode without slot",["trace-value",work/"branch.obc",site])):
        error="사용법" if label=="missing input selector" else "E_VIEW"
        if label=="missing input selector":
            assert subprocess.run([exe,*args],capture_output=True,timeout=15).returncode==2
        else: call(exe,*args,error=error)
        errors.append({"case":label,"reason":error})
    events=list(map(json.loads,trace.splitlines()))
    def corrupted(kind,key,value):
        arr=[dict(e) for e in events]
        next(e for e in arr if e["event"]==kind)[key]=value
        return history([json.dumps(e).encode()+b"\n" for e in arr])
    for kind,key,val in (("result","valueWrites",0),("file-read","pc",999),("enter","depth",3),("read","actor",9),("write","site",999)):
        reject(f"{kind}/{key}",lambda:corrupted(kind,key,val))
    twins=source.replace("대상:위치 값:0","대상:위치 값:8")
    p,raw=run("equal-writes",twins,"1-4",FILES,"성공(성공([없음, 없음, 없음]))")
    groups=get(raw,file_state="end")["groups"]
    assert {g["first"]["writer"]["id"] for g in groups}=={uid("equal-writes",x) for x in (true,false)}
    original.write_bytes(call(exe,"trace-files",p,*FILES))
    reject("different writers with same value",lambda:repair(original,p,never,1,4,AFTER,FILES,from_write=True,exe=exe))
    p,raw=run("expression",source.replace("읽기표,위치","읽기표,위치+0"),"1-4",FILES,BEFORE)
    assert get(raw)["matched"]==3 and get(raw,file_state="all")["matched"]==0
    original.write_bytes(call(exe,"trace-files",p,*FILES))
    reject("derived offset",lambda:repair(original,p,never,1,4,AFTER,FILES,from_write=True,exe=exe))
    early=fn(1,"body",[("inputFile","file.source")],"result<integer,file.error>",[OPEN,"const pos value:8",
             "loop mode:times count:2\n@-1 const mark value:propagate(file.byte_at(r,pos))"
             "\n@-2 match mark\n@-2-1 case pattern:있음(b)\n@-2-1-1 break\n@-2-2 case pattern:없음\n@-2-2-1 continue","return ok(7)"])+entry("integer")
    p,raw=run("truncated-reads",early,"1-4",FILES,"성공(성공(7))")
    assert get(raw,file_state="end")["matched"]==2
    original.write_bytes(call(exe,"trace-files",p,*FILES))
    reject("one of two reads silently disappeared",lambda:repair(original,p,never,1,4,"성공(성공(7))",FILES,from_write=True,exe=exe))
    assert "순서 또는 횟수" in errors[-1]["reason"]
    rec=fn(1,"sumN",[("n","integer")],"integer",["var v type:integer value:n",
        "if value:n=0\n@-1 then\n@-1-1 return v\n@-2 else\n@-2-1 set target:v value:n+10\n@-2-2 return sumN(n:n-1)+v"])
    rec+=fn(2,"main",[],"integer",["return sumN(n:3)+sumN(n:1)"])
    _,raw=run("recursive",rec,"1-3",want="47")
    seq=[at(raw,k) for k in range(1,7)]
    assert [s["depth"] for s in seq]==[5,4,3,2,3,2]
    assert len({s["enterLine"] for s in seq})==6
    assert [s["writer"]["id"] for s in seq]==[uid("recursive","1-3" if k in (0,4) else "1-4-2-1") for k in range(6)]
    _,raw=run("parameters",rec,"1-1",want="47")
    assert all(g["first"]["writer"]["role"]=="argument" for g in get(raw)["groups"])
    _,raw=run("external-input",source,"2-1",FILES,BEFORE)
    assert at(raw,1)["writer"]["role"]=="entry"
    src=fn(1,"getPos",[("r","file.reader"),("offset","integer")],"result<option<integer>,file.error>",
           ["return file.byte_at(r,offset)"])+fn(2,"body",[("inputFile","file.source")],"result<option<integer>,file.error>",
           [OPEN,"return getPos(offset:8,r:r)"])+entry()
    p,raw=run("call-offset",src,"1-2",FILES,"성공(성공(없음))")
    arg=at(raw,1,file_state="end")["writer"]
    assert arg["role"]=="argument" and arg["id"]==uid("call-offset","2-4")
    original.write_bytes(call(exe,"trace-files",p,*FILES))
    reject("call scope needs choice",lambda:repair(original,p,never,1,4,"성공(성공(있음(83)))",FILES,from_write=True,exe=exe))
    src=fn(1,"body",[],"result<integer,text>",["var pos type:integer value:8","const failed type:result<integer,text> value:err(\"x\")",
           "set target:pos value:propagate(failed)","return ok(pos)"])+fn(2,"main",[],"result<integer,text>",["return body()"])
    _,raw=run("assignment-failed",src,"1-2",want='실패("x")')
    assert get(raw)["matched"]==0 and cases["assignment-failed"]["writes"]==1
    dinner=(ROOT/"examples/tasks/저녁준비.omni").read_text(encoding="utf8")
    _,raw=run("parallel",dinner,"1-3")
    all_reads=[at(raw,k) for k in range(1,get(raw)["matched"]+1)]
    assert len({e["actor"] for e in all_reads})==2 and set(e["depth"] for e in all_reads)=={1}
    for e in all_reads:
        lines=raw.splitlines()
        assert json.loads(lines[e["writer"]["eventLine"]-1])["actor"]==e["actor"]
    cleanup=(ROOT/"examples/tasks/정리순서.omni").read_text(encoding="utf8")
    _,raw=run("cleanup",cleanup,"1-1")
    assert [at(raw,k)["writer"]["id"] for k in (1,2)]==[uid("cleanup","2-3"),uid("cleanup","2-2")]
    cancel=(ROOT/"examples/tasks/화면닫기.omni").read_text(encoding="utf8")
    _,raw=run("cancel",cancel,"1-3")
    assert b'"actor-end"' in raw
    for name,binding,role in (("element","1-3","element"),("pattern","1-4-1","write")):
        src=fn(1,"main",[],"integer",["var acc type:integer value:0",
            "loop mode:each name:x items:[2,3]\n@-1 set target:acc value:acc+x",
            "match some(acc)\n@-1 case pattern:있음(item)\n@-1-1 return item\n@-2 case pattern:없음\n@-2-1 return 0"])
        _,raw=run(name,src,binding,want="5")
        assert at(raw,1)["writer"]["role"]==role and at(raw,1)["writer"]["id"]==uid(name,binding)
    _,raw=run("not-called",fn(1,"never",[],"integer",["const pos value:8","return pos"])+fn(2,"main",[],"integer",["return 1"]),"1-2",want="1")
    assert get(raw)["matched"]==0
    # A parked chunk reuses the already-evaluated operand on retry.
    large=work/"large.bin"; large.write_bytes(bytes(8192))
    chunk=retained(4096,True).replace("return file.read_chunk(r,4096)","const pos value:4096\n2-4 return file.read_chunk(r,pos)")
    _,raw=run("parked-chunk",chunk,"2-3",["--read-file",large,"--chunk-bytes","4144"])
    park=at(raw,1,file_state="park"); refusal=at(raw,1,file_state="error")
    assert park["read"]==refusal["read"] and refusal["file"]["code"]=="chunk_budget"
    assert not never.exists()
    return {"runtime":sha(exe.read_bytes()),"previous":sha(prior.read_bytes()),"cases":cases,"rejected":errors}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/omnis.exe")
    p.add_argument("--out",type=Path)
    p.add_argument("--report",type=Path)
    a=p.parse_args()
    if a.out: a.out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d: report=suite(a.exe.resolve(),Path(d),a.out)
    dest=a.report or (a.out/"verification.json" if a.out else None)
    if dest: dest.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf8")
    print(f'Verified {len(report["cases"])} watch programs and {len(report["rejected"])} rejected requests.')
