"""Check expression types against the seed parser and nested input paths against package IDs."""
from collections import Counter
import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from zipfile import ZipFile

from test_build_types import (ROOT,STAGE,FILES,EXE,TOOL,PROBE,ok,execute,pin,digest,fixed_id,rejected,
                              OUT as PREVIOUS,EXAMPLE as TWO_POINTS)
from test_input_types import CLIENT

OUT=ROOT/"output/build-annotations-0.23"
PRIOR=PREVIOUS/"OMNIS_자료형과두좌표_Windows-x64.zip"
EXAMPLE=ROOT/"tests/연락처조회.omni"
EXPECTED='["내선 204", "등록된 연락처 없음", "확인 권한 없음", "서버 응답 없음"]'
CONTACT=fixed_id("contacts/0/3")
ISSUE=fixed_id("contacts/0/4")

def previous(work):
    folder=work/"previous"
    folder.mkdir()
    with ZipFile(PRIOR) as z:
        for name in FILES:
            (folder/name).write_bytes(z.read(name))
    return folder/FILES[0]

def compare(path):
    oracle=json.loads(ok(PROBE,path,"--expr-types"))
    data=json.loads(ok(TOOL,"locate",path,"--expr-types","--expect-sha256",digest(path)))
    assert data["fileSha256"]==digest(path)
    raw=path.read_bytes()
    if data["coordinates"]=="decoded-omni":
        assert json.loads(raw)["revision"]==data["revision"]
        raw=None
    rows={r["path"]:r for r in data["statements"]}
    assert rows.keys()==oracle.keys() and len(rows)==len(data["statements"])
    def location(d):
        other=rows[d["path"]]
        assert other["kind"]=="record" and other.get("id")==d.get("id")
        return other["path"]
    counts=Counter(statements=len(rows))
    for label,ref in oracle.items():
        e=rows[label]["expression"]
        if ref["state"]=="absent":
            assert e==ref
            continue
        assert e["state"]=="checked" and e["canonical"]==ref["canonical"] and e["field"]==ref["field"],(path,label,e,ref)
        assert e["byteRange"]==ref["span"]
        assert [location(d) for d in e["records"]]==[x for x in ref["shape"] if x[0].isdigit()]
        counts["expressions"]+=1
        if not e["annotations"]: counts["withoutAnnotation"]+=1
        if len(e["annotations"])>1: counts["multiple"]+=1
        prev=e["byteRange"][0]
        names=[]
        for a,b in zip(e["annotations"],ref["annotations"],strict=True):
            counts["annotationPlans"]+=1
            assert a["canonical"]==b["canonical"] and a["root"]==len(a["parts"])
            assert a["parts"][-1]["byteRange"]==b["span"]
            start,end=b["span"]
            assert prev<=start<end<=e["byteRange"][1]
            prev=end
            stack=[]; shape=[]; found=[]
            for i,part in enumerate(a["parts"],1):
                counts["annotationParts"]+=1
                begin,after=part["byteRange"]
                assert start<=begin<after<=end
                last=begin
                for child in part["children"]:
                    left,right=a["parts"][child-1]["byteRange"]
                    assert last<left<right<after and 0<child<i
                    last=right
                for child in reversed(part["children"]): assert stack.pop()==child
                stack.append(i)
                if part["key"]=="record":
                    decl=location(part["declaration"])
                    found.append([begin,after,part["pinned"],decl])
                    counts["annotationRecordUses"]+=1
                    counts["pins"]+=int(part["pinned"])
                    shape.append(decl)
                elif part["key"]=="size":
                    if raw: assert int(raw[begin:after])==part["value"]
                    shape.append("size/"+str(part["value"]))
                else: shape.append(part["key"])
            assert stack==[a["root"]] and shape==b["shape"],(path,label,shape,b)
            assert sorted(found)==sorted(b["names"])
            names.extend(found)
        assert sorted(names)==sorted(ref["names"]),(path,label,names,ref)
    return {"sha256":digest(path),**counts}

def build(work,p,key,expected=None):
    a=work/(key+"-seed.obc")
    b=work/(key+"-actual.obc")
    ok(EXE,"build",p,a)
    stats=json.loads(ok(TOOL,"build",p,b,"--stats"))
    assert a.read_bytes()==b.read_bytes()
    ok(TOOL,"check",b)
    if expected is not None:
        assert ok(TOOL,"run",b).decode().strip()==expected
    return {"obc":digest(b),"stats":stats,"value":expected}

