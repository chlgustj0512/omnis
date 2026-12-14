"""Follow unknown file observations to source statements and verify one guarded edit."""
import argparse
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

from source_fixture import pin, fixed_id
from test_file_chunks import ROOT, PROBE, call, sha
from test_chunk_budget import retained, cancel_parked_reader
from test_files import BYTE, ERROR, OPEN, RBYTE, READER, SOURCE, entry, fn
from file_sites import select_reads
from repair_file_offset import repair

EXAMPLE=ROOT/"examples/files/두파일표식.omni"
PRIOR=ROOT/"output/chunk-budget-0.23"


def forms(exe, work, name, source):
    paths=[work/(name+ext) for ext in (".omni",".ons",".obc")]
    paths[0].write_text(pin(source,name,0,True),encoding="utf8")
    call(exe,"pack",paths[1],paths[0])
    call(exe,"build",paths[1],paths[2])
    return paths


def stale_program():
    pick=fn(1,"pick",[("inputFile",SOURCE)],f"result<{READER},{ERROR}>",["return file.open_read(inputFile)"])
    again=fn(2,"again",[("inputFile",SOURCE),("old",READER)],RBYTE,[OPEN,"return file.byte_at(old,0)"])
    inputs=[("left",SOURCE),("right",SOURCE)]
    main=fn(9,"main",inputs,f"result<result<{BYTE},task_reason<{ERROR}>>,task.start_error>",[
        "const g value:propagate(task.scope(pick(inputFile:left)))",
        "대조 값:task.wait(g)\n@-1 경우 패턴:실패(why)\n@-1-1 return ok(err(why))"
        "\n@-2 경우 패턴:성공(old)\n@-2-1 const h value:propagate(task.scope(again(inputFile:right,old:old)))"
        "\n@-2-2 return ok(task.wait(h))"])
    return pick+again+main


