"""Check budgeted streaming against actual host buffers, scheduler outcomes and the prior seed."""
import argparse
import io
import json
from pathlib import Path
import subprocess
import tempfile
import zipfile

from test_channels import check_trace, fn, match
from test_files import OPEN, entry
from test_file_chunks import ROOT, PROBE, EXAMPLE, artifacts, call, checksum, chunk_reads, inputs, sha

PRIOR=ROOT/"output/file-chunks-0.23"
GET_LENGTH=fn(7,"len0",[("v","option<file.chunk>")],"integer",[
    "대조 값:v\n@-1 경우 패턴:없음\n@-1-1 return 0\n@-2 경우 패턴:있음(b)\n@-2-1 return file.chunk_length(b)"])


def retained(second, keep):
    helper=fn(2,"read2",[("r","file.reader")],"result<option<file.chunk>,file.error>",[
        f"return file.read_chunk(r,{second})"])
    body=fn(1,"body",[("inputFile","file.source")],"result<integer,file.error>",[
        OPEN,"const first value:propagate(file.read_chunk(r,0))","const alias value:first",
        "const other value:propagate(read2(r:r))",
        "return ok("+("len0(v:first)+len0(v:alias)+" if keep else "")+"len0(v:other))"])
    return body+helper+GET_LENGTH+entry("integer")


def cancel_parked_reader():
    worker=fn(2,"next_read",[("r","file.reader")],"result<option<file.chunk>,file.error>",[
        "return file.read_chunk(r,4096)"])
    body=fn(1,"body",[("inputFile","file.source")],"result<integer,file.error>",[
        OPEN,"const first value:propagate(file.read_chunk(r,0))",
        match("task.start(next_read(r:r))",["return ok(-99)"],[
            "loop mode:times count:100\n@-1 const spin value:0","const stopped value:task.cancel(child)",
            match("task.wait(child)",["return ok(len0(v:first))"],["return ok(-12)"],err="reason")],ok="child")])
    return body+worker+GET_LENGTH+entry("integer")


def reject_bad_evidence(rows):
    by_event={row["event"]:i for i,row in enumerate(rows)}
    changes=[("result","chunkPeakBytes",0),("result","chunkLimitBytes",1),("result","chunkParks",0),
             ("result","chunkRefusals",0),("file-read-chunk","reservedBytes",1),("chunk-refused","actor",None),
             ("chunk-park","ticket",False),("chunk-refused","limitBytes",9000)]
    for event,key,value in changes:
        amended=rows.copy()
        n=by_event[event]
        amended[n]={**rows[n],key:value}
        try:
            chunk_reads([json.dumps(row).encode()+b"\n" for row in amended],2)
        except ValueError:
            continue
        raise AssertionError((event,key,value))
    return len(changes)


def relayed(source):
    sample="파일봉투"
    rx=f"channel.receive_end<{sample}>"
    tx=f"channel.send_end<{sample}>"
    relay=fn(6,"relay",[("incoming",rx),("outgoing",tx)],"result<boolean,channel.error>",[
        "var active type:boolean value:true",
        "loop mode:while test:active\n@-1 const frame0 value:propagate(channel.receive(incoming))"
        "\n@-2 const sent value:propagate(channel.send(outgoing,frame0))"
        "\n@-3 대조 값:frame0.내용\n@-3-1 경우 패턴:없음\n@-3-1-1 set target:active value:false"
        "\n@-3-2 경우 패턴:있음(b)\n@-3-2-1 set target:active value:true",
        "return ok(true)"])
    start=match("task.start(검사값계산(수신:rx2),4000000)",['return err("start")'],[
        match("relay(incoming:수신,outgoing:channel.sender(rx2))",["return err(channel.error_code(e))"],[
            match("task.wait(child)",['return err("consumer")'],["return ok(value0)"],ok="value0")],ok="done0")],ok="child")
    middle=fn(7,"middle",[("수신",rx)],"result<integer,text>",[
        match(f"channel.open<{sample}>()",["return err(channel.error_code(e))"],[start],ok="rx2")])
    return source.replace("작업.시작(검사값계산(","작업.시작(middle(")+relay+middle


def trace(exe,path,data,budget):
    args=["trace-tasks",path,"--read-file",data,"--chunk-bytes",str(budget)]
    raw=call(exe,*args)
    rows=list(map(json.loads,raw.splitlines()))
    check_trace(rows)
    assert rows[-1]["chunkPeakBytes"]<=budget
    return raw,rows


def audit(path,data,budget):
    p=subprocess.run([PROBE,"chunk-audit","trace-tasks",path,"--read-file",data,"--chunk-bytes",str(budget)],
                     capture_output=True,check=True,timeout=60)
    memory,kernel=map(json.loads,p.stderr.splitlines())
    rows=list(map(json.loads,p.stdout.splitlines()))
    assert memory["remainingBytes"]==kernel["remaining"]==0
    assert kernel["acquired"]==kernel["closed"]==1
    assert memory["heapReads"]+memory["scratchReads"]==kernel["reads"]
    assert memory["observedPeakBytes"]==rows[-1]["chunkPeakBytes"]<=budget
    return memory,kernel