def query(file,*args,func="표시",exe=TOOL):
    return json.loads(ok(exe,"inputs",file,func,*args))

def inspect_expression(file,*paths):
    return json.loads(ok(TOOL,"locate",file,"--expr-types",*paths))["statements"]

def check_demo(work,out):
    pkg=work/"연락처조회.ons"
    candidate=work/"연락처변경.ons"
    pinned=work/"주소.omni"
    pinned.write_bytes(pin(EXAMPLE.read_text(encoding="utf8"),"contacts",0,True).encode())
    ok(TOOL,"pack",pkg,pinned)
    base=pkg.read_bytes()
    before=query(pkg,"--paths")
    assert before["status"]=="ambiguous" and before["uses"]==before["candidates"]==2 and "target" not in before
    assert [(x["via"],x["recordModule"]) for x in before["paths"]]==[("ok/confirmed/some","연락"),("err","오류")]
    target=query(pkg,"--via","성공/확인/있음")
    assert target==query(pkg,"--via","ok/confirmed/some")==query(pkg,"--via","성공/confirmed/있음","--input","조회값")
    assert target["status"]=="unique" and target["target"]["id"]==CONTACT
    error=query(pkg,"--via","실패")
    assert error["target"]["id"]==ISSUE
    for args in (("--via","ok"),("--via","err/some"),("--via","direct"),("--input","다름"),("--module","없는모듈")):
        assert query(pkg,*args)["status"]=="missing"
    rev=target["revision"]
    updated=ok(TOOL,"patch",pkg,rev,candidate,CONTACT,"name","연락처정보").decode().strip()
    assert updated!=rev and pkg.read_bytes()==base
    a,b=[json.loads(x.read_bytes()) for x in (pkg,candidate)]
    assert b["revision"]==updated
    table=lambda d:{r["id"]:r for r in d["nodes"]}
    assert [k for k,n in table(a).items() if n!=table(b)[k]]==[CONTACT]
    table(a)[CONTACT]["attributes"]["name"]="연락처정보"
    a["revision"]=updated
    assert a==b
    after=query(candidate,"--paths","--expect-revision",updated)
    second=query(candidate,"--via","성공/confirmed/some")
    assert second["target"]["id"]==CONTACT and second["target"]["name"]=="연락처정보"
    assert query(candidate,"--via","err")["target"]==error["target"]
    source=inspect_expression(EXAMPLE,"1-2","1-3","1-4","2-1")
    assert source[0]["expression"]["canonical"]==source[1]["expression"]["canonical"]=="option<연락::정보>"
    assert source[2]["expression"]["canonical"]=="list<text>" and source[3]["expression"]=={"state":"absent"}
    assert source[2]["expression"]["annotations"][0]["canonical"]=="result<observation<option<연락::정보>>,오류::정보>"
    types=json.loads(ok(TOOL,"locate",EXAMPLE,"--type","1-2","1-3"))["statements"]
    for explicit,inferred in zip(source[:2],types,strict=True):
        expression=explicit["expression"]
        assert inferred["type"]["state"]=="inferred"
        assert expression["records"]==inferred["type"]["records"]==[expression["annotations"][0]["parts"][0]["declaration"]]
    detail={}
    for path,name in ((pkg,"정보"),(candidate,"연락처정보")):
        ids=[fixed_id("contacts/0/"+label) for label in ("1-2","1-3","1-4")]
        lines=inspect_expression(path,*ids)
        refs=[part["declaration"] for line in lines for ann in line["expression"]["annotations"]
              for part in ann["parts"] if part["key"]=="record"]
        assert {d["id"]:d["name"] for d in refs}=={CONTACT:name,ISSUE:"정보"}
        detail[path.name]=Counter(d["id"] for d in refs)
    assert detail[pkg.name]==detail[candidate.name]
    rejected("E_REVISION",TOOL,"inputs",candidate,"표시","--expect-revision",rev)
    rejected("E_REVISION",TOOL,"locate",candidate,"--expr-types",ids[0],"--expect-sha256",digest(pkg))
    rejected("E_ID",TOOL,"locate",candidate,"--expr-types",ids[0],ids[0])
    rejected("E_PACKAGE",TOOL,"inputs",EXAMPLE,"표시")
    for flags in (("--via","ok//some"),("--via","ok/"),("--via","direct/err"),("--via","알수없음"),
                  ("--via","some/"*32+"some"),("--via","실패","--via","성공"),("--paths","--paths"),("--input",)):
        rejected("E_ARGUMENT",TOOL,"inputs",pkg,"표시",*flags)
    rejected("E_REVISION",TOOL,"patch",candidate,rev,work/"stale.ons",ISSUE,"name","오류정보")
    assert not (work/"stale.ons").exists()
    def run(*args):
        return subprocess.run([sys.executable,"-X","utf8",CLIENT,pkg,"표시","--rename","연락처정보",*args],
                              capture_output=True,timeout=30)
    view=json.loads(run("--via","성공/확인/있음","--paths").stdout)
    dest=work/"preview.ons"
    for flags in (("--via","실패"),("--via","성공/확인/있음","--input","조회값"),()):
        fail=run(*flags,"--expect-window",view["window"],"--out",dest)
        assert fail.returncode and b"E_STALE" in fail.stderr and not dest.exists()
    assert run("--via","성공/확인/있음","--expect-window",view["window"],"--out",dest).returncode==0
    assert dest.read_bytes()==candidate.read_bytes()
    result={p.name:build(work,p,"demo"+str(k),EXPECTED) for k,p in enumerate((EXAMPLE,pkg,candidate))}
    for p in (pkg,candidate): (out/p.name).write_bytes(p.read_bytes())
    return {"before":before,"after":after,"target":target,"untouched":error,"outputs":result,"source":source,
            "pinnedCounts":detail,"changedNodes":1,"wrongRevisionRejected":True,"windowRejections":3}

