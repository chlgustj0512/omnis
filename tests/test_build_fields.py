"""Compare the native Omnis field reader with the seed's actual edit spans."""
from collections import Counter
from pathlib import Path
import argparse
import json
import shutil
import tempfile
from zipfile import ZipFile

from test_build_words import FILES, ROOT, STAGE, EXE, TOOL, ok, rejected, execute, digest, pin
from source_fixture import fixed_id

OUT=ROOT/"output/build-fields-0.23"
PROBE=ROOT/"build/omnis-field-probe.exe"
EXAMPLE=ROOT/"tests/기본점수.omni"
PRIOR=ROOT/"output/build-words-0.23/OMNIS_낱말과선언_Windows-x64.zip"
LABELS=dict(zip("name type value target pattern mode items count test module visibility".split(),
                "이름 종류 값 대상 패턴 방식 모음 횟수 조건값 모듈 범위".split(),strict=True))

def previous(work):
    folder=work/"previous"
    folder.mkdir()
    with ZipFile(PRIOR) as z:
        for name in FILES:
            (folder/name).write_bytes(z.read(name))
    return folder/FILES[0]

def compare(path,distribution,kinds):
    expected={}
    for line in ok(PROBE,path).decode().splitlines():
        key,name,*offsets=line.split("\t")
        if not offsets:
            assert key not in expected
            expected[key]=(name,[])
        else:
            begin,end,implicit,label,stop=map(int,offsets)
            expected[key][1].insert(0,(name,begin,end,bool(implicit),label,stop))
    data=json.loads(ok(TOOL,"locate",path,"--fields"))
    assert data["fileSha256"]==digest(path)
    raw=path.read_bytes()
    decoded={}
    if data["coordinates"]=="decoded-omni":
        assert json.loads(raw)["revision"]==data["revision"]
        paths=list(expected)
        for j in range(0,len(paths),80):
            rows=json.loads(ok(TOOL,"locate",path,*paths[j:j+80]))["statements"]
            decoded.update({r["path"]:r for r in rows})
    else:
        assert data["coordinates"]=="file" and path.suffix==".omni"
    count=implicit_count=0
    for row in data["statements"]:
        key=row["path"]
        kind,ref=expected.pop(key)
        assert kind==row["kind"]
        kinds[kind]+=1
        if decoded:
            assert row["id"]==decoded[key]["id"]
            raw=decoded[key]["text"].encode()
            base=decoded[key]["byteRange"][0]
        else:
            base=0
        for field,(name,begin,end,implicit,label,stop) in zip(row["fields"],ref,strict=True):
            assert field["key"]==name and field["byteRange"]==[begin,end],(path,key,field,ref)
            assert field["text"].encode()==raw[begin-base:end-base],(path,key)
            assert field["implicit"]==implicit and ("labelRange" in field)!=implicit
            if not implicit:
                assert field["labelRange"]==[label,stop],(path,key,field,ref)
                kr=LABELS[name]
                assert raw[label-base:stop-base].decode().replace(" ","") in {
                    name,kr,f"{kr}({name})",f"{name}({kr})",f"{kr}({kr})",f"{name}({name})"}
            count+=1
            implicit_count+=implicit
            distribution[name]+=1
    assert not expected
    return {"sha256":digest(path),"statements":len(data["statements"]),"fields":count,"implicit":implicit_count}

