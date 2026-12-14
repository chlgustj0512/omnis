"""Check type assembly in the real compiler against the original C type table."""
from collections import Counter
from pathlib import Path
import argparse
import json
import re
import shutil
import tempfile
from zipfile import ZipFile
from test_build_fields import ROOT,FILES,EXE,TOOL,STAGE,digest,ok,rejected,execute,pin,fixed_id

OUT=ROOT/"output/build-types-0.23"
EXAMPLE=ROOT/"tests/두좌표.omni"
PROBE=ROOT/"build/omnis-type-probe.exe"
PRIOR=ROOT/"output/build-fields-0.23/OMNIS_속성읽기_Windows-x64.zip"
EXPECTED="[있음(0), 없음, 있음(7)]"

def previous(work):
    stage=work/"old"
    stage.mkdir()
    with ZipFile(PRIOR) as z:
        for name in FILES:
            (stage/name).write_bytes(z.read(name))
    return stage/FILES[0]

def compare(path,dist):
    data=json.loads(ok(TOOL,"locate",path,"--type"))
    oracle=json.loads(ok(PROBE,path))
    assert data["fileSha256"]==digest(path)
    raw=path.read_bytes()
    if data["coordinates"]=="decoded-omni":
        assert data["revision"]==json.loads(raw)["revision"]
        raw=None
    rows={r["path"]:r for r in data["statements"]}
    assert len(rows)==len(data["statements"]) and rows.keys()==oracle.keys()
    def check_ref(decl):
        other=rows[decl["path"]]
        assert other["kind"]=="record" and decl.get("id")==other.get("id")
        return other["path"]
    summary=Counter()
    for key,ref in oracle.items():
        v=rows[key]["type"]
        state=v["state"]
        assert state==ref["state"],(path,key,v,ref)
        summary[state]+=1
        if state=="absent":
            assert v==ref
            continue
        assert v["canonical"]==ref["canonical"],(path,key,v,ref)
        if state=="inferred":
            assert [check_ref(d) for d in v["records"]]==[x for x in ref["shape"] if x[0].isdigit()]
            continue
        parts=v["parts"]
        assert v["root"]==len(parts) and parts[-1]["byteRange"]==ref["span"]
        stack=[]; shape=[]; names=[]
        for i,part in enumerate(parts,1):
            op=part["key"]; dist[op]+=1
            summary["parts"]+=1
            begin,end=part["byteRange"]
            assert ref["span"][0]<=begin<end<=ref["span"][1]
            children=part["children"]
            if children:
                assert stack[-len(children):]==children
                del stack[-len(children):]
            last=begin
            for child in children:
                left,right=parts[child-1]["byteRange"]
                assert last<left<right<end
                last=right
            stack.append(i)
            if op=="size":
                shape.append("size/"+str(part["value"]))
                if raw: assert int(raw[begin:end])==part["value"]
            elif op=="record":
                label=check_ref(part["declaration"])
                names.append([begin,end,part["pinned"],label])
                shape.append(label)
                summary["recordUses"]+=1
                summary["pins"]+=int(part["pinned"])
            else:
                shape.append(op)
        assert shape==ref["shape"] and stack==[len(parts)],(path,key,shape,ref)
        assert sorted(names)==sorted(ref["names"]),(path,key,names,ref)
    return {"sha256":digest(path),"statements":len(rows),**summary}

def read(path,*ids):
    return json.loads(ok(TOOL,"locate",path,"--type",*ids,"--expect-sha256",digest(path)))

def equivalent(work,src,tag):
    control=work/(tag+"-seed.obc")
    actual=work/(tag+"-host.obc")
    ok(EXE,"build",src,control)
    info=json.loads(ok(TOOL,"build",src,actual,"--stats"))
    assert actual.read_bytes()==control.read_bytes() and info["typePlans"]>0
    ok(TOOL,"check",actual)
    return actual,info

