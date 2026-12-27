"""Differential test of actual Omnis lexical output against the seed's own parser."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unicodedata

from source_fixture import pin

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"experiments/ai_view"))
from source_tokens import MODULE, body_check, inspect, source_bytes


PROBE = ROOT/"build/omnis-lexer-probe.exe"
EXAMPLE = ROOT/"examples/files/여러줄원문.omni"
NAMES = ROOT/"examples/files/이름과글자.omni"


def run(args):
    p = subprocess.run(args,capture_output=True,timeout=150)
    assert p.returncode == 0, (args, p.stderr.decode("utf8","replace"))
    return p.stdout


def seed_document(path):
    checked = subprocess.run([PROBE,"--checked",path],capture_output=True,timeout=90)
    full = checked.returncode == 0
    raw = checked.stdout if full else run([PROBE,path])
    rows = []
    for line in raw.decode("ascii").splitlines():
        fields = line.split("\t")
        if fields[0] == "r":
            _,label,begin,end,line_no,kind,head = fields
            rows.append({"label":label,"begin":int(begin),"end":int(end),"line":int(line_no),"kind":kind,
                         "headEnd":int(head),"tokens":[],"declared":None})
        elif fields[0] == "d":
            _,start,stop,data = fields
            rows[-1]["declared"] = {"begin":int(start),"end":int(stop),"value":bytes.fromhex(data).decode()}
        else:
            assert fields[0] == "t"
            _,kind,start,stop,line_no,data = fields
            rows[-1]["tokens"].append({"kind":kind,"begin":int(start),"end":int(stop),"line":int(line_no),
                                       "value":bytes.fromhex(data).decode()})
    return rows, full


def differential(exe,image,path,folder):
    source = path.read_bytes()
    rows, checked = seed_document(path)
    parts = 0
    names = 0
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        fragment = Path(temp)/"body"
        for row in rows:
            start,end = row["begin"],row["end"]
            fragment.write_bytes(source[start:end])
            actual = body_check(image,fragment,start,row["line"],exe)
            assert actual["status"] == "found", (path,row["label"],actual)
            for key in ("kind","headEnd","tokens",*(("declared",) if checked else ())):
                assert actual[key] == row[key], (path,row["label"],key,actual[key],row[key])
            parts += len(row["tokens"])
            names += int(checked and row["declared"] is not None)
    return {"sha256":sha256(source).hexdigest(),"rows":len(rows),"tokens":parts,"kinds":sorted({r["kind"] for r in rows}),
            "checkedDocument":checked,"declarationsCompared":names}


def inspect_cases(exe,image,folder):
    path = folder/"fragment"
    cases = {
        "서로다른자리":('함수(function) `함수`',"function","함수"),
        "분해예약어":(unicodedata.normalize("NFD","입력")+" name:값 type:정수","input","값"),
        "한글이름":('function "\\u1100\\u1161\\u11a8"',"function","각"),
        "순서":('function module:sample name(이름):"e\u0301" visibility:public',"function","é"),
        "숫자와연산":("return (0b10_01!=12.50e-2)","return",None),
        "소괄호":("return (name)","return",None),
        "반복병기":("return(return) 5","return",None),
        "구조번호":('function @id:"24aae3bc-b680-4a8b-88ae-f4be15f31d01" `return`',"function","return"),
        "데이터":('return "e\u0301·가·🍜\\n"',"return",None),
        "이스케이프":('input `A\\`B` type:integer',"input","A`B"),
        "청크":('return "'+'x'*502+'🍜'+'y'*510+'한"',"return",None),
    }
    for label,(sample,kind,name) in cases.items():
        data = sample.encode()
        path.write_bytes(data)
        actual = body_check(image,path,11,3,exe)
        assert actual["kind"] == kind and (actual["declared"] or {}).get("value") == name, (label,actual)
        reference = run([PROBE,"--body",path]).decode().splitlines()
        expect = []
        for line in reference:
            _,t,start,end,ln,hexvalue=line.split("\t")
            expect.append({"kind":t,"begin":11+int(start),"end":11+int(end),"line":2+int(ln),
                           "value":bytes.fromhex(hexvalue).decode()})
        assert actual["tokens"] == expect, label
    invalid = [(b'return 1.',"E_NUMBER",9,1),(b'return 3e-',"E_NUMBER",10,1),
               (b'return ==',"E_SYNTAX",7,1),(b'return #',"E_SYNTAX",7,1),(b'fn x',"E_UNSUPPORTED",0,1),
               (b'return "ab\\q"',"E_STRING",11,1),(b'return "\\u0000"',"E_STRING",8,1),
               (b'return "\\uD800"',"E_STRING",8,1),(b'return "\\u01z3"',"E_STRING",12,1),
               (b'return "\n',"E_STRING",9,2),(b'function ``',"E_NAME",9,1),(b'function ""',"E_NAME",9,1),
               (b'return \0',"E_UTF8",7,1),(b'return \xf0\x8f\xbf\xbf',"E_UTF8",8,1),
               (b'return \xed\xa0\x80',"E_UTF8",8,1),(b'return \xe1\x80',"E_UTF8",9,1),
               (b'return \xf4\x90\x80\x80',"E_UTF8",8,1),(b'return "\n\x80"',"E_UTF8",9,2)]
    for raw,code,offset,line in invalid:
        path.write_bytes(raw)
        assert body_check(image,path,exe=exe) == {"status":"error","code":code,"byteOffset":offset,"line":line},raw
    return {"valid":len(cases),"invalid":len(invalid)}


def checked_edits(exe, folder):
    def selected(*paths, code=0):
        proc = subprocess.run([sys.executable,"-X","utf8",ROOT/"experiments/ai_view/source_statement.py",
                               NAMES,*paths,"--tokens"],capture_output=True,timeout=90)
        assert proc.returncode == code, proc.stderr
        return json.loads(proc.stdout)
    rows = selected("2","2-1","1-2","2")["statements"]
    assert rows[0] == rows[-1] and rows[0]["declared"]["value"] == "Café"
    assert rows[0]["tokens"][-1]["value"] == "Cafe\u0301"
    assert rows[1]["declared"]["value"] == "함수" and rows[1]["kind"] == "input"
    assert [t["value"] for t in rows[2]["tokens"] if t["kind"]=="string"] == ["e\u0301"]
    assert selected("2","90000",code=1)["statements"][1]["status"] == "missing"
    assert selected("2","--expect-sha256","0"*64,code=1)["status"] == "stale"
    pinned, pkg, candidate = (folder / name for name in ("예제고정.omni","예제.ons","새이름.ons"))
    pinned.write_bytes(pin(NAMES.read_text(encoding="utf8"),"bootstrap/lexer-example",0,True).encode())
    run([exe,"pack",pkg,pinned])
    before = json.loads(pkg.read_bytes())
    node, = [n for n in before["nodes"] if n["kind"]=="function" and n["attributes"]["name"]==rows[0]["declared"]["value"]]
    run([exe,"rename",pkg,node["id"],"새이름",candidate])
    after = json.loads(candidate.read_bytes())
    old, new = ({n["id"]:n for n in doc["nodes"]} for doc in (before,after))
    assert old.keys()==new.keys() and before["packageId"]==after["packageId"]
    assert [k for k in old if old[k]!=new[k]] == [node["id"]]
    assert new[node["id"]]["attributes"]["name"] == "새이름"
    for program in (NAMES,pkg,candidate):
        assert run([exe,"run",program]).rstrip(b"\r\n") == b"e\xcc\x81"
    return {"sourceSha256":sha256(NAMES.read_bytes()).hexdigest(),"declarationId":node["id"],
            "beforeRevision":before["revision"],"afterRevision":after["revision"],"ids":len(new),
            "changedDeclarations":1,"resultUtf8":"65cc81"}


def language_boundaries(exe,image,folder):
    seed = (ROOT/"src/seed/words.inc").read_text(encoding="utf8")
    names = re.findall(r'"(\w+)"',re.search(r'kind_names\[\]=\{([^}]+)\}',seed)[1])
    pairs = dict(re.findall(r'\{"([a-z_]+)","([^"]+)"\}',seed.split("static const Alias aliases[]={")[1].split("};",1)[0]))
    text=[]
    for name in names:
        ko=pairs[name]
        for head in (ko,name,f"{ko}({name})",f"{name}({ko})",unicodedata.normalize("NFD",ko)):
            text.append(f"{len(text)+1} {head} place\n")
    sample=folder/"병기.omni"
    sample.write_bytes("".join(text).encode())
    alias=differential(exe,image,sample,folder)
    assert len(names)==19 and alias["rows"]==95 and len(alias["kinds"])==19
    # Place each boundary *inside* an individual token, including a UTF-8 scalar and paired punctuation.
    rawfile=folder/"body"
    markers = [b"1.5e-27",b"0b10_01",b"<=",b"::",b"return",b'"a\\u0301"',b'`a\\`b`',"각".encode()]
    splits=0
    for marker in markers:
        for i in range(1,len(marker)):
            rawfile.write_bytes(b"return "+b" "*(512-7-i)+marker)
            actual=body_check(image,rawfile,exe=exe)
            reference=run([PROBE,"--body",rawfile]).decode().splitlines()
            assert actual["status"]=="found" and len(actual["tokens"])==len(reference)
            for token,row in zip(actual["tokens"],reference,strict=True):
                _,kind,begin,end,line,value=row.split("\t")
                assert token=={"kind":kind,"begin":int(begin),"end":int(end),"line":int(line),"value":bytes.fromhex(value).decode()}
            splits+=1
    dense=b"return "+b","*8190
    rawfile.write_bytes(dense)
    actual=body_check(image,rawfile,exe=exe)
    assert len(actual["tokens"])==8191 and len(run([PROBE,"--body",rawfile]).splitlines())==8191
    rawfile.write_bytes(dense+b",")
    assert body_check(image,rawfile,exe=exe)=={"status":"error","code":"E_RESOURCE","byteOffset":len(dense),"line":1}
    return {"aliases":alias["rows"],"kinds":names,"chunkSplits":splits,"acceptedTokens":8191,"rejectedTokens":8192}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",type=Path)
    p.add_argument("--out",type=Path)
    args = p.parse_args()
    exe = args.exe.resolve()
    release = exe.name == "omnis.exe"
    stress = "stress" in exe.name
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        work = Path(temp)
        raw, pinned, package, image = (work/n for n in ("낱말.omni","고정.omni","원문낱말.ons","원문낱말.obc"))
        raw.write_bytes(source_bytes())
        pinned.write_bytes(pin(raw.read_text(encoding="utf8"),"bootstrap/source-lexer-16",0,True).encode())
        run([exe,"pack",package,pinned])
        run([exe,"build",package,image])
        run([exe,"check",image])
        trial=work/"fragment"
        trial.write_bytes('함수(function) "e\u0301"'.encode())
        receipts=[body_check(model,trial,exe=exe) for model in (raw,package,image)]
        assert receipts[0]==receipts[1]==receipts[2] and receipts[0]["declared"]["value"]=="é"
        cases = inspect_cases(exe,image,work) if not stress else {}
        paths = ([*sorted((ROOT/"examples").rglob("*.omni")), *sorted((ROOT/"src/bootstrap").glob("*.omni")), raw]
                 if release else [EXAMPLE])
        def evaluate(path):
            key = "assembled" if path == raw else path.relative_to(ROOT).as_posix()
            return key,differential(exe,image,path,work)
        with ThreadPoolExecutor(max_workers=4 if release else 1) as pool:
            files = dict(pool.map(evaluate,paths))
        edited = None
        boundaries = None
        if release:
            row,code=inspect(EXAMPLE,"1")
            assert code==0 and row["declared"]["value"]=="주함수" and row["tokens"][0]["raw"]=="함수"
            assert inspect(EXAMPLE,"1","0"*64)[0]["status"]=="stale" and inspect(EXAMPLE,"999")[0]["status"]=="missing"
            edited = checked_edits(exe,work)
            boundaries = language_boundaries(exe,image,work)
        result={"runtime":sha256(exe.read_bytes()).hexdigest(),"sourceSha256":sha256(raw.read_bytes()).hexdigest(),
                "moduleRevision":json.loads(package.read_bytes())["revision"],"probe":sha256(PROBE.read_bytes()).hexdigest(),
                "cases":cases,"files":files,"formsCompared":3,"rename":edited,"boundaries":boundaries}
        if args.out:
            args.out.mkdir(exist_ok=True,parents=True)
            for document in (package,image):
                (args.out/document.name).write_bytes(document.read_bytes())
            (args.out/"lexer.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
        print(f"PASS {exe.name}: {len(files)} source documents, {sum(f['rows'] for f in files.values())} statements, "
              f"{sum(f['tokens'] for f in files.values())} tokens")


if __name__ == "__main__":
    main()