def focus(work,out):
    src=work/"점수.omni"
    uid=fixed_id("score/0/1-2")
    src.write_bytes(pin(EXAMPLE.read_text(encoding="utf8"),"score",0,True).encode())
    pkg=work/"기본점수.ons"
    dest=work/"변경후.ons"
    ok(TOOL,"pack",pkg,src)
    raw=pkg.read_bytes()
    before=json.loads(raw)
    def read(p,*args):
        return json.loads(ok(TOOL,"locate",p,*args,"--expect-sha256",digest(p)))
    rows=read(EXAMPLE,"--fields","1-2","1-3")["statements"]
    assert [f["key"] for f in rows[0]["fields"]]==["name","type","value"]
    expr,=rows[1]["fields"]
    assert expr["implicit"] and expr["text"]=="더하기(값:기본점수, 이름:2)"
    for k in ("name","type","value"):
        assert read(EXAMPLE,"--field",k,"1-2")==read(EXAMPLE,"--field",LABELS[k],"1-2")
    view=read(pkg,"--field","값",uid)
    single,=view["statements"]
    slot,=single["fields"]
    assert single["id"]==uid and slot["text"]=="40" and view["revision"]==before["revision"]
    assert slot==next(x for x in read(pkg,"--fields",uid)["statements"][0]["fields"] if x["key"]=="value")
    assert [r["path"] for r in read(EXAMPLE,"--field","값","1-3","1-2")["statements"]]==["1-3","1-2"]
    ok(TOOL,"patch",pkg,view["revision"],dest,uid,"value","41")
    final=read(dest,"--field","value",uid)
    assert final["statements"][0]["fields"][0]["text"]=="41"
    assert final["revision"]!=before["revision"]
    after=json.loads(dest.read_bytes())
    a,b=({n["id"]:n for n in group["nodes"]} for group in (before,after))
    assert before["packageId"]==after["packageId"] and a.keys()==b.keys()
    assert [k for k in a if a[k]!=b[k]]==[uid]
    bad=work/"forbidden.ons"
    rejected("E_REVISION",TOOL,"patch",dest,view["revision"],bad,uid,"value","42")
    rejected("E_REVISION",TOOL,"locate",dest,"--field","값",uid,"--expect-sha256",digest(pkg))
    rejected("E_FIELD",TOOL,"locate",EXAMPLE,"--field","value","1-2","1")
    rejected("E_FIELD",TOOL,"locate",EXAMPLE,"--field","typo","1")
    rejected("E_ARGUMENT",TOOL,"locate",pkg,"--field","type")
    rejected("E_ID",TOOL,"locate",pkg,"--field","값",uid,single["path"])
    rejected("E_FIELD",TOOL,"patch",pkg,view["revision"],bad,uid,"value","41 name:x")
    assert not bad.exists() and pkg.read_bytes()==raw
    for path,answer in [(EXAMPLE,b"42"),(pkg,b"42"),(dest,b"43")]:
        exe=work/(path.name+".obc")
        ok(TOOL,"build",path,exe)
        ok(TOOL,"check",exe)
        assert ok(TOOL,"run",exe).strip()==answer
    for f in (pkg,dest):
        (out/f.name).write_bytes(f.read_bytes())
    return {"id":uid,"before":view,"after":final,"original":rows,"changedNodes":1,
            "values":[42,43],"rejectedStaleAndPartial":True}

def faults(work):
    base=(STAGE/"generator.omni").read_text(encoding="utf8")
    marker="문장속성(key:key,label:label,first:first,after:pos)"
    changes={
      "wrongKey":(marker,marker.replace("key:key",'key:"value"'),"E_FIELD_PROFILE"),
      "missing":("635-11 반환 성공(slots)","635-11 반환 성공([])","E_FIELD_PROFILE"),
      "label":(marker,marker.replace("label:label","label:1"),"E_FIELD_PROFILE"),
      "overrun":(marker,marker.replace("after:pos","after:pos+1"),"E_GENERATOR_PROFILE"),
      "refuse":("636-4 반환 속성나누기(tokens:head.tokens,kind:head.kind,start:5)",
                '636-4 반환 실패(낱말오류(code:"E_SLOT_TEST",byteOffset:0,line:1))',"E_SLOT_TEST"),
      "shape":("630-4 칸 after 종류:정수","630-4 칸 after 종류:정수\n630-6 칸 added 종류:선택<글자>","E_GENERATOR_PROFILE")}
    simple=work/"single.omni"
    simple.write_bytes(b"1 function main\n1-1 output integer\n1-2 return 42\n")
    for name,(target,change,error) in changes.items():
        assert base.count(target)==1
        src=work/(name+".omni")
        src.write_bytes(base.replace(target,change).encode())
        image=src.with_suffix(".obc")
        ok(EXE,"build",src,image)
        bad=work/(name+"-out.obc")
        rejected(error,TOOL,"build",simple if name=="label" else EXAMPLE,bad,"--generator",image)
        assert not bad.exists()
    # Only the prevalidated slice may reach expression lowering. Force it to
    # reject, and in a separate image make reparsing the whole statement fail.
    for name,line,must_reject in [("fast", "645-3-2-1",True), ("reparse","645-3-1-1",False)]:
        target,=[v for v in base.splitlines() if v.startswith(line+" ")]
        src=work/(name+".omni")
        src.write_bytes(base.replace(target,line+' 반환 실패(낱말오류(code:"E_SLICE_TEST",byteOffset:0,line:1))').encode())
        image=src.with_suffix(".obc")
        ok(EXE,"build",src,image)
        output=work/(name+"-out.obc")
        args=[TOOL,"build",EXAMPLE,output,"--generator",image]
        if must_reject:
            rejected("E_SLICE_TEST",*args)
            assert not output.exists()
        else:
            ok(*args)
            assert ok(TOOL,"run",output).strip()==b"42"
    prior=previous(work)
    old=prior.parent/"generator.obc"
    compiled=work/"legacy.obc"
    ok(TOOL,"build",EXAMPLE,compiled,"--generator",old)
    assert ok(TOOL,"run",compiled).strip()==b"42"
    for f in FILES:
        if f!=old.name:
            shutil.copyfile(STAGE/f,prior.parent/f)
    bad=work/"unapproved.obc"
    rejected("E_GENERATOR_PROFILE",prior,"build",EXAMPLE,bad)
    assert not bad.exists()
    return {**{k:v[2] for k,v in changes.items()},"legacy":"explicit only","verifiedSlice":"required","reparse":"not invoked"}

