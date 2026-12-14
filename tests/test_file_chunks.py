"""Exercise real positional reads, end envelopes, cancellation and archive compatibility."""
import argparse
import hashlib
import io
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

from source_fixture import pin
from test_channels import ROOT, call, check_trace, fn, match
from test_files import OPEN, entry

sys.path.insert(0, str(ROOT / "experiments/ai_view"))
from file_lifetime import chunk_reads, lifetime

EXAMPLE = ROOT / "examples/files/조각전달.omni"
PRIOR = ROOT / "output/channel-records-0.23"
PROBE = ROOT / "build/omnis-file-probe.exe"
LIMIT = 4096


def sha(data):
    return hashlib.sha256(data).hexdigest()


def checksum(data):
    result = 0
    for byte in data:
        result = (result * 31 + byte) % 65521
    return result


def inputs(size):
    return bytes((i * 47) % 256 for i in range(size))


def artifacts(exe, work, name, source):
    raw, pkg, image = (work / (name + ext) for ext in (".omni", ".ons", ".obc"))
    raw.write_text(pin(source, "file-chunks/" + name, 0, True), encoding="utf8")
    call(exe, "pack", pkg, raw)
    call(exe, "build", pkg, image)
    assert image.read_bytes()[8] == 15
    for path in (raw, pkg, image):
        call(exe, "check", path)
    return raw, pkg, image


def observed(exe, image, data, *extra, mode=None):
    args = ["trace-tasks", image, "--read-file", data, *extra]
    audit = None
    if mode is not None:
        p = subprocess.run([PROBE, mode, *args], capture_output=True, timeout=40, check=True)
        raw, audit = p.stdout, json.loads(p.stderr)
        assert audit["acquired"] == audit["closed"] == 1 and audit["remaining"] == 0
    else:
        raw = call(exe, *args)
    events = list(map(json.loads, raw.splitlines()))
    check_trace(events)
    return raw, events, audit


def cancel_source():
    rx = "channel.receive_end<file.chunk>"
    worker = fn(1, "worker", [("rx",rx)], "result<boolean,channel.error>", [
        "const ready value:propagate(channel.arm(rx))",
        "loop mode:times count:500\n@-1 const spin value:0", "return ok(true)"])
    recover = match("channel.recover(rx)", ["return err(channel.error_code(e))"], [
        match("channel.recover(rx)", ['return ok(saved = payload and channel.error_code(e) = "empty")'],
              ['return err("duplicate")'], ok="unexpected")], ok="saved")
    send = match("channel.send(channel.sender(rx),payload)", ["return err(channel.error_code(e))"], [
        "const stopped value:task.cancel(child)",
        match("task.wait(child)", [recover], ['return err("expected cancellation")'], ok="finished",err="taskReason")], ok="accepted")
    transfer = fn(2, "transfer", [("payload","file.chunk")], "result<boolean,text>", [
        match("channel.open<file.chunk>()", ["return err(channel.error_code(e))"], [
            match("task.start(worker(rx:rx))", ['return err("start")'], [send], ok="child")], ok="rx")])
    body = fn(3, "body", [("inputFile","file.source")], "result<boolean,text>", [
        match("file.open_read(inputFile)", ["return err(file.error_code(e))"], [
            match("file.read_chunk(r,0)", ["return err(file.error_code(e))"], [
                "대조 값:v\n@-1 경우 패턴:없음\n@-1-1 return err(\"no input\")"
                "\n@-2 경우 패턴:있음(data)\n@-2-1 return transfer(payload:data)"])], ok="r")])
    return worker + transfer + body + entry("boolean","text")


