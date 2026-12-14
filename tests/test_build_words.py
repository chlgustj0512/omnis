"""Black-box checks of the actual native reader, including its handoff to the plan generator."""
from hashlib import sha256
import argparse
import json
from pathlib import Path
import tempfile
from zipfile import ZipFile

from test_standalone_build import FILES, ROOT, STAGE, EXE, execute, digest
from test_build_layout import TOOL, ok, rejected, STAMPED
from test_source_lexer import seed_document, NAMES, PROBE
from source_fixture import pin

OUT=ROOT/"output/build-words-0.23"
PRIOR=ROOT/"output/build-layout-0.23/OMNIS_문장위치_Windows-x64.zip"

def previous(work):
    folder=work/"previous"
    folder.mkdir()
    with ZipFile(PRIOR) as z:
        for n in FILES:
            (folder/n).write_bytes(z.read(n))
    return folder/FILES[0]

def reference(path):
    oracle,valid=seed_document(path)
    assert valid,path
    detailed=json.loads(ok(TOOL,"locate",path,"--tokens"))
    small=json.loads(ok(TOOL,"locate",path,"--declaration"))
    assert detailed["fileSha256"]==small["fileSha256"]==digest(path)
    count=names=0
    for row,actual,brief in zip(oracle,detailed["statements"],small["statements"],strict=True):
        assert row["tokens"]==actual.pop("tokens"),(path,row["label"])
        assert actual==brief and "text" not in actual
        assert actual["path"]==row["label"] and actual["kind"]==row["kind"]
        assert actual["headEnd"]==row["headEnd"] and actual["line"]==row["line"]
        assert actual["declared"]==(row["declared"] or {"state":"none"}),(path,row["label"])
        count+=len(row["tokens"])
        names+=row["declared"] is not None
    return {"sha256":digest(path),"statements":len(oracle),"tokens":count,"declarations":names}

def named_program(work,out):
    # Decomposed spelling is significant in data, canonical in a declaration.
    raw=json.loads(ok(TOOL,"locate",NAMES,"--tokens","2","2-1","1-2","2-3"))["statements"]
    assert raw[0]["declared"]["value"]=="Café" and raw[0]["tokens"][-1]["value"]=="Cafe\u0301"
    assert raw[1]["declared"]["value"]=="함수" and raw[3]["declared"]=={"state":"none"}
    assert [t["value"] for t in raw[2]["tokens"] if t["kind"]=="string"]==["e\u0301"]
    src,pkg,new=(work/n for n in ("이름고정.omni","이름과글자.ons","변경후.ons"))
    src.write_bytes(pin(NAMES.read_text(encoding="utf8"),"words-identity",0,True).encode())
    ok(TOOL,"pack",pkg,src)
    original=pkg.read_bytes()
    view=json.loads(ok(TOOL,"locate",pkg,"--declaration"))
    match,=[s for s in view["statements"] if s["declared"].get("value")=="Café"]
    uid=match["id"]
    compact=json.loads(ok(TOOL,"locate",pkg,"--declaration",uid,"--expect-sha256",digest(pkg)))
    assert compact["statements"]==[match]
    ok(TOOL,"patch",pkg,view["revision"],new,uid,"name","새이름")
    before,after=map(json.loads,[original,new.read_bytes()])
    n0,n1=({n["id"]:n for n in obj["nodes"]} for obj in (before,after))
    assert before["packageId"]==after["packageId"] and n0.keys()==n1.keys()
    assert [k for k in n0 if n0[k]!=n1[k]]==[uid] and n1[uid]["attributes"]["name"]=="새이름"
    assert json.loads(ok(TOOL,"locate",new,"--tokens",uid))["statements"][0]["declared"]["value"]=="새이름"
    rejected("E_REVISION",TOOL,"locate",new,"--declaration",uid,"--expect-sha256",digest(pkg))
    rejected("E_REVISION",TOOL,"patch",new,view["revision"],work/"no.ons",uid,"name","또다른이름")
    rejected("E_ARGUMENT",TOOL,"locate",pkg,"--tokens","--declaration",uid)
    assert pkg.read_bytes()==original and not (work/"no.ons").exists()
    runs={}
    for k,path in enumerate((NAMES,pkg,new)):
        obc=work/f"run-{k}.obc"
        receipt=json.loads(ok(TOOL,"build",path,obc,"--stats"))
        assert receipt["wordRestores"] and receipt["wordReads"]+receipt["wordReuses"]==7
        value=ok(TOOL,"run",obc).rstrip(b"\r\n")
        assert value==b"e\xcc\x81"
        runs[path.name]={"bytesHex":value.hex(),"obc":digest(obc),"stats":receipt}
    for f in (pkg,new):
        (out/f.name).write_bytes(f.read_bytes())
    return {"id":uid,"before":before["revision"],"after":after["revision"],"changedNodes":1,
            "source":raw,"runs":runs,"staleRejected":True}

