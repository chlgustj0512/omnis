"""Run the bounded file fold on real Omnis packages and independent reducers."""
import argparse
import ctypes
from ctypes import wintypes
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import subprocess
import tempfile
from time import perf_counter

from source_fixture import pin
from test_bootstrap_hash import ROOT, SOURCE, call, write


OUT = ROOT / "output/fold-file-0.23"
PRIOR = ROOT / "output/bootstrap-hash-0.23"
LINES = ROOT / "examples/files/줄바꿈세기.omni"
HASH = ["SHA256::누적시작", "SHA256::누적읽기", "SHA256::누적완료"]
LINE = ["시작", "조각세기", "완료"]


def command(exe, program, entries, target, mode=None):
    return [exe, *([mode] if mode else []), "fold-file", program, *entries, "--read-file", target]


def report(exe, program, entries, target):
    p = subprocess.run(command(exe, program, entries, target), capture_output=True, timeout=420)
    assert p.returncode == 0, (program.name, p.stderr)
    doc = json.loads(p.stdout)
    assert doc["format"] == "omnis-fold-file/1"
    return doc


def hash_value(doc):
    assert doc["phase"] == "finish" and doc["root"]["tag"] == "ok"
    payload = doc["root"]["payload"]
    assert payload["type"] == "array<integer,8>" and len(payload["array"]) == 8
    return b"".join(int(i["value"]).to_bytes(4, "big") for i in payload["array"]).hex()


def timed_hash(exe, program, target, samples=1):
    data = target.read_bytes()
    expected = sha256(data).hexdigest()
    times = []
    for _ in range(samples):
        start = perf_counter()
        doc = report(exe, program, HASH, target)
        times.append(round((perf_counter() - start) * 1000, 3))
        assert hash_value(doc) == expected
        assert doc["bytesRead"] == len(data) and doc["chunks"] == (len(data) + 511) // 512
    return {"bytes":len(data), "chunks":doc["chunks"], "sha256":expected, "processMs":times}


SAVED = """1 function start
1-1 output option<file.chunk>
1-2 return option<file.chunk>.none()
2 function add
2-1 input prev type:option<file.chunk>
2-2 input part type:file.chunk
2-3 output result<option<file.chunk>,text>
2-4 match value:prev
2-4-1 case pattern:some(saved)
2-4-1-1 return ok(prev)
2-4-2 case pattern:none
2-4-2-1 return ok(some(part))
3 function done
3-1 input prev type:option<file.chunk>
3-2 output result<integer,text>
3-3 match value:prev
3-3-1 case pattern:some(saved)
3-3-1-1 match value:file.chunk_at(saved,0)
3-3-1-1-1 case pattern:some(n)
3-3-1-1-1-1 return ok(n)
3-3-1-1-2 case pattern:none
3-3-1-1-2-1 return err("empty chunk")
3-3-2 case pattern:none
3-3-2-1 return ok(0)
"""
SIMPLE = """1 function start
1-1 output integer
1-2 return 0
2 function add
2-1 input prev type:integer
2-2 input part type:file.chunk
2-3 output result<integer,text>
2-4 return ok(prev+file.chunk_length(part))
3 function done
3-1 input prev type:integer
3-2 output result<text,text>
3-3 return ok("done")
"""
GENERIC = ["start", "add", "done"]