def diagnostics(work):
    body=EXAMPLE.read_text(encoding="utf8")
    result={}
    for name,part,change in [
        ("duplicate","값(value):40","값:40 value:7"),("missing","값(value):40",""),
        ("unknown","종류(type):정수","sort:정수"),("wrong","종류(type):정수","모듈:x"),
        ("pair","값(value):40","값(name):40"),("name","이름(name):기본점수","이름:42"),
        ("id","출력 정수",'출력 정수 @id:"bad"'),("empty","값(value):40","값:"),
        ("tail","값(value):40","값:40 junk"),("visibility","주함수","주함수 범위:공개"),
        ("type","출력 정수","출력 목록<정수"),("mode","1-3 반환","1-4 반복 방식:계속 횟수:5\n1-3 반환")]:
        path=work/(name+"-diag.omni")
        path.write_bytes(body.replace(part,change).encode())
        dest=work/(name+"-diag.obc")
        a,b=(execute(tool,"build",path,dest) for tool in (EXE,TOOL))
        assert a.returncode and b.returncode and a.stderr==b.stderr and not dest.exists(),(name,a.stderr,b.stderr)
        result[name]=a.stderr.decode().strip().replace(str(path),"<input>")
    return result

def main(out):
    out.mkdir(exist_ok=True,parents=True)
    result={"toolSha256":{f:digest(STAGE/f) for f in FILES},"probe":digest(PROBE),"previous":digest(PRIOR)}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        result["focus"]=focus(work,out)
        result["faults"]=faults(work)
        result["diagnostics"]=diagnostics(work)
        cases={
            "call":'1 함수 주함수\n1-1 출력 정수\n1-2 호출 기록()\n1-3 반환 42\n2 함수 기록\n2-1 출력 정수\n2-2 반환 0\n',
            "id-before":'1 함수 @id:"'+fixed_id("before")+'" 주함수\n1-1 출력 정수\n1-2 반환 42\n',
            "mixed":'1 함수(function) 범위(visibility):공개(public) 모듈(module):m 이름:주함수\n1-1 출력 정수\n1-2 반환 42\n',
            "text":'1 함수 주함수\r\n1-1 출력 글자\r\n1-2 반환 "이름:다른값\r\n값:좌표"\r\n',
            "nested":'1 function main\n1-1 output integer\n1-2 const type:option<integer> value:some(40) name:x\n1-3 match x\n1-3-1 case 패턴(pattern):some(v)\n1-3-1-1 return v+2\n1-3-2 case none\n1-3-2-1 return 0\n',
            "loop":'1 function main\n1-1 output integer\n1-2 loop mode:forever @id:"'+fixed_id("loop")+'"\n1-2-1 break target:@"'+fixed_id("loop")+'"\n1-3 return 42\n'}
        corpus=json.loads((ROOT/"output/build-words-0.23/regression/corpus.json").read_bytes())
        files={k:ROOT/k for k in corpus["byteIdentical"]}
        for path in (STAGE/"generator.omni",STAGE/"contracts.omni",EXAMPLE,out/"기본점수.ons",out/"변경후.ons"):
            files[path.name]=path
        for name,body in cases.items():
            f=work/(name+".omni")
            f.write_bytes(b"\xef\xbb\xbf"+body.encode())
            files[f.name]=f
        dist,kinds=Counter(),Counter()
        docs={k:compare(p,dist,kinds) for k,p in files.items()}
        assert len(kinds)==19 and dist.keys()==LABELS.keys(),(kinds,dist)
        result.update({"documents":docs,"kinds":kinds,"labels":dist,
                       "total":{k:sum(r[k] for r in docs.values()) for k in ("statements","fields","implicit")}})
    (out/"fields.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",len(docs),"sources and packages",result["total"],"kinds",len(kinds),"keys",len(dist))

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=OUT)
    main(p.parse_args().out)