def edge_cases(exe,work,data,capture):
    source = (ROOT/"examples/files/옛표검토.omni").read_text(encoding="utf8").replace("파일.바이트읽기","파일.조각읽기")
    raw,pkg,image=artifacts(exe,work,"moved",source)
    for path in (raw,pkg,image):
        assert call(exe,"run",path,"--read-file",data).decode().strip()=='성공(성공("expired"))'
    for path in (raw,pkg):
        p=subprocess.run([exe,"review-readers",path],capture_output=True)
        assert p.returncode==1
        finding,=json.loads(p.stdout)["findings"]
        assert finding["operation"]=="file.read_chunk" and finding["use"]["id"]
    effect=json.loads(call(exe,"effects",raw,"1","--summary"))["effects"]
    assert {"operation":"file.read_chunk","context":"current"} in effect
    assert all(row["operation"]!="file.byte_at" for row in effect)
    data.write_bytes(bytes((0,255,0)))
    source=fn(1,"body",[("inputFile","file.source")],"result<list<option<integer>>,file.error>",[
        OPEN,"const value0 value:propagate(file.read_chunk(r,0))",
        "대조 값:value0\n@-1 경우 패턴:없음\n@-1-1 return ok(list<option<integer>>.of())"
        "\n@-2 경우 패턴:있음(c)\n@-2-1 return ok(list<option<integer>>.of(file.chunk_at(c,-1),"
        "file.chunk_at(c,0),file.chunk_at(c,1),file.chunk_at(c,2),file.chunk_at(c,3),file.chunk_at(c,9223372036854775808)))"
    ])+entry("list<option<integer>>")
    _,_,image=artifacts(exe,work,"index",source)
    assert call(exe,"run",image,"--read-file",data).decode().strip()=="성공(성공([없음, 있음(0), 있음(255), 있음(0), 없음, 없음]))"
    # The completed scope has already closed its reader when main inspects the bytes.
    read=fn(1,"body",[("inputFile","file.source")],"result<option<file.chunk>,file.error>",[
        OPEN,"return file.read_chunk(r,0)"])
    later=fn(2,"main",[("inputFile","file.source")],"result<option<integer>,text>",[
        match("task.scope(body(inputFile:inputFile))",['return err("scope")'],[
            match("task.wait(child)",['return err("read")'],[
                "대조 값:v\n@-1 경우 패턴:없음\n@-1-1 return err(\"end\")"
                "\n@-2 경우 패턴:있음(c)\n@-2-1 return ok(file.chunk_at(c,1))"])],ok="child")])
    _,_,returned=artifacts(exe,work,"returned",read+later)
    _,events,_=observed(exe,returned,data)
    assert events[-1]["value"]=="성공(있음(255))"
    assert next(i for i,row in enumerate(events) if row["event"]=="file-close") < next(
        i for i,row in enumerate(events) if row["event"]=="read" and row["actor"]==0)
    bad=bytearray(image.read_bytes())
    bad[8]=14
    downgraded=work/"downgraded.obc"
    downgraded.write_bytes(bad)
    call(exe,"check",downgraded,error="E_OBC")
    def reject(raw,ticket=2,digest=None):
        try:
            chunk_reads(io.BytesIO(raw),ticket,digest)
        except ValueError:
            return
        raise AssertionError("invalid evidence accepted")
    lines=capture.splitlines(keepends=True)
    reject(b"".join(lines[:-1]))
    reject(capture+lines[-1])
    reject(capture,3)
    reject(capture,digest="0"*64)
    k=next(i for i,l in enumerate(lines) if json.loads(l)["event"]=="file-read-chunk")
    for change in ({"state":"end"},{"bytes":4097},{"osCode":True},{"offset":-1}):
        row=json.loads(lines[k])
        broken=[*lines]
        broken[k]=json.dumps({**row,**change}).encode()+b"\n"
        reject(b"".join(broken))
    return {"expiredReader":finding["use"]["id"],"invalidEvidenceRejected":8,"negativeAndWideIndex":"none",
            "afterScopeClose":255}