def suite(exe,work,out):
    old=work/"old.exe"
    with zipfile.ZipFile(PRIOR/"trial-runtime.zip") as archive:
        old.write_bytes(archive.read("build/omnis.exe"))
    assert sha(old.read_bytes())==json.loads((PRIOR/"manifest.json").read_bytes())["executable"]
    left,right=work/"본문.bin",work/"색인.bin"
    left.write_bytes(b"abcdefghA")
    right.write_bytes(b"I")
    options=["--read-file",left,"--read-file",right]
    source=EXAMPLE.read_text(encoding="utf8")
    evidence={}
    def record(name,text,args):
        artifacts=forms(exe,work,name,text)
        baseline=None
        for path in artifacts:
            raw=call(exe,"trace-files",path,*args)
            capture=list(map(json.loads,raw.splitlines()))
            packet=select_reads(io.BytesIO(raw),"all")
            assert packet["artifactSha256"]==sha(path.read_bytes())
            assert ("packageRevision" in packet)==(path==artifacts[1])
            v=capture[-1].copy()
            del v["fileObservations"]
            legacy=call(old,"trace-tasks",path,*args)
            assert json.loads(legacy.splitlines()[-1])==v and legacy==call(exe,"trace-tasks",path,*args)
            assert call(exe,"trace-waits",path,*args)==call(old,"trace-waits",path,*args)
            observed=[(r["statement"]["id"],r.get("grant"),r.get("ticket"),r["operation"],r["state"],r["count"],
                       r.get("code"),r.get("firstOffset")) for r in packet["matches"]]
            if baseline is None: baseline=observed
            assert observed==baseline
            if path==artifacts[1]:
                capture_path=work/(name+".jsonl")
                capture_path.write_bytes(raw)
                evidence[name]={"matches":observed,"result":v["value"]}
                if out and name in ("marker","refusal","stale","ambiguous","repeated","medium","marker-first"):
                    (out/(name+".jsonl")).write_bytes(raw)
                    (out/(name+".ons")).write_bytes(path.read_bytes())
        return artifacts[1],capture_path
    pkg,cap=record("marker",source,options)
    result="성공(성공([있음(65), 있음(73)]))"
    dest=work/"수정후.ons"
    receipt=repair(cap,pkg,dest,None,0,result,options,exe=exe)
    assert receipt["statement"]==fixed_id("marker/0/1-7") and receipt["grant"]==2
    assert call(exe,"run",dest,*options).decode().strip()==result
    assert repair(cap,pkg,dest,2,0,result,options,exe=exe)==receipt
    if out:
        (out/"두파일표식-수정후.ons").write_bytes(dest.read_bytes())
        for p in (left,right): (out/p.name).write_bytes(p.read_bytes())
    orig=cap.read_bytes()
    rejected=[]
    def reject(label,action):
        try:
            action()
        except ValueError:
            rejected.append(label)
            return
        raise AssertionError(label)
    unopened=work/"unpublished.ons"
    reject("wrong result",lambda:repair(cap,pkg,unopened,2,0,"wrong",options,exe=exe))
    reject("wrong capture",lambda:repair(cap,pkg,unopened,2,0,result,options,digest="0"*64,exe=exe))
    reject("other revision",lambda:repair(cap,dest,unopened,2,0,result,options,exe=exe))
    reject("different input order",lambda:repair(cap,pkg,unopened,2,0,result,["--read-file",right,"--read-file",left],exe=exe))
    reject("source overwrite",lambda:repair(cap,pkg,pkg,2,0,result,options,exe=exe))
    reject("wrong proposed statement",lambda:repair(cap,pkg,unopened,None,0,result,options,statement="1-6",exe=exe))
    taken=work/"occupied.ons"
    taken.write_bytes(b"occupied")
    reject("existing candidate",lambda:repair(cap,pkg,taken,2,0,result,options,exe=exe))
    assert taken.read_bytes()==b"occupied"
    record("marker-first",source,["--read-file",right,"--read-file",left])
    ap,ac=record("ambiguous",source,["--read-file",right,"--read-file",right])
    reject("two inputs reached end",lambda:repair(ac,ap,unopened,None,0,result,options,exe=exe))
    chosen_output="성공(성공([없음, 있음(73)]))"
    chosen=repair(ac,ap,work/"chosen.ons",2,0,chosen_output,["--read-file",right,"--read-file",right],exe=exe)
    assert chosen["statement"]==fixed_id("ambiguous/0/1-7") and chosen["verifiedOutput"]==chosen_output
    reject("no EOF on selected input",lambda:repair(cap,pkg,unopened,1,0,result,options,exe=exe))
    shared=source.replace("파일.바이트읽기(본문표,8)","표식(표:본문표)").replace("파일.바이트읽기(색인표,8)","표식(표:색인표)")
    shared+=fn(3,"표식",[("표",READER)],RBYTE,["return file.byte_at(표,8)"])
    sp,sc=record("shared",shared,options)
    reject("shared with another input",lambda:repair(sc,sp,unopened,2,0,result,options,exe=exe))
    computed=source.replace("파일.바이트읽기(색인표,8)","파일.바이트읽기(색인표,4+4)")
    cp,cc=record("computed",computed,options)
    reject("computed offset",lambda:repair(cc,cp,unopened,2,0,result,options,exe=exe))
    assert not unopened.exists() and orig==cap.read_bytes()
    single=["--read-file",left]
    # A single source row can execute two different read instructions.
    nested=fn(1,"body",[("inputFile",SOURCE)],"result<list<option<integer>>,file.error>",[
        OPEN,"return ok([propagate(file.byte_at(r,10)),propagate(file.byte_at(r,20))])"])+entry("list<option<integer>>")
    many,mc=record("two-pcs",nested,single)
    hits=select_reads(mc.read_bytes().splitlines(keepends=True),"end")["matches"]
    assert len(hits)==2 and hits[0]["statement"]==hits[1]["statement"] and hits[0]["pc"]!=hits[1]["pc"]
    reject("multiple instructions in statement",lambda:repair(mc,many,unopened,1,0,"wrong",single,exe=exe))
    chunk=fn(1,"body",[("inputFile",SOURCE)],"result<integer,file.error>",[
        OPEN,"const item value:propagate(file.read_chunk(r,20))",
        "대조 값:item\n@-1 경우 패턴:없음\n@-1-1 return ok(0)\n@-2 경우 패턴:있음(b)\n@-2-1 return ok(file.chunk_length(b))"])+entry("integer")
    chunks,ck=record("chunk-edit",chunk,single)
    assert repair(ck,chunks,work/"chunk-fixed.ons",None,0,"성공(성공(9))",single,exe=exe)["old"]==20
    handoff=(ROOT/"examples/files/읽기인계.omni").read_text(encoding="utf8")
    record("handoff",handoff,single)
    assert evidence["handoff"]["matches"][0][1]==1
    repeated=fn(1,"body",[("inputFile",SOURCE)],RBYTE,[OPEN,
        "loop mode:times count:96\n@-1 const b value:propagate(file.byte_at(r,0))","return file.byte_at(r,9)"])+entry()
    record("repeated",repeated,single)
    record("medium",repeated.replace("count:96","count:16"),single)
    assert [m[5] for m in evidence["repeated"]["matches"]]==[96,1]
    _,st=record("stale",stale_program(),options)
    assert select_reads(st.read_bytes().splitlines(keepends=True),"error",grant=2)["matches"]==[]
    assert evidence["stale"]["matches"][0][1:3]==(None,None) and evidence["stale"]["matches"][0][6]=="expired"
    for name,offset in (("negative","-1"),("overflow","9223372036854775808")):
        record(name,fn(1,"body",[("inputFile",SOURCE)],RBYTE,[OPEN,f"return file.byte_at(r,{offset})"])+entry(),single)
        assert evidence[name]["matches"][0][6:]==("offset_range",None)
    left.write_bytes(b"X"*8193)
    _,ref=record("refusal",retained(4096,True),single+["--chunk-bytes","4144"])
    record("cancel-parked",cancel_parked_reader(),single+["--chunk-bytes","4144"])
    assert [m[4] for m in evidence["refusal"]["matches"]]==["data","park","error"]
    assert [m[4] for m in evidence["cancel-parked"]["matches"]]==["data","park"]
    fault=subprocess.run([PROBE,"read","trace-files",pkg,*options],capture_output=True,check=True)
    err=select_reads(io.BytesIO(fault.stdout),"error",code="read_failed")["matches"]
    assert len(err)==1 and err[0]["osCode"]>0 and json.loads(fault.stderr)["reads"]==1
    libsrc,lib,lock,consumer,image=[work/name for name in ("lib.omni","lib.ons","files.lock","main.omni","linked.obc")]
    libsrc.write_text(pin("1 function read0 module:M visibility:public\n1-1 input r type:file.reader\n"
                          "1-2 output result<option<integer>,file.error>\n1-3 return file.byte_at(r,0)\n",
                          "file-lib",0,True),encoding="utf8")
    consumer.write_text(fn(1,"body",[("inputFile",SOURCE)],RBYTE,[OPEN,"return A::read0(r:r)"])+entry(),encoding="utf8")
    call(exe,"pack",lib,libsrc)
    call(exe,"lock",lock,lib,"M","A")
    call(exe,"link",image,lock,consumer,lib)
    linked=select_reads(io.BytesIO(call(exe,"trace-files",image,*single)),"data")
    origin=linked["matches"][0]["statement"]
    assert origin["unit"]==1 and origin["id"]==fixed_id("file-lib/0/1-3")
    assert "packageRevision" not in linked
    loose=select_reads(io.BytesIO(call(exe,"trace-files",EXAMPLE,*options)),"all")
    assert "packageRevision" not in loose and all("id" not in r["statement"] for r in loose["matches"])
    malformed=list(map(json.loads,ref.read_bytes().splitlines()))
    def broken(event,change):
        rows=malformed.copy()
        i=next(i for i,r in enumerate(rows) if all(r.get(k)==v for k,v in event.items()))
        rows[i]={**rows[i],**change}
        select_reads([json.dumps(r).encode()+b"\n" for r in rows],"all")
    for label,select,change in [
        ("lost count",{"event":"result"},{"fileObservations":0}),("lost pressure",{"event":"result"},{"chunkParks":0}),
        ("unknown statement",{"state":"park"},{"site":99999}),("fake bytes",{"state":"park"},{"bytes":1}),
        ("missing grant",{"state":"data"},{"grant":False}),("reassigned lease",{"state":"park"},{"grant":2}),
        ("expired with live ticket",{"state":"error"},{"code":"expired"}),("invalid digest",{"event":"capture"},{"artifactSha256":"x"})]:
        reject(label,lambda:broken(select,change))
    return {"executable":sha(exe.read_bytes()),"previous":sha(old.read_bytes()),"cases":evidence,
            "repair":receipt,"userSelectedRepair":chosen,"rejected":rejected,"osReadError":err[0],"linkedOrigin":origin}


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/omnis.exe")
    cli.add_argument("--out",type=Path)
    cli.add_argument("--report",type=Path)
    args=cli.parse_args()
    if args.out: args.out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        report=suite(args.exe.resolve(),Path(folder),args.out)
    destination=args.report or (args.out/"verification.json" if args.out else None)
    if destination: destination.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf8")
    print(f'Verified {len(report["cases"])} programs, three formats, {len(report["rejected"])} rejections and an end-to-end repair.')