def strings(work,old):
    src=work/"strings.omni"
    prefix=b'1 function main\n1-1 output text\n1-2 return "'
    cases={"ascii32768":b"a"*32768,"korean":("한글🍜e\u0301"*3500).encode(),
           "multiline":b'\\n\\t\\u0041\\"\\\\\n'*2500,
           "tail":b"A"*4095+b"\\u0041"+b"Z"*4096}
    # A chunk starts at the first keyword. Place each split at the second
    # 512-byte boundary, when the previous fragment is already retained.
    for marker in ["한".encode(),"🍜".encode(),b'\\"',b'\\\\',b'\\uAC01']:
        for split in range(1,len(marker)):
            cases[marker.hex()+"-"+str(split)]=b"x"*(1024-len(b'return "')-split)+marker+b"z"*1100
    record={}
    for k,(name,text) in enumerate(cases.items()):
        src.write_bytes(prefix+text+b'"\n')
        a,b=work/f"old-{k}.obc",work/f"fresh-{k}.obc"
        ok(EXE,"build",src,a)
        ok(TOOL,"build",src,b)
        assert a.read_bytes()==b.read_bytes(),name
        answer=ok(TOOL,"run",b)
        assert answer==ok(EXE,"run",a)
        item={"payloadBytes":len(text),"obc":digest(b),"stdout":sha256(answer).hexdigest()}
        if k<3:
            prev=execute(old,"build",src,work/f"prior-{k}.obc")
            item["previousExit"]=prev.returncode
            item["previousError"]=prev.stderr.decode().strip()
            if k==0: assert prev.returncode==3 and b"E_RESOURCE" in prev.stderr and not (work/f"prior-{k}.obc").exists()
        record[name]=item
    # Two separate long literals, a physical LF, plus a second incomplete
    # quote in the very chunk that closes the first.
    src.write_bytes(b'1 function main\n1-1 output boolean\n1-2 return "'+b"x"*2183+b'\n" = "'+b"x"*2183+b'\n"\n')
    reference(src)
    a,b=work/"pair-seed.obc",work/"pair.obc"
    ok(EXE,"build",src,a);ok(TOOL,"build",src,b)
    assert a.read_bytes()==b.read_bytes()
    broken={}
    for k,bad in enumerate([b"\\z",b"\\u123J",b"\\uD800",b"\\u0000",b"\\uAC",b"\xf4\x90\x80\x80"]):
        src.write_bytes(prefix+b"z"*(2047-len(b'return "'))+bad+b'"\n')
        dest=work/"must-not-exist.obc"
        p,q=(execute(tool,"build",src,dest) for tool in (EXE,TOOL))
        assert p.returncode and (q.returncode,q.stderr)==(p.returncode,p.stderr) and not dest.exists(),(bad,p.stderr,q.stderr)
        broken[bad.hex()]=p.stderr.decode().strip().replace(str(src),"<input>")
    return {"valid":record,"twoStrings":digest(b),"errors":broken}

