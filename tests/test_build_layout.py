"""Cross-check actual native compiler inputs, location queries and reader substitutions."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import shutil
import tempfile
from zipfile import ZipFile

from test_source_layout import BOM, EXAMPLE, PROBE, from_seed
from test_standalone_build import EXE, FILES, ROOT, STAGE, digest, execute
from review_build_layout import ARCHIVE, OUT

TOOL=STAGE/FILES[0]
STAMPED=ROOT/"output/source-layout-0.23/여러줄고정.omni"
PACKAGE=STAMPED.with_name("여러줄원본.ons")

def ok(*args):
    proc=execute(*args)
    assert not proc.returncode and not proc.stderr,(args,proc.stderr.decode(errors="replace"))
    return proc.stdout

def rejected(code,*args):
    proc=execute(*args)
    assert proc.returncode and code.encode() in proc.stderr and not proc.stdout,(code,args,proc.stderr,proc.stdout[:90])
    return proc.stderr.decode().strip()

def compare(source):
    data=source.read_bytes()
    expected=from_seed(source)
    actual=json.loads(ok(TOOL,"locate",source))
    assert actual["fileSha256"]==sha256(data).hexdigest() and actual["coordinates"]=="file"
    rows=actual["statements"]
    assert len(rows)==len(expected["rows"]) and rows
    for r,ref in zip(rows,expected["rows"]):
        pos=ref["position"]
        path="-".join(map(str,pos["path"]))
        assert (r["path"],r["line"],r["numberAt"],r["byteRange"])==(
            path,pos["line"],pos["numberAt"],[pos["begin"],pos["end"]]),(source,r,ref)
        if ref["parentAt"] is None:
            assert "parent" not in r
        else:
            assert r["parent"]["numberAt"]==ref["parentAt"] and r["parent"]["path"]==path.rsplit("-",1)[0]
        assert "text" not in r
    chosen=list(dict.fromkeys(r["path"] for r in (rows[-1],rows[0],rows[len(rows)//2])))
    selected=json.loads(ok(TOOL,"locate",source,*chosen,"--expect-sha256",actual["fileSha256"]))["statements"]
    assert [r["path"] for r in selected]==chosen
    index={r["path"]:r for r in rows}
    for r in selected:
        a,b=r["byteRange"]
        assert r.pop("text").encode()==data[a:b] and r==index[r["path"]]
    return {"sha256":actual["fileSha256"],"nodes":len(rows),"bytes":len(data),"selected":len(chosen)}

def diagnostic_cases(work,previous):
    head=b"1 function main\n1-1 output integer\n1-2 return "
    bad={"zero":b"0 return 1","oversized":b"1000001 return 1","delimiter":b"1return 0",
         "missing":b"1 function main\n9-1 output integer\n","duplicate":head+b"1\n1 function f\n",
         "truncated":head+b'("x\n',"extra":head+b"1)","nested":head+b"([1)]",
         "depth":b"1-"*16+b"1 return 0","groups":head+b"("*129+b"1"+b")"*129,
         "nul":head+b'"x\0y"',"double-bom":BOM+BOM+head+b"1","bom-middle":head+b"1\n"+BOM+b"2 return 1",
         "unicode":head+b'"'+b"x"*(510-len(head))+b"\xf0\x90\x80"+b'"',
         "header":b'@package "bad" {}\n'+head+b"1",
         "unknown":BOM+head.replace(b"\n",b"\r\n")+"(\r\n   미정의 + 1\r\n)".encode(),
         "type":head+b'(\n"wrong"\n)',"output":head.replace(b"output",b"wrong")+b"0",
         "pinned-type":STAMPED.read_bytes().replace(b':20,',b':"x",',1),
         "multiline-missing":EXAMPLE.read_bytes().replace("더하기(".encode(),"없는함수(".encode(),1)}
    result={}
    for name,data in bad.items():
        src=work/(name+".omni")
        src.write_bytes(data)
        dest=work/"rejected.obc"
        oracle=execute(previous,"build",src,dest)
        assert oracle.returncode and not dest.exists(),name
        for exe in [TOOL,EXE]:
            actual=execute(exe,"build",src,dest)
            assert (actual.returncode,actual.stderr)==(oracle.returncode,oracle.stderr),(name,actual.stderr,oracle.stderr)
            assert not actual.stdout and not dest.exists()
        result[name]={"status":oracle.returncode,"diagnostic":oracle.stderr.decode().strip().replace(str(src),"<input>")}
    return result

def faulty_readers(work):
    source=(STAGE/"contracts.omni").read_text(encoding="utf8")
    # A custom checker that rejects valid text proves the build actually calls
    # the reader. Substituting a wrong, but existing, parent tests the join.
    variants={
        "refuse":("524-6 반환 성공(구조표(header:layout.header,rows:rows,bytes:state.bytes))",
                  '524-6 반환 실패(원문오류(code:"E_READER_TEST",byteOffset:0,line:1))',"E_READER_TEST"),
        "wrong-line":("line:layout.firstLine)","line:layout.firstLine+1)","E_LAYOUT_PROFILE"),
        "wrong-path":("524-5-3 바꾸기 대상:rows 값:목록.추가(rows,구조문장(position:pending.position,parentAt:parentAt))",
                      "524-5-3 조건 값:pending.position.numberAt=0\n524-5-3-1 참일때\n"
                      "524-5-3-1-1 바꾸기 대상:rows 값:목록.추가(rows,구조문장(position:묶음.복사(pending.position,path:[1,3]),parentAt:parentAt))\n"
                      "524-5-3-2 거짓일때\n524-5-3-2-1 바꾸기 대상:rows 값:목록.추가(rows,구조문장(position:pending.position,parentAt:parentAt))",
                      "E_LAYOUT_PROFILE"),
        "wrong-parent":("바꾸기 대상:parentAt 값:있음(offset)","바꾸기 대상:parentAt 값:있음(0)","E_LAYOUT_PROFILE"),
        "wrong-size":("rows:rows,bytes:state.bytes))","rows:rows,bytes:state.bytes+1))","E_BIND_PROFILE"),
        "missing-entry":("527 함수 확인된조각","527 함수 다른조각","E_NAME"),
    }
    result={}
    for name,(a,b,code) in variants.items():
        src=work/f"changed-{name}.omni"
        assert source.count(a)==1,(name,source.count(a))
        src.write_bytes(source.replace(a,b).encode())
        image=src.with_suffix(".obc")
        ok(EXE,"build",src,image)
        dest=work/f"candidate-{name}.obc"
        message=rejected(code,TOOL,"build",EXAMPLE,dest,"--checker",image)
        assert not dest.exists()
        result[name]=message.replace(str(work),"<work>").replace(str(ROOT),"<root>")
    return result

def mapping(work):
    indexed={}
    for source in [EXAMPLE,STAMPED,STAGE/"generator.omni",STAGE/"contracts.omni"]:
        indexed[source.name]=compare(source)
    src=work/"local.omni"
    head=b"1 function main\n1-1 output text\n1-2 return "
    variants={"bom-lines":BOM+b"  \t\r\n"+EXAMPLE.read_bytes().replace(b"\n",b"\r\n  \t"),
              "parent-zero":head+b'"abc"', "escaped":head+'"한글\\\"[(\n🍜)]"'.encode(),
              "header-bom":BOM+STAMPED.read_bytes().replace(b"\n",b"\r\n"),
              "space":b"\n\n  1 function main \r\n \t1-1 output integer\n\n\t1-2 return (\n   41+1\n)\n  ",
              "wide":b"1000000 function main\n1000000-1 output integer\n1000000-1000000 return 42"}
    for marker in ("한".encode(),"🍜".encode(),b'\\"',b'\\\\'):
        for split in range(1,len(marker)):
            variants[f"{marker.hex()}-{split}"]=head+b'"'+b"x"*(511-split-len(head))+marker+b'[(\n)]"'
    for name,content in variants.items():
        src.write_bytes(content)
        indexed[name]=compare(src)
        a,b=work/(name+"-old.obc"),work/(name+"-current.obc")
        ok(EXE,"build",src,a)
        ok(TOOL,"build",src,b)
        assert a.read_bytes()==b.read_bytes()
    # Exactly 4,096 valid statements, with all 3,072 children before the
    # 1,024 corresponding parents, and the order of siblings randomized.
    children=[f"{i}-{j} {body}\n" for i in range(1,1025)
              for j,body in enumerate(("input a type:integer","output integer","return a"),1)]
    Random(93).shuffle(children)
    src.write_bytes(("".join(children)+"".join(f"{i} function f{i}\n" for i in range(1024,0,-1))).encode())
    indexed["forward-parents"]=compare(src)
    assert indexed["forward-parents"]["nodes"]==4096
    ref,actual=work/"many-ref.obc",work/"many.obc"
    ok(EXE,"build",src,ref)
    ok(TOOL,"build",src,actual)
    assert ref.read_bytes()==actual.read_bytes() and ok(TOOL,"run",actual,"f1024","--arg","42").strip()==b"42"
    src.write_bytes(src.read_bytes()+b"900000 function extra\n")
    dest=work/"overflow.obc"
    assert rejected("E_RESOURCE",TOOL,"build",src,dest)==rejected("E_RESOURCE",EXE,"build",src,dest)
    assert not dest.exists()
    return indexed

def identity(work):
    raw=json.loads(ok(TOOL,"locate",STAMPED,"1-2"))["statements"][0]
    uid=raw["id"]
    view=json.loads(ok(TOOL,"locate",PACKAGE,uid,"--expect-sha256",digest(PACKAGE)))
    row,=view["statements"]
    assert row["id"]==uid and view["revision"]==json.loads(PACKAGE.read_bytes())["revision"]
    assert view["coordinates"]=="decoded-omni" and view["fileSha256"]==digest(PACKAGE)
    assert row["parent"]["id"]==raw["parent"]["id"] and row["byteRange"]!=raw["byteRange"]
    assert row==json.loads(ok(TOOL,"locate",PACKAGE,row["path"]))["statements"][0]
    before=PACKAGE.read_bytes()
    candidate=work/"changed.ons"
    ok(TOOL,"patch",PACKAGE,view["revision"],candidate,uid,"value","더하기(left:20,right:23)")
    after=json.loads(ok(TOOL,"locate",candidate,uid))
    assert after["statements"][0]["id"]==uid and after["revision"]!=view["revision"]
    assert after["decodedSha256"]!=view["decodedSha256"]
    for item,answer in ((PACKAGE,b"42"),(candidate,b"43")):
        out=work/(item.stem+".obc")
        ok(TOOL,"build",item,out)
        assert ok(TOOL,"run",out).strip()==answer
    rejected("E_REVISION",TOOL,"locate",candidate,uid,"--expect-sha256",digest(PACKAGE))
    rejected("E_REVISION",TOOL,"patch",candidate,view["revision"],work/"stale.ons",uid,"value","0")
    assert not (work/"stale.ons").exists()
    rejected("E_ID",TOOL,"locate",PACKAGE,uid,row["path"])
    rejected("E_ID",TOOL,"locate",PACKAGE,uid,"999999")
    rejected("E_ARGUMENT",TOOL,"locate",PACKAGE,uid,"--expect-sha256","abc")
    assert before==PACKAGE.read_bytes()
    return {"id":uid,"original":raw,"decoded":row,"before":view["revision"],"after":after["revision"],
            "values":[42,43],"duplicateUnknownAndStaleRejected":True}

def main(out):
    out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        work=Path(tmp)
        old=work/"old"
        old.mkdir()
        with ZipFile(ARCHIVE) as z:
            for name in FILES:
                (old/name).write_bytes(z.read(name))
        a,b=work/"a.obc",work/"b.obc"
        ok(old/FILES[0],"build",EXAMPLE,a)
        ok(TOOL,"build",EXAMPLE,b,"--checker",old/"contracts.obc")
        assert a.read_bytes()==b.read_bytes()
        # A default checker missing the reader must fail, never silently downgrade.
        incomplete=work/"missing"
        incomplete.mkdir()
        for n in FILES:
            shutil.copyfile((old if n=="contracts.obc" else STAGE)/n,incomplete/n)
        rejected("E_NAME",incomplete/FILES[0],"build",EXAMPLE,work/"missing.obc")
        assert not (work/"missing.obc").exists()
        result={"toolSha256":{n:digest(STAGE/n) for n in FILES},"seed":digest(EXE),"probe":digest(PROBE),
                "explicitPreviousChecker":True,"defaultMissingRejected":True}
        result["errors"]=diagnostic_cases(work,old/FILES[0])
        result["mutations"]=faulty_readers(work)
        result["identity"]=identity(work)
        result["locations"]=mapping(work)
        result["overLimitRejected"]=True
        (out/"locations.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS",len(result["errors"]),"diagnostics,",len(result["mutations"]),"mutants,",
              sum(i["nodes"] for i in result["locations"].values()),"locations")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=OUT)
    main(parser.parse_args().out)