def make(work,name,body):
    p=work/(name+".omni")
    p.write_bytes(b"\xef\xbb\xbf"+body.replace("\n","\r\n").encode())
    return p

def program(out,expr):
    return f"1 function main\n1-1 output {out}\n1-2 return {expr}\n"

def inputs(work):
    uid=fixed_id("inline-alias")
    fixtures={
      "multiple":program("list<option<integer>>","list<option<integer>>.of(option<integer>.some(1),option<integer>.none())"),
      "onlyCompare":program("boolean","(1 < 2) and (4 > 3)"),
      "looksTyped":program("text",'"option<integer>.none()"'),
      "reinterpreted":program("bits<8>","bits<8>.reinterpret(signed<8>.of(-1))"),
      "array":program("array<option<integer>,2>","array<option<integer>,2>.of(option<integer>.none(),some(7))"),
      "pinned":program("option<Real::R>",f'option<old::alias@"{uid.upper()}">.none()')+
              f'2 record R module:Real visibility:public @id:"{uid}"\n2-1 field id0 type:integer\n',
      "channel":program("result<channel.receive_end<unsigned<8>>,channel.error>","channel.direct<unsigned<8>>()"),
      "task":"1 function lookup\n1-1 input problem type:task.issue\n1-2 output option<task_reason<text>>\n1-3 return task.reason<text>(problem)\n",
      "normalized":program("option<Café>","option<Cafe\u0301>.none()")+"2 record Café\n2-1 field v type:text\n",
      "quoted":program("option<\x60integer\x60>","option<\x60integer\x60>.none()")+"2 record integer\n2-1 field v type:text\n",
      "scoped":"".join(f"{i} function f module:{m}\n{i}-1 output option<R>\n{i}-2 return option<R>.none()\n{i+2} record R module:{m}\n{i+2}-1 field v type:integer\n" for i,m in enumerate(("A","B"),1)),
      "deep":program("option<"*32+"integer"+">"*32,"option<"*32+"integer"+">"*32+".none()"),
      "many":"1 function main\n1-1 output list<option<integer>>\n1-2 return ["+",".join("option<integer>.some("+str(i)+")" for i in range(96))+"]\n"}
    files={k:make(work,k,v) for k,v in fixtures.items()}
    data={k:build(work,p,"extra-"+k) for k,p in files.items()}
    for k,n in (("multiple",3),("onlyCompare",0),("looksTyped",0),("reinterpreted",2),("array",2),
                ("channel",1),("task",1),("scoped",2),("many",96)):
        assert data[k]["stats"]["annotationPlans"]==n
    assert data["scoped"]["stats"]["wordReuses"]>0
    rows=inspect_expression(files["scoped"],"1-2","2-2")
    assert [r["expression"]["records"][0]["module"] for r in rows]==["A","B"]
    return files,data