def generator_probes(work):
    base=(STAGE/"generator.omni").read_text(encoding="utf8")
    src=work/"probe.omni"
    src.write_bytes(b"1 function main\n1-1 output integer\n1-2 return 42\n")
    variants={
      "refuse":("32-5 반환 제목읽기(tokens:tokens,offset:0,firstLine:1)",
                '32-5 반환 실패(낱말오류(code:"E_WORD_TEST",byteOffset:0,line:1))',"E_WORD_TEST"),
      "declared":("선언이름(begin:t.begin,end:t.end,spelling:t.spelling)",
                  "선언이름(begin:t.begin+1,end:t.end,spelling:t.spelling)","E_LEX_PROFILE"),
      "number":('22-13 반환 성공(조각(next:end,kind:kind,data:data))',
                '22-13 조건 값:kind="number"\n22-13-1 참일때\n22-13-1-1 반환 성공(조각(next:end,kind:kind,data:[52,51]))\n22-13-2 거짓일때\n22-14 반환 성공(조각(next:end,kind:kind,data:data))',"E_LEX_PROFILE"),
      "shape":("24-2 칸 end 종류:정수","24-2 칸 end 종류:정수\n24-5 칸 other 종류:선택<정수>","E_GENERATOR_PROFILE"),
      "reuse":("721-7 조건 값:hasExpression",
               '721-7 조건 값:hasExpression 그리고 목록.길이(state.pending)=0 그리고 목록.길이(state.tokens)=2',None)}
    checks={}
    for name,(marker,replace,code) in variants.items():
        f=work/(name+".omni")
        assert base.count(marker)==1,(name,base.count(marker))
        f.write_bytes(base.replace(marker,replace).encode())
        image=f.with_suffix(".obc")
        ok(EXE,"build",f,image)
        output=work/(name+"-out.obc")
        args=[TOOL,"build",src,output,"--generator",image]
        if code:
            rejected(code,*args)
            assert not output.exists()
        else:
            ok(*args)
            assert ok(TOOL,"run",output).strip()==b"42"
        checks[name]=code or "checked words consumed with empty pending bytes"
    return checks

def scope_test(work):
    text="""1 function main
1-1 output integer
1-2 return f(a:41)+g(a:1)
2 function f
2-1 input a type:integer
2-2 output integer
2-3 return a

3 function g
3-1 input a type:integer
3-2 output integer
3-3 return a
"""
    src=work/"scopes.omni"
    src.write_bytes(text.encode())
    reference(src)
    dest=work/"scopes.obc"
    result=json.loads(ok(TOOL,"build",src,dest,"--stats"))
    assert result["wordReads"]==7 and result["wordReuses"]==4 and result["wordRestores"]==2,result
    assert ok(TOOL,"run",dest).strip()==b"42"
    src.write_bytes(text.replace("3-1 input a","3-1 input b").replace("g(a:1)","g(b:1)").encode())
    target=work/"wrong-scope.obc"
    p,q=(execute(exe,"build",src,target) for exe in (EXE,TOOL))
    assert p.returncode and b"[3-3]" in p.stderr and p.stderr==q.stderr and not target.exists(),(p.stderr,q.stderr)
    return {"stats":result,"value":42,"differentBinding":q.stderr.decode().strip().replace(str(src),"<input>")}

def main(out):
    out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        work=Path(tmp)
        result={"toolSha256":{k:digest(STAGE/k) for k in FILES},"probe":digest(PROBE),"prior":digest(PRIOR)}
        result["scope"]=scope_test(work)
        result["identity"]=named_program(work,out)
        result["generatorTests"]=generator_probes(work)
        result["strings"]=strings(work,previous(work))
        files=[NAMES,STAMPED,STAGE/"contracts.omni",STAGE/"generator.omni",ROOT/"examples/files/여러줄원문.omni"]
        result["documents"]={f.name:reference(f) for f in files}
        result["total"]={k:sum(row[k] for row in result["documents"].values()) for k in ("statements","tokens","declarations")}
        (out/"words.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
        print("PASS native source comparison",result["total"],"plus stream, bindings and plan handoff")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=OUT)
    main(p.parse_args().out)