def focus(work,out):
    raw=read(EXAMPLE,"1-1","1-4","2-1","3-1","1-5")["statements"]
    assert raw[0]["type"]["canonical"]=="list<option<integer>>"
    assert raw[1]["type"]=={"state":"inferred","canonical":"integer","records":[]}
    assert raw[-1]["type"]=={"state":"absent"}
    assert [r["type"]["canonical"] for r in raw[2:4]]==["화면::좌표","공간::좌표"]
    src=work/"원문.omni"
    src.write_bytes(pin(EXAMPLE.read_text(encoding="utf8"),"two-coords",0,True).encode())
    pkg=work/"두좌표.ons"
    dest=work/"화면위치.ons"
    ok(TOOL,"pack",pkg,src)
    before=pkg.read_bytes()
    ids=[fixed_id("two-coords/0/"+x) for x in ("2-1","3-1")]
    view=read(pkg,*ids)
    def decls(obj):
        return [r["type"]["parts"][0]["declaration"] for r in obj["statements"]]
    uid,other=[d["id"] for d in decls(view)]
    assert uid==fixed_id("two-coords/0/4") and other==fixed_id("two-coords/0/5")
    ok(TOOL,"patch",pkg,view["revision"],dest,uid,"name","화면위치")
    after=read(dest,*ids)
    assert [d["id"] for d in decls(after)]==[uid,other]
    assert [d["name"] for d in decls(after)]==["화면위치","좌표"]
    assert after["revision"]!=view["revision"] and pkg.read_bytes()==before
    a,b=[json.loads(f.read_bytes()) for f in (pkg,dest)]
    assert a["packageId"]==b["packageId"]
    first,last=[{n["id"]:n for n in p["nodes"]} for p in (a,b)]
    first[uid]["attributes"]["name"]="화면위치"
    assert first==last
    bad=work/"forbidden.ons"
    rejected("E_REVISION",TOOL,"patch",dest,view["revision"],bad,uid,"name","옛이름")
    rejected("E_REVISION",TOOL,"locate",dest,"--type",ids[0],"--expect-sha256",digest(pkg))
    rejected("E_ID",TOOL,"locate",pkg,"--type",ids[0],view["statements"][0]["path"])
    rejected("E_TYPE",TOOL,"patch",pkg,view["revision"],bad,ids[0],"type","공간::좌표")
    assert not bad.exists()
    outputs={}
    for i,p in enumerate((EXAMPLE,pkg,dest)):
        obc,stats=equivalent(work,p,"example"+str(i))
        value=ok(TOOL,"run",obc).decode().strip()
        assert value==EXPECTED and stats["typeParts"]==11 and stats["recordTypeUses"]==4
        outputs[p.name]={"stats":stats,"value":value,"obc":digest(obc)}
    for p in (pkg,dest):
        (out/p.name).write_bytes(p.read_bytes())
    return {"source":raw,"before":view,"after":after,"editedId":uid,"untouchedId":other,
            "changedNodes":1,"outputs":outputs,"wrongTypeRejected":True,"staleRejected":True}

def input_program(typ):
    return f"1 function main\n1-1 input x type:{typ}\n1-2 output integer\n1-3 return 0\n"

def deviations(work):
    base=EXAMPLE.read_text(encoding="utf8")
    cases={"sameShape":base.replace("가로(화면점)","가로(공간점)"),
           "visibility":base.replace("좌표 모듈:화면 범위:공개","좌표 모듈:화면"),
           "duplicate":base.replace("5 묶음 좌표 모듈:공간","5 묶음 좌표 모듈:화면"),
           "unhandled":input_program("result<integer,text>"),
           "missingId":input_program('garbage@"'+fixed_id("missing")+'"'),
           "badId":input_program('name@"bad"'),
           "privatePin":input_program('old@"'+fixed_id("hidden")+'"')+
                         '2 record R module:hidden @id:"'+fixed_id("hidden")+'"\n2-1 field v type:integer\n'}
    for k,t in enumerate(("list<"*33+"integer"+">"*33,"signed<0>","unsigned<65>","bits<02>",
        "array<integer,1048577>","array<integer,01>","array<integer,-1>","file.unknown","task.unknown",
        "channel.send_end<integer>","channel.receive_end<list<text>>","list<text","result<integer>",
        "list<noSuch>","task<integer>","missing::R","option<>","observation<integer,text>","integer(text)")):
        cases["bad"+str(k)]=input_program(t)
    result={}
    for k,text in cases.items():
        p=work/(k+".omni")
        p.write_bytes(text.encode())
        bad=work/"invalid.obc"
        ref,actual=[execute(exe,"build",p,bad) for exe in (EXE,TOOL)]
        assert ref.returncode==actual.returncode!=0 and ref.stderr==actual.stderr and not bad.exists(),(k,text,ref.stderr,actual.stderr)
        code=re.search(rb"\bE_[A-Z_]+",ref.stderr).group().decode()
        rejected(code,TOOL,"locate",p,"--type")
        result[k]={"program":text,"error":ref.stderr.decode().strip().replace(str(p),"<input>")}
    return result