def counting_stream(source):
    lines=source.splitlines()
    pos=next(i for i,s in enumerate(lines) if s.startswith("3-5-1-2-1-2-1 "))
    end=next(i for i,s in enumerate(lines) if s.startswith("3-6 "))
    lines[pos:end]=["3-5-1-2-1-2-1 바꾸기 대상:검사값 값:검사값 + 파일.조각길이(조각)"]
    fast="\n".join(lines).replace("작업.구역(전달(원본:원본))","작업.구역(전달(원본:원본),4000000)")+"\n"
    return fast


def suite(exe,work,out,large):
    source=EXAMPLE.read_text(encoding="utf8")
    forms=artifacts(exe,work,"stream",source)
    content=inputs(8193)
    data=work/"data.bin"
    data.write_bytes(content)
    h=audit(forms[-1],data,4144)[0]["headerBytes"]
    single=h+4096
    expected=f"성공(성공({checksum(content)}))"
    cases={}
    def record(name,forms,budget,want,selected=2):
        captured,rows=trace(exe,forms[0],data,budget)
        assert rows[-1]["value"]==want,(name,rows[-1],want)
        for form in forms[1:]:
            raw,_=trace(exe,form,data,budget)
            assert raw==captured,(name,form)
        memory,host=audit(forms[-1],data,budget)
        assert memory["observedPeakBytes"]==rows[-1]["chunkPeakBytes"]
        answer=chunk_reads(io.BytesIO(captured),selected,sha(captured))
        assert answer["chunkBudget"]["runLimitBytes"]==budget
        if out and name in ("serial","mixed","refusal","relay","eof-held","cancel"):
            (out/(name+".jsonl")).write_bytes(captured)
        chunks=[r for r in rows if r["event"]=="file-read-chunk"]
        cases[name]={"value":want,"budget":budget,"memory":memory,"reads":host["reads"],
                     "lengths":[r["bytes"] for r in chunks],"parks":rows[-1]["chunkParks"],
                     "refusals":rows[-1]["chunkRefusals"],"dataBytes":answer["readBytes"],
                     "channels":sum(r["event"] in ("channel-open","channel-open-direct") for r in rows)}
        return rows
    for name,budget in (("serial",single),("double",2*single),("mixed",single+h+2),("sliced",h+256)):
        record(name,forms,budget,expected)
    assert cases["serial"]["parks"]>0 and cases["double"]["parks"]==0
    assert cases["serial"]["lengths"]==cases["double"]["lengths"]==[4096,4096,1,0]
    assert cases["mixed"]["lengths"]==[4096,2,4095,0]
    assert cases["sliced"]["lengths"]==[256]*32+[1,0]
    relay=artifacts(exe,work,"relay",relayed(source))
    record("relay",relay,single,expected)
    assert cases["relay"]["channels"]==2 and cases["relay"]["parks"]>0

    keep=artifacts(exe,work,"keep",retained(4096,True))
    record("aliases",keep,2*single,"성공(성공(12288))")
    assert cases["aliases"]["reads"]==2 and cases["aliases"]["memory"]["observedPeakBytes"]==2*single
    denied=record("refusal",keep,single,"성공(실패(실행실패(조각예산부족)))")
    invalid_count=reject_bad_evidence(denied)
    assert cases["refusal"]["parks"]==cases["refusal"]["refusals"]==cases["refusal"]["memory"]["scratchReads"]==1
    stopped=artifacts(exe,work,"cancel-reader",cancel_parked_reader())
    rows=record("cancel-parked",stopped,single,"성공(성공(4096))")
    assert cases["cancel-parked"]["parks"]==1 and not cases["cancel-parked"]["refusals"]
    assert cases["cancel-parked"]["reads"]==1 and any(row["event"]=="cancelled" for row in rows)
    # Two separately opened leases share the run budget. Only the second
    # lease waits; a query for the first must not inherit the run totals.
    pair=fn(1,"body",[("inputFile","file.source")],"result<integer,file.error>",[
        OPEN,"const other value:propagate(file.open_read(inputFile))",
        "const first value:propagate(file.read_chunk(r,0))",
        "const second value:propagate(file.read_chunk(other,4096))",
        "return ok(len0(v:first)+len0(v:second))"])+GET_LENGTH+entry("integer")
    pair_forms=artifacts(exe,work,"two-readers",pair)
    both,events=trace(exe,pair_forms[0],data,single)
    for form in pair_forms[1:]:
        assert trace(exe,form,data,single)[0]==both
    assert events[-1]["value"]=="성공(실패(실행실패(조각예산부족)))"
    tickets=[row["ticket"] for row in events if row["event"]=="file-open"]
    assert len(set(tickets))==len(tickets)==2
    pair_facts=[chunk_reads(io.BytesIO(both),ticket,sha(both)) for ticket in tickets]
    assert [(f["readBytes"],f["chunkBudget"]["ticketParks"],f["chunkBudget"]["ticketRefusals"])
            for f in pair_facts]==[(4096,0,0),(0,1,1)]
    assert all(f["chunkBudget"]["runPeakBytes"]==single for f in pair_facts)
    if out: (out/"two-readers.jsonl").write_bytes(both)
    dead=artifacts(exe,work,"discard",retained(4096,False))
    record("discard",dead,single,"성공(성공(4096))")
    assert cases["discard"]["memory"]["scratchReads"]==0
    end=artifacts(exe,work,"eof",retained(8193,True))
    record("eof-held",end,single,"성공(성공(8192))")
    assert cases["eof-held"]["memory"]["scratchReads"]==1 and not cases["eof-held"]["refusals"]
    data.write_bytes(b"")
    record("zero-eof",forms,0,"성공(성공(0))")
    data.write_bytes(bytes((255,0,1)))
    record("zero-data",forms,0,'성공(실패(실행실패("chunk_budget")))')
    failed=subprocess.run([PROBE,"read","trace-tasks",forms[-1],"--read-file",data,"--chunk-bytes","0"],
                          check=True,capture_output=True,timeout=30)
    fact=chunk_reads(io.BytesIO(failed.stdout),2)
    assert fact["reads"]=={"end":0,"error":1,"data":0} and fact["chunkBudget"]["ticketRefusals"]==0
    assert json.loads(failed.stderr)["reads"]==1
    record("header-only",forms,h,'성공(실패(실행실패("chunk_budget")))')
    record("single-byte",forms,h+1,f"성공(성공({checksum(data.read_bytes())}))")
    assert cases["single-byte"]["lengths"]==[1,1,1,0]
    from test_file_chunks import cancel_source
    cancel=artifacts(exe,work,"cancel",cancel_source())
    rows=record("cancel",cancel,single,"성공(성공(참))")
    assert sum(row["event"]=="channel-recover" for row in rows)==1
    data.write_bytes(content)
    for flag in ("-1","999999999999999999","x"):
        call(exe,"run",forms[-1],"--chunk-bytes",flag,error="E_CHUNK_BUDGET")
    # A single selected bytecode from the previous edition is still executable
    # in both modes. Omitted limits reproduce its original trace exactly.
    old=work/"previous.exe"
    with zipfile.ZipFile(PRIOR/"trial-runtime.zip") as z:
        old.write_bytes(z.read("build/omnis.exe"))
    assert sha(old.read_bytes())==json.loads((PRIOR/"manifest.json").read_bytes())["executable"]
    prior_image=PRIOR/"조각전달.obc"
    old_trace=call(old,"trace-tasks",prior_image,"--read-file",data)
    assert old_trace==call(exe,"trace-tasks",prior_image,"--read-file",data)
    assert trace(exe,prior_image,data,single)[1][-1]["value"]==expected
    # OBC keeps the input basename as debug metadata. Both builds used stream.ons.
    assert forms[1].read_bytes()==(PRIOR/"조각전달.ons").read_bytes()
    assert forms[2].read_bytes()==prior_image.read_bytes()
    extra={}
    if large:
        # The large case measures bounded storage while counting every received
        # byte. Small cases above verify each byte's value and ordering.
        fast=counting_stream(source)
        large_forms=artifacts(exe,work,"large",fast)
        size=16*1024*1024+7
        with data.open("wb") as stream:
            block=bytes(range(256))*4096
            for _ in range(16): stream.write(block)
            stream.write(b"trailer")
        raw,rows=trace(exe,large_forms[-1],data,single)
        assert rows[-1]["value"]==f"성공(성공({size}))"
        memory,host=audit(large_forms[-1],data,single)
        assert host["reads"]==4098 and chunk_reads(io.BytesIO(raw),2)["readBytes"]==size
        extra={"fileBytes":size,"kernelReads":host["reads"],"memory":memory,"result":rows[-1]}
    return {"runtime":sha(exe.read_bytes()),"prior":sha(old.read_bytes()),"headerBytes":h,"cases":cases,"large":extra,
            "invalidEvidenceRejected":invalid_count,"zeroBudgetHostError":fact,"twoReaderFacts":pair_facts}


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/omnis.exe")
    cli.add_argument("--out",type=Path)
    cli.add_argument("--report",type=Path)
    cli.add_argument("--large",action="store_true")
    opts=cli.parse_args()
    if opts.out: opts.out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        result=suite(opts.exe.resolve(),Path(temp),opts.out,opts.large)
    destination=opts.report or (opts.out/"verification.json" if opts.out else None)
    if destination: destination.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("Verified",len(result["cases"]),"budget cases and archive compatibility.")