def contracts(exe, folder, data, stress):
    src, image = folder/"callback.omni", folder/"callback.obc"
    src.write_text(SAVED, encoding="utf8")
    call(exe, "build", src, image)
    data.write_bytes(b"x" * 512 + b"y" * 512 + b"z")
    # Retain the first chunk across later dispatches and garbage collections.
    for program in (src, image):
        assert report(exe, program, GENERIC, data)["root"]["payload"]["value"] == str(ord("x"))
    for phase, src_text in (("step", SIMPLE.replace("ok(prev+file.chunk_length(part))", 'err("bad step")')),
                            ("finish", SIMPLE.replace('ok("done")', 'err("bad finish")'))):
        src.write_text(src_text, encoding="utf8")
        result = report(exe, src, GENERIC, data)
        assert result["phase"] == phase and result["root"] == {"type":"result<text,text>", "tag":"err",
                "payload":{"type":"text", "value":"bad "+phase}}
        assert result["bytesRead"] == (512 if phase=="step" else 1025)
    illegal = SIMPLE.replace("ok(prev+file.chunk_length(part))", "helper(prev)") + (
        "4 function helper\n4-1 input n type:integer\n4-2 output result<integer,text>\n"
        "4-3 match value:task.start(worker())\n4-3-1 case pattern:err(why)\n4-3-1-1 return err(\"start\")\n"
        "4-3-2 case pattern:ok(handle)\n4-3-2-1 match value:task.wait(handle)\n"
        "4-3-2-1-1 case pattern:ok(value)\n4-3-2-1-1-1 return ok(value)\n"
        "4-3-2-1-2 case pattern:err(reason)\n4-3-2-1-2-1 return err(\"wait\")\n"
        "5 function worker\n5-1 output result<integer,text>\n5-2 return ok(1)\n")
    for n,(body, error) in enumerate(((illegal, "E_FOLD_EFFECT"), (SIMPLE.replace("type:file.chunk","type:text")
             .replace("ok(prev+file.chunk_length(part))","ok(prev)"), "E_FOLD_TYPE"),
             (SIMPLE.replace('result<text,text>', 'result<text,integer>'), "E_FOLD_TYPE"))):
        src.write_text(body, encoding="utf8")
        image=folder/f"invalid-contract-{n}.obc"
        call(exe,"build",src,image)
        for pg in (src,image):
            p=call(*command(exe,pg,GENERIC,folder/"nonexistent"),code=2)
            assert error.encode() in p.stderr and not p.stdout,p.stderr
    src.write_text(SIMPLE, encoding="utf8")
    for bad in (folder, folder/"absent"):
        p=call(*command(exe,src,GENERIC,bad),code=2)
        assert b"E_FILE_GRANT" in p.stderr and not p.stdout
    if not stress:
        loop = SIMPLE.replace("2-4 return ok(prev+file.chunk_length(part))",
                "2-4 loop mode:times count:2000000\n2-4-1 const n value:1\n2-5 return ok(prev)")
        src.write_text(loop, encoding="utf8")
        image=folder/"loop.obc"
        call(exe,"build",src,image)
        for pg in (src,image):
            p=call(*command(exe,pg,GENERIC,data),code=3)
            assert b"E_RESOURCE" in p.stderr and not p.stdout


def host_checks(folder, target):
    probe=ROOT/"build/omnis-file-probe.exe"
    data=folder/"host.bin"
    data.write_bytes((b"abc\n"*260)+b"x")
    out={}
    for mode, error in (("short-chunks",None),("read-second","E_FILE_READ"),("early-end","E_FILE_READ"),("close","E_FILE_GRANT_CLOSE")):
        p=call(*command(probe,LINES,LINE,data,mode),code=2 if error else 0)
        obs=json.loads(p.stderr.splitlines()[-1])
        assert obs["acquired"] == 1 and obs["reads"] == {"short-chunks":151,"early-end":2,"read-second":2,"close":3}[mode]
        assert obs["remaining"] == int(mode=="close") and obs["closed"] == int(mode!="close")
        if error:
            assert error.encode() in p.stderr and not p.stdout
        else:
            row=json.loads(p.stdout)
            assert row["chunks"]==3 and row["root"]["payload"]["value"]=="260"
        out[mode]=obs
    ordered=folder/"ordered.bin"
    ordered.write_bytes(Random(913).randbytes(1041))
    short=call(*command(probe,SOURCE,HASH,ordered,"short-chunks"))
    short_audit=json.loads(short.stderr.splitlines()[-1])
    assert short_audit["reads"]==151 and short_audit["closed"]==1 and not short_audit["remaining"]
    assert hash_value(json.loads(short.stdout))==sha256(ordered.read_bytes()).hexdigest()
    out["short-read-digest"]={"sha256":hash_value(json.loads(short.stdout)),"kernel":short_audit}
    p=call(*command(probe,SOURCE,HASH,target,"no-host-sha"))
    audit=[json.loads(line) for line in p.stderr.splitlines() if line.startswith(b"{")]
    assert audit[0]=={"hostShaAttempts":0} and audit[1]["remaining"]==0
    assert hash_value(json.loads(p.stdout)) == sha256(target.read_bytes()).hexdigest()
    out["no-host-sha"]=audit
    with data.open("r+b"):
        p=call(*command(probe,LINES,LINE,data,"real"),code=2)
        assert b"E_FILE_GRANT" in p.stderr and not p.stdout
    replacement=folder/"replacement"
    replacement.write_bytes(b"unused")
    kernel=ctypes.WinDLL("kernel32",use_last_error=True)
    open_win=kernel.CreateFileW
    open_win.argtypes=[wintypes.LPCWSTR,wintypes.DWORD,wintypes.DWORD,wintypes.LPVOID,
                       wintypes.DWORD,wintypes.DWORD,wintypes.HANDLE]
    open_win.restype=wintypes.HANDLE
    close_win=kernel.CloseHandle
    close_win.argtypes=[wintypes.HANDLE]
    def request_writer():
        handle=open_win(str(data),0x40000000,7,None,3,0x80,None)
        if handle==ctypes.c_void_p(-1).value:
            return ctypes.get_last_error()
        assert close_win(handle)
        return 0
    with subprocess.Popen(command(probe,LINES,LINE,data,"barrier"),stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE) as p:
        try:
            assert p.stderr.readline().strip()==b"FOLD-READY"
            assert request_writer()==32
            try:
                replacement.replace(data)
            except PermissionError as exc:
                assert exc.winerror in (5,32),exc
                replace_error=exc.winerror
            else:
                raise AssertionError("replacement succeeded during the fold")
            stdout,stderr=p.communicate(b"1",timeout=45)
            assert p.returncode==0 and json.loads(stdout)["root"]["payload"]["value"]=="260"
            assert json.loads(stderr.splitlines()[-1])["remaining"]==0
        finally:
            if p.poll() is None:
                p.kill()
    out["writerBeforeOpen"]="refused"
    assert request_writer()==0
    replacement.replace(data)
    assert data.read_bytes()==b"unused"
    out["writeAndReplaceWhileReading"]={"writeError":32,"replaceError":replace_error,"bothSucceededAfterClose":True}
    return out