def run(exe, work, out):
    example = EXAMPLE.read_text(encoding="utf8")
    raw, pkg, image = artifacts(exe, work, "stream", example)
    for lang in ("ko","en","both"):
        view, again = work/(lang+".omni"), work/(lang+".ons")
        call(exe,"unpack",pkg,view,"--lang",lang,"--compact")
        call(exe,"pack",again,view)
        assert again.read_bytes() == pkg.read_bytes()
    data = work/"input.bin"
    cases = {}
    def save(name, capture):
        if out:
            (out/(name+".jsonl")).write_bytes(capture)

    for size in (0,1,4095,4096,4097,8193):
        content = inputs(size)
        data.write_bytes(content)
        expected = f"성공(성공({checksum(content)}))"
        capture, events, audit = observed(exe,image,data,mode="real")
        reads = [e for e in events if e["event"] == "file-read-chunk"]
        positions = list(range(0,size,LIMIT)) + [size]
        assert [r["offset"] for r in reads] == positions
        assert [r["bytes"] for r in reads] == [min(LIMIT,size-pos) for pos in positions]
        assert [r["state"] for r in reads] == ["data"]*(len(reads)-1)+["end"]
        assert audit["reads"] == len(reads) == sum(e["event"]=="channel-read" for e in events)
        assert events[-1]["value"] == expected
        for path in (raw,pkg,image):
            assert call(exe,"run",path,"--read-file",data).decode().strip() == expected
        answer = chunk_reads(io.BytesIO(capture),2,sha(capture))
        assert answer["readBytes"] == size and answer["lastRead"]["state"] == "end"
        assert lifetime(capture,2)["closed"]
        cases[str(size)] = {"checksum":checksum(content),"readCalls":audit["reads"],
                            "frames":len(reads),"boundSlotBytes":next(e["reservedSlotBytes"] for e in events if e["event"]=="channel-open")}
        save("size-"+str(size),capture)

    data.write_bytes(inputs(19))
    capture, events, audit = observed(exe,image,data,mode="short-chunks")
    assert [(r["state"],r["bytes"]) for r in events if r["event"]=="file-read-chunk"] == [
        ("data",7),("data",7),("data",5),("end",0)]
    assert events[-1]["value"] == f"성공(성공({checksum(inputs(19))}))" and audit["reads"] == 4
    save("short",capture)
    data.write_bytes(inputs(4097))
    for fault, states in (("read",["error"]),("read-second",["data","error"])):
        capture, events, audit = observed(exe,image,data,mode=fault)
        reads = [e for e in events if e["event"]=="file-read-chunk"]
        assert [e["state"] for e in reads] == states and reads[-1]["osCode"] == 30
        assert "read_failed" in events[-1]["value"] and audit["reads"] == len(states)
        assert chunk_reads(io.BytesIO(capture),2)["reads"]["end"] == 0
        save(fault,capture)
    slot = cases["0"]["boundSlotBytes"]
    capture, events, _ = observed(exe,image,data,"--channel-bytes",str(slot-1))
    assert "no_space" in events[-1]["value"] and chunk_reads(io.BytesIO(capture),2)["lastRead"] == "unobserved"
    save("no-room",capture)
    for mode, cost in (("열기",slot),("직접열기",0)):
        src = example.replace("연결.열기<","연결."+mode+"<")
        _,_,form = artifacts(exe,work,mode,src)
        _, events, _ = observed(exe,form,data,"--channel-bytes",str(cost))
        assert events[-1]["value"] == f"성공(성공({checksum(inputs(4097))}))"
    _,_,cancel = artifacts(exe,work,"cancel",cancel_source())
    capture, events, _ = observed(exe,cancel,data)
    assert events[-1]["value"] == "성공(성공(참))"
    assert [e["reason"] for e in events if e["event"]=="channel-close"] == ["peer_cancelled"]
    assert sum(e["event"]=="channel-recover" for e in events) == 1
    assert chunk_reads(io.BytesIO(capture),2)["lastRead"]["state"] == "data"
    save("cancel",capture)
    raw_slot = next(e["reservedSlotBytes"] for e in events if e["event"]=="channel-open")
    assert raw_slot >= LIMIT
    assert "no_space" in observed(exe,cancel,data,"--channel-bytes",str(raw_slot-1))[1][-1]["value"]
    assert "성공(성공(참))" == observed(exe,cancel,data,"--channel-bytes",str(raw_slot))[1][-1]["value"]

    checked = 'result<option<file.chunk>,file.error>'
    for offset, wanted in ((-1,"파일위치범위밖"),(2**63,"파일위치범위밖"),(2**32+1,"없음")):
        source = fn(1,"body",[("inputFile","file.source")],checked,[OPEN,f"return file.read_chunk(r,{offset})"]) + entry("option<file.chunk>")
        _,_,form = artifacts(exe,work,"offset"+str(offset),source)
        assert wanted in call(exe,"run",form,"--read-file",data).decode()
    legacy = work/"previous.exe"
    with zipfile.ZipFile(PRIOR/"trial-runtime.zip") as z:
        legacy.write_bytes(z.read("build/omnis.exe"))
    old_digest = sha(legacy.read_bytes())
    assert old_digest == json.loads((PRIOR/"manifest.json").read_bytes())["executable"]
    baseline = PRIOR/"게임입력전달.ons"
    old_image, rebuilt = work/"old.obc", work/"current.obc"
    call(legacy,"build",baseline,old_image)
    call(exe,"build",baseline,rebuilt)
    assert old_image.read_bytes() == rebuilt.read_bytes() and call(legacy,"trace-tasks",old_image)==call(exe,"trace-tasks",rebuilt)
    call(legacy,"check",image,error="E_OBC")
    edges=edge_cases(exe,work,data,capture)
    if out:
        (out/"조각전달.ons").write_bytes(pkg.read_bytes())
        (out/"조각전달.obc").write_bytes(image.read_bytes())
    return {"runtime":sha(exe.read_bytes()),"previousRuntime":old_digest,"cases":cases,
            "projections":["ko","en","both"],"rawSlotBytes":raw_slot,
            "shortReadSizes":[7,7,5,0],"faultOsCode":30,"cancelRecoveries":1,
            "legacyGameBytecodeSha256":sha(old_image.read_bytes()),"edges":edges}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/omnis.exe")
    parser.add_argument("--out",type=Path)
    parser.add_argument("--report",type=Path,help="write only the verification summary for this build")
    opts=parser.parse_args()
    if opts.out:
        opts.out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as directory:
        report=run(opts.exe.resolve(),Path(directory),opts.out)
    if opts.out:
        (opts.out/"verification.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    if opts.report:
        opts.report.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS: bounded binary chunks, faults, real cancellation, safe views and legacy bytecode.")