def cases(work):
    mixed=["integer","정수(integer)","rational(분수)","text","판정","논리(logic)",
           "bits<64>","signed<1>","무부호정수(unsigned)<64>","array<integer,0>","배열<비트열<1>,1048576>",
           "선택(option)<list<integer>>","관측<정수>","task<integer,text>","작업사유<정수>",
           "task.issue","task.start_error","작업.중단사유","file.reader","파일.바이트조각","file.source","file.error",
           "file.receiver","연결(channel).송신끝(send_end)<무부호정수<8>>","channel.receive_end<file.chunk>",
           "연결.오류","list<"*32+"integer"+">"*32]
    code="".join(input_program(t).replace("1 function main",f"{i} function f{i}")
                  .replace("\n1-",f"\n{i}-") for i,t in enumerate(mixed,1))
    code+="100 function checked\n100-1 output result<option<integer>,text>\n100-2 return ok(none)\n"
    uid=fixed_id("pinned-lookup")
    examples={"families":code,
        "recursive":"1 record R\n1-1 field next type:option<R>\n2 function main\n2-1 output integer\n2-2 return 1\n",
        "inferred":"1 function main\n1-1 output integer\n1-2 const items value:[R(x:1)]\n1-3 return 1\n2 record R\n2-1 field x type:integer\n",
        "quoted":input_program(chr(96)+"integer"+chr(96))+"2 record integer\n2-1 field v type:text\n",
        "pinned":input_program(f'option<alias::old@"{uid.upper()}">')+f'2 record R module:Real visibility:public @id:"{uid}"\n2-1 field v type:integer\n',
        "nfc":input_program("Cafe\u0301")+"2 record Café\n2-1 field x type:text\n",
        "tag":input_program('integer @id:"'+uid+'"'),
        "same":input_program("result<signed<2>,signed<2>>").replace("output integer","output result<signed<2>,signed<2>>").replace("return 0","return x")}
    result={}
    for k,text in examples.items():
        p=work/(k+".omni")
        p.write_bytes(b"\xef\xbb\xbf"+text.replace("\n","\r\n").encode())
        equivalent(work,p,k)
        result[k]=p
    return result

def fault_checks(work):
    original=(STAGE/"generator.omni").read_text(encoding="utf8")
    marker="637-5-3 바꾸기 대상:output 값:목록.추가(output,묶음.복사(n,op:op))"
    variants={"wrongOp":(marker,marker.replace("op:op",'op:"integer"'),"E_TYPE_PROFILE"),
              "truncated":(marker,marker.replace("op:op","op:op,last:n.first"),"E_TYPE_PROFILE"),
              "outside":(marker,marker.replace("op:op","op:op,first:0"),"E_GENERATOR_PROFILE"),
              "arity":(marker,marker.replace("op:op","op:op,children:[]"),"E_TYPE_PROFILE"),
              "forward":(marker,marker.replace("op:op","op:op,children:[1]"),"E_GENERATOR_PROFILE"),
              "missing":("635-9-8-2-3-1-4 바꾸기 대상:parts 값:있음(선언형식(tokens:tokens,nodes:parsed.nodes))",
                         "635-9-8-2-3-1-4 바꾸기 대상:parts 값:선택<목록<식노드>>.없음()","E_TYPE_PROFILE"),
              "schema":("630-5 칸 typeNodes 종류:","630-5 칸 badNodes 종류:","E_GENERATOR_PROFILE")}
    simple=work/"simple.omni"
    simple.write_bytes(input_program("list<option<integer>>").encode())
    for k,(target,change,code) in variants.items():
        assert original.count(target)==1
        src=work/(k+"-kernel.omni")
        modified=original.replace(target,change)
        if k=="schema":
            modified=modified.replace("typeNodes:parts","badNodes:parts")
        src.write_bytes(modified.encode())
        image=src.with_suffix(".obc")
        ok(EXE,"build",src,image)
        bad=work/(k+"-bad.obc")
        rejected(code,TOOL,"build",simple,bad,"--generator",image)
        assert not bad.exists()
    prior=previous(work)
    explicit=work/"legacy.obc"
    info=json.loads(ok(TOOL,"build",EXAMPLE,explicit,"--generator",prior.parent/"generator.obc","--stats"))
    assert info["typePlans"]==0 and ok(TOOL,"run",explicit).decode().strip()==EXPECTED
    for f in FILES:
        if f!="generator.obc":
            shutil.copyfile(STAGE/f,prior.parent/f)
    bad=work/"downgrade.obc"
    rejected("E_GENERATOR_PROFILE",prior,"build",EXAMPLE,bad)
    assert not bad.exists()
    return {"mutants":{k:v[2] for k,v in variants.items()},"explicitPrevious":True,"missingDefaultRejected":True}

def main(out):
    out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        data={"toolSha256":{f:digest(STAGE/f) for f in FILES},"probe":digest(PROBE),"prior":digest(PRIOR)}
        data["example"]=focus(work,out)
        data["negative"]=deviations(work)
        extras=cases(work)
        data["faults"]=fault_checks(work)
        corpus=json.loads((ROOT/"output/build-fields-0.23/regression/corpus.json").read_bytes())
        files={k:ROOT/k for k in corpus["byteIdentical"]}
        files.update({p.name:p for p in (STAGE/"generator.omni",STAGE/"contracts.omni",EXAMPLE,out/"두좌표.ons",out/"화면위치.ons")})
        files.update({p.name:p for p in extras.values()})
        dist=Counter()
        docs={k:compare(p,dist) for k,p in files.items()}
        total=Counter()
        for row in docs.values():
            total.update({k:v for k,v in row.items() if k!="sha256"})
        assert total["declared"]+total["inferred"]+total["absent"]==total["statements"]
        assert total["parts"]==sum(dist.values()) and len(dist)==28,dist
        data.update({"documents":docs,"total":total,"operations":dist})
    (out/"types.json").write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",len(docs),"documents",dict(total),len(dist),"ops")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=OUT)
    main(p.parse_args().out)