def main(exe,folder,out,probe):
    stress="stress" in exe.name
    general=exe.name=="omnis.exe"
    package,image=folder/"파일지문.ons",folder/"파일지문.obc"
    src=folder/"pinned.omni"
    src.write_text(pin(SOURCE.read_text(encoding="utf8"),"bootstrap/sha256",0,True),encoding="utf8")
    call(exe,"pack",package,src)
    call(exe,"build",package,image)
    data=folder/"input.bin"
    rng=Random(7521)
    cases={}
    for n in ((0,56,513) if stress else (0,1,55,56,63,64,65,511,512,513,1023,1024,1025,4097)):
        data.write_bytes(rng.randbytes(n))
        cases[str(n)]=timed_hash(exe,image,data)
    data.write_bytes(b"abc")
    for form in (SOURCE,package,image):
        assert timed_hash(exe,form,data)["sha256"]=="ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"
    fixtures={}
    if stress:
        fixtures["currentPackage"]=timed_hash(exe,image,package)
    else:
        for target,key in ((PRIOR/"linked.obc","priorLinked"),(PRIOR/"파일지문.ons","priorPackage"),
                           (package,"currentPackage"),(image,"currentImage"),(ROOT/"build/omnis.exe","releaseSeed")):
            fixtures[key]=timed_hash(exe,image,target,3 if general and key in ("priorLinked","priorPackage","currentPackage") else 1)
        if general:
            data.write_bytes(b"a"*1000000)
            fixtures["millionA"]=timed_hash(exe,image,data)
            assert fixtures["millionA"]["sha256"]=="cdc76e5c9914fb9281a1c7e284d73e67f1809a48a497200e046d39ccc7112cd0"
        for target in (PRIOR/"linked.obc",PRIOR/"파일지문.ons"):
            failed=call(exe,"result-tree",PRIOR/"파일지문.obc","--read-file",target,code=3)
            assert b"E_RESOURCE" in failed.stderr and not failed.stdout
    data.write_bytes(b"X"*511+b"\r\n"+b"\n"*511+b"z")
    assert int(report(exe,LINES,LINE,data)["root"]["payload"]["value"])==data.read_bytes().count(b"\n")
    contracts(exe,folder,data,stress)
    observations=host_checks(folder,PRIOR/"파일지문.ons") if probe else {}
    if out:
        out.mkdir(parents=True,exist_ok=True)
        (out/image.name).write_bytes(image.read_bytes())
        (out/package.name).write_bytes(package.read_bytes())
        write(out/"verification.json",{"runtime":sha256(exe.read_bytes()).hexdigest(),
            "revision":json.loads(package.read_bytes())["revision"],"source":sha256(SOURCE.read_bytes()).hexdigest(),
            "boundaryCases":cases,"artifacts":fixtures,"host":observations})
    print(f"PASS {exe.name}: {len(cases)} sizes, {len(fixtures)} complete artifacts, contracts, retention and {len(observations)} host cases")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",type=Path,nargs="?",default=ROOT/"build/omnis.exe")
    p.add_argument("--out",type=Path)
    p.add_argument("--probe",action="store_true")
    opts=p.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as directory:
        main(opts.exe.resolve(),Path(directory),opts.out,opts.probe)