def negatives(work):
    examples=[("option<integer>","option<text>.none()"),("bits<7>","bits<7>.reinterpret(signed<8>.of(1))"),
         ("integer","option<missing>.none()"),("integer","channel.direct<integer>()"),
         ("integer","task.reason<text>(1)"),("integer","option<integer>.some()"),
         ("integer","array<integer,02>.of(1,2)"),("integer","unsigned<65>.of(1)"),
         ("integer","unsigned<0>.of(1)"),("integer","option<integer.none()"),("integer","result<integer>.ok(1)"),
         ("integer","option<"*33+"integer"+">"*33+".none()"),("integer",'option<R@"bad">.none()'),
         ("integer",f'option<R@"{fixed_id("absent")}">.none()'),("integer","list<integer>.of(1,)")]
    data={}
    for i,(t,e) in enumerate(examples):
        p=make(work,"bad"+str(i),program(t,e))
        bad=work/"invalid.obc"
        a,b=[execute(exe,"build",p,bad) for exe in (EXE,TOOL)]
        assert a.returncode==b.returncode!=0 and a.stderr==b.stderr and not bad.exists(),(i,a.stderr,b.stderr)
        code=re.search(rb"\bE_[A-Z_]+",a.stderr).group().decode()
        rejected(code,TOOL,"locate",p,"--expr-types")
        data[e]=a.stderr.decode().strip().replace(str(p),"<file>")
    return data

def faults(work,old):
    baseline=(STAGE/"generator.omni").read_text(encoding="utf8")
    target="613-9 반환 성공(표기분석(groups:groups,tree:tree))"
    slot="613-7-1-2-1-1-2 바꾸기 대상:groups 값:목록.추가(groups,선언형식(tokens:tokens,nodes:parts))"
    slot+="\n613-7-1-2-1-1-3 바꾸기 대상:parts 값:[]"
    tests={"drop":(target,target.replace("groups:groups","groups:[]"),"E_TYPE_PROFILE"),
           "duplicate":(slot,slot.splitlines()[0]+"\n"+slot.replace("1-1-3 바꾸기","1-1-4 바꾸기").replace("1-1-2 바꾸기","1-1-3 바꾸기"),"E_GENERATOR_PROFILE"),
           "wrong":("613-7-1-1-4 바꾸기 대상:parts 값:목록.추가(parts,묶음.복사(n,children:children))",
                    '613-7-1-1-4 바꾸기 대상:parts 값:목록.추가(parts,묶음.복사(n,children:children,op:"text"))',"E_TYPE_PROFILE"),
           "badChild":("children,child-base","children,child-base+1","E_GENERATOR_PROFILE"),
           "schema":("613 함수 식안형식 모듈:글자분석 범위:공개",
                     "639 함수 식안형식 모듈:글자분석 범위:공개\n639-1 입력 tokens 종류:목록<낱말>\n"
                     "639-2 입력 extra 종류:글자\n639-3 출력 결과<표기분석,낱말오류>\n"
                     "639-4 반환 원판독기(tokens)\n613 함수 원판독기 모듈:글자분석","E_GENERATOR_PROFILE")}
    src=make(work,"mutant-input",program("option<integer>","option<integer>.none()"))
    for k,(needle,replacement,code) in tests.items():
        assert baseline.count(needle)==1
        kernel=make(work,"profile-"+k,baseline.replace(needle,replacement))
        image=kernel.with_suffix(".obc")
        ok(EXE,"build",kernel,image)
        bad=work/"bad.obc"
        rejected(code,TOOL,"build",src,bad,"--generator",image)
        assert not bad.exists()
    # An annotation must use the tree already read. The ordinary path
    # must still be exercised by an unannotated expression.
    line,=[s for s in baseline.splitlines() if s.startswith("645-3-2-1 ")]
    poison='645-3-2-1 반환 실패(낱말오류(code:"E_SECOND_READ",byteOffset:0,line:1))'
    once=make(work,"once",baseline.replace(line,poison))
    once_image=once.with_suffix(".obc")
    ok(EXE,"build",once,once_image)
    dst=work/"only-once.obc"
    stage=work/"reuse"
    stage.mkdir()
    for name in FILES:
        shutil.copyfile(once_image if name=="generator.obc" else STAGE/name,stage/name)
    check=json.loads(ok(stage/FILES[0],"build",src,dst,"--stats"))
    assert check["preparedSites"]==1 and check["wordRestores"]==0 and ok(TOOL,"run",dst).decode().strip()=="없음"
    plain=make(work,"untyped",program("integer","42"))
    rejected("E_SECOND_READ",stage/FILES[0],"build",plain,work/"twice.obc")
    rejected("E_SECOND_READ",TOOL,"build",src,work/"twice.obc","--generator",once_image)
    assert not (work/"twice.obc").exists()
    image=work/"legacy.obc"
    stats=json.loads(ok(TOOL,"build",EXAMPLE,image,"--generator",old.parent/"generator.obc","--stats"))
    assert stats["annotationPlans"]==0 and stats["typePlans"] and ok(TOOL,"run",image).decode().strip()==EXPECTED
    for n in FILES:
        if n!="generator.obc": shutil.copyfile(STAGE/n,old.parent/n)
    rejected("E_GENERATOR_PROFILE",old,"build",src,work/"bad.obc")
    return {"mutants":{k:v[2] for k,v in tests.items()},"previousExplicit":True,"previousDefaultRejected":True,
            "treeReused":True,"ordinaryPathChecked":True}

