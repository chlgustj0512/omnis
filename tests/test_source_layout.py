"""Compare every span and parent with the existing seed parser on the same physical bytes."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import re
import subprocess
import tempfile
from time import perf_counter

from source_fixture import fixed_id, pin
from test_bootstrap_hash import ROOT
from test_fold_file import command


SOURCE = ROOT / "src/bootstrap/원문위치.omni"
EXAMPLE = ROOT / "examples/files/여러줄원문.omni"
PROBE = ROOT / "build/omnis-layout-probe.exe"
ENTRIES = ["원문::시작", "원문::읽기", "원문::완료"]
BOM = bytes.fromhex("efbbbf")


def run(args, code=0):
    proc = subprocess.run(args, capture_output=True, timeout=360)
    assert proc.returncode == code, (args, proc.returncode, proc.stderr[-500:], proc.stdout[:300])
    return proc


def unbox(v):
    if "fields" in v:
        return {k:unbox(item) for k,item in v["fields"].items()}
    if "list" in v:
        return [unbox(item) for item in v["list"]]
    if v.get("tag") == "none":
        return None
    if v.get("tag") == "some":
        return unbox(v["payload"])
    return int(v["value"]) if v["type"] == "integer" else v["value"]


def from_seed(path):
    return seed_table(run([PROBE, path]).stdout)


def seed_table(output):
    lines = output.decode().splitlines()
    _,size = lines.pop(0).split("\t")
    header = None
    if lines and lines[0].startswith("header\t"):
        _,begin,end = lines.pop(0).split("\t")
        header = {"begin":int(begin),"end":int(end)}
    rows = []
    for line in lines:
        path_text,begin,number,end,first,parent = line.split("\t")
        rows.append({"position":{"path":list(map(int,path_text.split("-"))),"begin":int(begin),
                                 "numberAt":int(number),"end":int(end),"line":int(first)},
                     "parentAt":None if parent=="-" else int(parent)})
    return {"bytes":int(size),"header":header,"rows":rows}


def from_omnis(exe, tool, path, error=None, mode=None):
    args = [*command(exe,tool,ENTRIES,path,mode), "--require-ok"]
    proc = run(args, int(error is not None))
    doc = json.loads(proc.stdout)
    if error:
        assert doc["root"]["tag"] == "err"
        payload = unbox(doc["root"]["payload"])
        assert payload == dict(zip(("code","byteOffset","line"),error,strict=True)), (payload,error)
        return doc["phase"]
    assert doc["root"]["tag"] == "ok"
    assert doc["phase"] == "finish" and doc["bytesRead"] == path.stat().st_size
    return unbox(doc["root"]["payload"]), proc


def compare(exe, tool, path, mode=None):
    actual, proc = from_omnis(exe,tool,path,mode=mode)
    reference = from_seed(path)
    assert actual == reference, (path,next(((a,b) for a,b in zip(actual["rows"],reference["rows"])
                                            if a!=b),None),actual["header"],reference["header"])
    data = path.read_bytes()
    previously = 0
    rows = actual["rows"]
    by_path = {tuple(n["position"]["path"]):n["position"] for n in rows}
    assert len(by_path)==len(rows) and len(data)==actual["bytes"]
    for row in rows:
        pos = row["position"]
        address = tuple(pos["path"])
        start,number,end = (pos[k] for k in ("begin","numberAt","end"))
        assert previously <= start <= number < end <= len(data)
        assert data[number:end].startswith("-".join(map(str,address)).encode())
        assert end==len(data) or data[end]==10
        assert row["parentAt"] == (by_path[address[:-1]]["numberAt"] if len(address)>1 else None)
        previously = end
    return actual, proc


def inspect_errors(exe,image,temp,stress):
    prefix=b'1 return "'
    header=f'@package "{fixed_id("bootstrap/layout-header")}" {{}}'.encode()
    invalid = {
        "leading-zero":(b"01 return 1",("E_PATH",0,1)),
        "inner-zero":(b"1-0 output integer",("E_PATH",2,1)),
        "number-too-big":(b"1000001 return 1",("E_PATH",6,1)),
        "missing-space":(b"12return 0",("E_PATH",2,1)),
        "mismatch":(b'1 return ([1)\n',("E_SYNTAX",12,1)),
        "extra-close":(b'1 return ]',("E_SYNTAX",9,1)),
        "unfinished":(prefix+b'abc',("E_SYNTAX",len(prefix)+3,1)),
        "nul":(prefix+b'x\0y"',("E_UTF8",len(prefix)+1,1)),
        "bom-other-line":(b"\n"+BOM+b"1 return 0",("E_PATH",1,2)),
        "missing-parent":(b"1 function main\n8-2 return 0",("E_PATH",16,2)),
        "duplicate":(b"1 function f\r\n 1 return 0\n",("E_PATH",15,2)),
        "header-needs-lf":(header,("E_PACKAGE",len(header),1)),
        "path-too-deep":(b"1-"*16+b"1 return 0",("E_RESOURCE",31,1)),
        "group-too-deep":(b"1 return "+b"("*129,("E_RESOURCE",9+128,1)),
        "bad-next-chunk":(prefix+b"x"*(511-len(prefix))+b"\xe1\x7f",("E_UTF8",512,1)),
        "truncated-next-chunk":(prefix+b"x"*(511-len(prefix))+b"\xf0\x90",("E_UTF8",513,1)),
    }
    # Each UTF-8 defect occurs inside a quoted field, away from unrelated grammar failures.
    for i,(fragment,offset) in enumerate([(b"\x80",0),(b"\xc0\x80",0),(b"\xc1\xbf",0),(b"\xf5\x80\x80\x80",0),
              (b"\xff",0),(b"\xe0\x9f\xbf",1),(b"\xed\xa0\x80",1),(b"\xf0\x8f\xbf\xbf",1),
              (b"\xf4\x90\x80\x80",1),(b"\xe2a",1),(b"\xf0\x90a",2),(b"\xc2",1),
              (b"\xe1\x80",2),(b"\xf0\x90\x80",3)]):
        invalid[f"utf8-{i}"] = (prefix+fragment,("E_UTF8",len(prefix)+offset,1))
    if stress:
        invalid = {k:invalid[k] for k in ("nul","missing-parent","duplicate","mismatch","utf8-6")}
    result = {}
    for label,(bad,error) in invalid.items():
        temp.write_bytes(bad)
        result[label] = {"code":error[0],"byte":error[1],"line":error[2],"phase":from_omnis(exe,image,temp,error)}
        native=subprocess.run([exe,"check",temp],capture_output=True,timeout=30)
        diagnostic=re.search(rb'\bE_[A-Z_0-9]+\b',native.stderr)
        assert native.returncode in (2,3) and diagnostic, (label,native.returncode,native.stderr)
        result[label]["seedCode"]=diagnostic.group().decode()
    return result


def edit_selected(exe, image, work, out):
    stamped, base, candidate = (work/k for k in ("여러줄고정.omni","여러줄원본.ons","여러줄후보.ons"))
    run([exe,"stamp",EXAMPLE,stamped])
    data = stamped.read_bytes()
    if not data.startswith(b"@package "):
        data = f'@package "{fixed_id("bootstrap/layout-edit")}" {{}}\n'.encode()+data
        stamped.write_bytes(data)
    run([exe,"pack",base,stamped])
    table,_ = compare(exe,image,stamped)
    row, = [r["position"] for r in table["rows"] if r["position"]["path"]==[1,2]]
    segment = data[row["begin"]:row["end"]]
    node_id, = re.findall(rb'@id:"([a-f0-9-]{36})"',segment)
    original = base.read_bytes()
    before = json.loads(original)
    uid = node_id.decode()
    impact = json.loads(run([exe,"impact",base,uid]).stdout)
    # The package can assign a different display number. Identity follows the stamped statement.
    assert impact["selected"]["kind"]=="return" and impact["selected"]["id"]==uid
    run([exe,"patch",base,before["revision"],candidate,uid,"value","더하기(left:20,right:23)"])
    after = json.loads(candidate.read_bytes())
    n0,n1 = ({n["id"]:n for n in doc["nodes"]} for doc in (before,after))
    assert before["packageId"] == after["packageId"] and n0.keys()==n1.keys()
    assert [key for key in n0 if n0[key]!=n1[key]]==[uid]
    assert run([exe,"run",base]).stdout.strip()==b"42" and run([exe,"run",candidate]).stdout.strip()==b"43"
    discard = work/"오래된후보.ons"
    failure = run([exe,"patch",candidate,before["revision"],discard,uid,"value","0"],2)
    assert b"E_REVISION" in failure.stderr and not discard.exists()
    assert base.read_bytes()==original and stamped.read_bytes()==data
    if out:
        out.mkdir(parents=True,exist_ok=True)
        for file in (stamped,base,candidate):
            (out/file.name).write_bytes(file.read_bytes())
    return {"id":uid,"sourcePath":"1-2","packagePath":impact["selected"]["path"],
            "sourceSha256":sha256(data).hexdigest(),"before":before["revision"],"after":after["revision"],
            "from":42,"to":43,"changedNodes":1,"stale":"E_REVISION"}


def run_suite(exe, work, out):
    release = exe.name=="omnis.exe"
    stress = "stress" in exe.name
    pkg,image = work/"원문위치.ons",work/"원문위치.obc"
    pinned,temp = work/"고정.omni",work/"입력.omni"
    pinned.write_bytes(pin(SOURCE.read_text(encoding="utf8"),"bootstrap/source-layout",0,True).encode())
    run([exe,"pack",pkg,pinned])
    run([exe,"build",pkg,image])
    run([exe,"check",image])
    for tool in (SOURCE,pkg,image):
        compact,_ = compare(exe,tool,EXAMPLE)
    assert compact["rows"][0]["parentAt"] == compact["rows"][1]["position"]["numberAt"]
    first = compact["rows"][0]["position"]
    selected = EXAMPLE.read_bytes()[first["begin"]:first["end"]]
    assert selected+b"\n" == run([exe,"show",EXAMPLE,"1-2"]).stdout.replace(b"\r\n",b"\n")
    assert run([exe,"run",EXAMPLE]).stdout.strip()==b"42"
    if not stress:
        packaged,_=compare(exe,image,pinned)
        assert packaged["header"] is not None
    corpus = ([*sorted((ROOT/"examples").rglob("*.omni")),*sorted((ROOT/"src/bootstrap").glob("*.omni"))]
              if release else ([EXAMPLE] if stress else [SOURCE, EXAMPLE, ROOT/"src/bootstrap/파일지문.omni"]))
    checks = {}
    for path in corpus:
        actual,_ = compare(exe,image,path)
        checks[path.relative_to(ROOT).as_posix()] = {"bytes":actual["bytes"],"rows":len(actual["rows"]),
                                                     "sha256":sha256(path.read_bytes()).hexdigest()}
    errors=inspect_errors(exe,image,temp,stress)
    boundaries=0
    for data in (b"", BOM, BOM+b"\r\n \t", b"1 function f\r\n1-1 output integer\r\n1-2 return 0",
                 BOM+pinned.read_bytes().split(b"\n",1)[0]+b"\r\n\t1 function f\r\n",
                 '12-9 return "첫 줄\n([두 번째]\\\"셋째)"\n12 function f\n'.encode(),
                 '9-1 return `괄호(와\\`)\n이름`\n9 function f'.encode(),
                 b"1 return "+b"("*128+b"1"+b")"*128,
                 b'1 return "'+"\u007f\u0080\u07ff\u0800\ud7ff\ue000\uffff\U00010000\U0010ffff".encode()+b'"',
                 '1 함수(function) 하늘\n1-1 출력 text\n1-2 반환 "하늘·하늘·🍜"'.encode()):
        temp.write_bytes(data)
        compare(exe,image,temp)
        boundaries+=1
    for marker in ("한".encode(),"🍜".encode(),b'\\"'):
        for split in range(1,len(marker)):
            prefix=b'1 return "'
            temp.write_bytes(prefix+b"x"*(512-split-len(prefix))+marker+b'"\n')
            compare(exe,image,temp)
            boundaries+=1
    scales={}
    edit=None
    if release:
        for count in (17,257,4096):
            rows=[f"1-{k} return 0\n" for k in range(1,count)]+["1 function main\n"]
            Random(93).shuffle(rows)
            temp.write_bytes("".join(rows).encode())
            start=perf_counter()
            actual,_=compare(exe,image,temp)
            assert len(actual["rows"])==count
            scales[str(count)]={"bytes":actual["bytes"],"bothChecksMs":round((perf_counter()-start)*1000,2)}
        temp.write_bytes(temp.read_bytes()+b"900000 function spare\n")
        start = temp.read_bytes().rindex(b"900000")
        at = temp.stat().st_size-1
        # The legacy seed probe ends at 4096. Check that entire prefix and the exact appended span.
        extra,_=from_omnis(exe,image,temp)
        assert extra["rows"][:-1]==actual["rows"]
        assert extra["rows"][-1]=={"position":{"path":[900000],"begin":start,"numberAt":start,
                                               "end":at,"line":4097},"parentAt":None}
        scales["4097"]={"bytes":extra["bytes"],"rows":len(extra["rows"])}
        # Every child arrives before its distinct parent; zero remains a valid physical address.
        children = [f"{n}-1 return 1\n" for n in range(1,2049)]
        parents = [f"{n} function f{n}\n" for n in range(1,2049)]
        temp.write_bytes("".join(children+parents[::-1]).encode())
        actual,_=compare(exe,image,temp)
        assert len(actual["rows"])==4096 and all(row["parentAt"] is not None for row in actual["rows"][:2048])
        scales["2048-forward-parents"]={"bytes":actual["bytes"],"rows":len(actual["rows"])}
        # 16 levels with seven-digit components exercise exact keys well past 64 bits.
        paths=[b"-".join([b"1000000"]*d) for d in range(1,17)]
        temp.write_bytes(b"".join(k+b" return 0\n" for k in reversed(paths)))
        deep,_=compare(exe,image,temp)
        assert len(deep["rows"])==16
        # Incorrect semantics remain a different compiler stage.
        temp.write_bytes(b"1 function main\n1-1 output integer\n1-2 return misspelled\n")
        compare(exe,image,temp)
        assert run([exe,"check",temp],2).stderr
        temp.write_bytes(b'@package "x" {}\n1 function f\n')
        opaque,_=from_omnis(exe,image,temp)
        assert opaque["header"]=={"begin":0,"end":15}
        assert b"E_ID" in run([exe,"check",temp],2).stderr
        edit=edit_selected(exe,image,work,out)
    if out:
        out.mkdir(parents=True,exist_ok=True)
        for f in (pkg,image):
            (out/f.name).write_bytes(f.read_bytes())
        result={"runtime":sha256(exe.read_bytes()).hexdigest(),"probe":sha256(PROBE.read_bytes()).hexdigest(),
                "moduleRevision":json.loads(pkg.read_bytes())["revision"],"example":compact,"expectedRun":42,
                "files":checks,"failureCases":errors,"boundaryCases":boundaries,"sizes":scales,"edit":edit}
        (out/"verification.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf8")
    print(f"PASS {exe.name}: {len(corpus)} source files, {sum(c['rows'] for c in checks.values())} rows, {len(errors)} error locations, {boundaries} boundaries")


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",type=Path)
    p.add_argument("--out",type=Path)
    args=p.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        run_suite(args.exe.resolve(), Path(tmp), args.out)