def routes(work):
    # Independently known expected IDs, including two uses of the SAME declaration.
    shapes=[("result<list<option<A>>,array<B,3>>",["ok/list/some","err/array"],["A","B"]),
            ("result<A,A>",["ok","err"],["A","A"]),("observation<A>",["confirmed"],["A"]),
            ("task_reason<B>",["execution_failed"],["B"]),("option<"*32+"A"+">"*32,["/".join(["some"]*32)],["A"]),
            ("A",["direct"],["A"]),("integer",[],[]),("task<A,B>",["task_value","task_error"],["A","B"]),
            ("channel.send_end<A>",["send_end"],["A"]),("channel.receive_end<B>",["receive_end"],["B"])]
    ko=dict(zip("ok err confirmed some array list execution_failed direct task_value task_error send_end receive_end".split(),
                "성공 실패 확인 있음 배열 목록 실행실패 직접 작업값 작업오류 송신끝 수신끝".split(),strict=True))
    rows={}
    for i,(t,via,names) in enumerate(shapes,1):
        stem=f"nested{i}"
        body=f"1 function lookup\n1-1 input p type:{t}\n1-2 output {t}\n1-3 return p\n2 record A\n2-1 field x type:unsigned<8>\n3 record B\n3-1 field x type:unsigned<8>\n"
        file=make(work,stem,pin(body,stem,0,True))
        pkg=file.with_suffix(".ons")
        ok(TOOL,"pack",pkg,file)
        detail=query(pkg,"--paths",func="lookup")
        assert detail["uses"]==len(names) and detail["candidates"]==len(set(names))
        assert [x["via"] for x in detail["paths"]]==via
        assert detail["status"]==("missing" if not names else "unique" if len(set(names))==1 else "ambiguous")
        for path,name in zip(via,names,strict=True):
            hit=query(pkg,"--input","p","--via",path,func="lookup")
            assert hit==query(pkg,"--via","/".join(ko[v] for v in path.split("/")),func="lookup")
            assert hit["target"]["id"]==fixed_id(stem+"/0/"+("2" if name=="A" else "3"))
        rows[t]=detail
    return rows

def main(out):
    out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        result={"toolSha256":{n:digest(STAGE/n) for n in FILES},"probe":digest(PROBE),"prior":digest(PRIOR)}
        result["example"]=check_demo(work,out)
        print("PASS demo",flush=True)
        files,extras=inputs(work)
        result["extras"]=extras
        result["negative"]=negatives(work)
        result["routes"]=routes(work)
        result["faults"]=faults(work,previous(work))
        print("PASS cases, errors, routes, generator checks",flush=True)
        sources={k:ROOT/k for k in json.loads((PREVIOUS/"regression/corpus.json").read_bytes())["byteIdentical"]}
        sources.update({p.name:p for p in (STAGE/"generator.omni",STAGE/"contracts.omni",EXAMPLE,TWO_POINTS,out/"연락처조회.ons",out/"연락처변경.ons",PREVIOUS/"두좌표.ons")})
        sources.update({p.name:p for p in files.values()})
        docs={k:compare(p) for k,p in sources.items()}
        for k,info in {**result["example"]["outputs"],**{k+".omni":v for k,v in extras.items()}}.items():
            for stat in ("annotationPlans","annotationParts","annotationRecordUses"):
                assert info["stats"][stat]==docs[k].get(stat,0)
        result["documents"]=docs
        total=Counter()
        for row in docs.values(): total.update({k:v for k,v in row.items() if k!="sha256"})
        result["total"]=dict(total)
    (out/"annotations.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",len(docs),"documents",result["total"])

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=OUT)
    main(p.parse_args().out)
