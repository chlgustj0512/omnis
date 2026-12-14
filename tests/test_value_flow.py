"""Check binding identities, caller-specific edits, runtime evidence and earlier executable formats."""
import argparse
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import zipfile

from test_file_sites import forms,ROOT,call,repair,sha
from test_files import OPEN, SOURCE, fn, entry
from file_offset_sources import choice_ticket,scope_choices
from source_fixture import fixed_id

PREVIOUS=ROOT/"output/file-sites-0.23"
EXAMPLE=ROOT/"examples/files/공유표식위치.omni"
ONE="성공(성공([있음(65), 있음(73)]))"
BOTH="성공(성공([있음(97), 있음(73)]))"
BEFORE="성공(성공([있음(65), 없음]))"


def caller_source():
    original=(ROOT/"examples/files/두파일표식.omni").read_text(encoding="utf8")
    original=original.replace("파일.바이트읽기(본문표,8)","표식(위치:8,표:본문표)")
    original=original.replace("파일.바이트읽기(색인표,8)","표식(표:색인표,위치:8)")
    return original+fn(3,"표식",[("표","file.reader"),("위치","integer")],
                       "result<option<integer>,file.error>",["return file.byte_at(표,위치)"])


def suite(exe,work,out):
    def ident(case,source_path): return fixed_id(f"{case}/0/{source_path}")
    archived=work/"prior.exe"
    with zipfile.ZipFile(PREVIOUS/"trial-runtime.zip") as z: archived.write_bytes(z.read("build/omnis.exe"))
    assert sha(archived.read_bytes())==json.loads((PREVIOUS/"manifest.json").read_bytes())["executable"]
    files=["--read-file",PREVIOUS/"본문.bin","--read-file",PREVIOUS/"색인.bin"]
    cases={}
    rejected=[]
    def query(pkg,*args):
        return json.loads(call(exe,"value-flow",pkg,*args))
    def prepare(name,source,options=files,expected=BEFORE):
        raw,pkg,obc=forms(exe,work,name,source)
        old_pkg=work/(name+"-previous.ons")
        call(archived,"pack",old_pkg,raw)
        assert old_pkg.read_bytes()==pkg.read_bytes()
        previous_image=work/(name+"-previous.obc")
        call(archived,"build",pkg,previous_image)
        assert obc.read_bytes()==previous_image.read_bytes()
        for path in (raw,pkg,obc):
            observed=call(exe,"trace-files",path,*options)
            assert observed==call(archived,"trace-files",path,*options)
            assert json.loads(observed.splitlines()[-1])["value"]==expected
            if path==pkg:
                cap=work/(name+".jsonl")
                cap.write_bytes(observed)
                if out and name in ("shared","caller","variable","scale"):
                    (out/cap.name).write_bytes(observed)
                    (out/pkg.name).write_bytes(pkg.read_bytes())
        cases[name]={"originalRevision":json.loads(pkg.read_bytes())["revision"],"value":expected}
        return pkg,cap
    def apply(name,pkg,cap,options,expected,**scope):
        candidate=work/(name+".ons")
        receipt=repair(cap,pkg,candidate,None,0,expected,options,exe=exe,**scope)
        assert call(exe,"run",candidate,*options).decode().strip()==expected
        image=work/(name+".obc")
        call(exe,"build",candidate,image)
        assert call(archived,"run",image,*options).decode().strip()==expected
        if out and name in ("read-only","shared-definition","one-caller"):
            (out/candidate.name).write_bytes(candidate.read_bytes())
        return receipt
    def reject(label,action):
        try: action()
        except ValueError as error:
            rejected.append({"case":label,"reason":str(error)})
            return
        raise AssertionError(label)
    source=EXAMPLE.read_text(encoding="utf8")
    pkg,cap=prepare("shared",source)
    graph=query(pkg,"--file-offset","1-9")
    bindings={b["declaration"]["path"]:b for b in graph["bindings"]}
    assert set(bindings)=={"1-7","1-3","2-4"} and graph["offsetReadIndex"]==1
    assert [x["statement"]["path"] for x in bindings["1-3"]["uses"]]==["1-7","1-8"]
    assert bindings["1-3"]["origins"][0]["statement"]["path"]=="2-5"
    assert bindings["2-4"]["origins"][0]["expression"]==["integer","8"]
    source_rows=call(exe,"show",pkg,"--compact").decode().splitlines()
    choices=scope_choices(graph,source_rows)
    ticket=choice_ticket(sha(cap.read_bytes()),choices["statement"],choices["staticOptions"])
    assert choices["staticOptions"]==[{"scope":"read","row":"1-9"},{"scope":"definition","row":"2-4"}]
    assert any(row.startswith("1-8 ") for row in choices["sourceRows"])
    if exe.name=="omnis.exe":
        cli=[sys.executable,"-X","utf8",ROOT/"experiments/ai_view/file_sites.py",cap,"--state","end","--artifact",pkg]
        for flag,key,expected in (("--choices","choices",{**choices,"choiceSet":ticket}),("--origins","origins",graph)):
            assert json.loads(subprocess.check_output([*cli,flag]))[key]==[expected]
    downstream=query(pkg,"--downstream","2-4")
    reachable={b["declaration"]["path"] for b in downstream["bindings"]}
    assert {"1-3","1-7","1-8","1-9","1","2-5","2"}.issubset(reachable)
    cases["shared"].update(here=apply("read-only",pkg,cap,files,ONE,use_here=True),
                           common=apply("shared-definition",pkg,cap,files,BOTH,definition="2-4"))
    if out:
        for name,value in (("shared-origins",graph),("shared-downstream",downstream)):
            (out/(name+".json")).write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding="utf8")
    unused=work/"unpublished.ons"
    indexed=apply("indexed-here",pkg,cap,files,ONE,choice=(ticket,0))
    assert indexed==cases["shared"]["here"]
    for label,choice in (("stale choice set",("0"*64,0)),("invalid choice index",(ticket,2)),
                         ("negative index",(ticket,-1)),("boolean index",(ticket,True))):
        reject(label,lambda:repair(cap,pkg,unused,None,0,ONE,files,exe=exe,choice=choice))
    reordered=choice_ticket(sha(cap.read_bytes()),choices["statement"],list(reversed(choices["staticOptions"])))
    reject("choice set in different order",lambda:repair(cap,pkg,unused,None,0,ONE,files,exe=exe,choice=(reordered,0)))
    for label,scope in (("no implicit override",{}),("nonliteral alias",{"definition":"1-7"}),
                        ("unrelated declaration",{"definition":"1-5"}),("wrong common expected output",{"definition":"2-4"})):
        reject(label,lambda:repair(cap,pkg,unused,None,0,ONE,files,exe=exe,**scope))
    rev=graph["revision"]
    for label,stmt,idx,decl,err in (("wrong expected binding","1-9","1","1-3","E_PATCH"),
                                     ("reader is not integer","1-9","0","1-6","E_TYPE"),
                                     ("invalid occurrence","1-9","9","1-7","E_PATCH")):
        call(exe,"replace-read-int",pkg,rev,unused,stmt,idx,decl,"2",error=err); rejected.append({"case":label,"reason":err})
    call(exe,"replace-read-int",pkg,"0"*64,unused,"1-9","1","1-7","2",error="E_REVISION")
    rejected.append({"case":"stale package","reason":"E_REVISION"})
    direct=(ROOT/"examples/files/두파일표식.omni").read_text(encoding="utf8")
    p,c=prepare("direct",direct)
    graph=query(p,"--file-offset",ident("direct","1-7"))
    opts=scope_choices(graph,call(exe,"show",p,"--compact").decode().splitlines())
    assert opts["staticOptions"]==[{"scope":"literal","row":graph["selected"]["path"]}]
    ticket=choice_ticket(sha(c.read_bytes()),opts["statement"],opts["staticOptions"])
    cases["direct"]["selected"]=apply("indexed-literal",p,c,files,ONE,choice=(ticket,0))
    p,c=prepare("caller",caller_source())
    graph=query(p,"--file-offset",ident("caller","3-4"))
    origins=graph["bindings"][0]["origins"]
    assert {(o["statement"]["id"],o["callIndex"],tuple(o["expression"])) for o in origins}=={
        (ident("caller",s),0,("integer","8")) for s in ("1-6","1-7")}
    def arg_at(row,formal): return (ident("caller",row),"0",ident("caller",formal))
    cases["caller"]["specific"]=apply("one-caller",p,c,files,ONE,argument=arg_at("1-7","3-2"))
    reject("shared instruction",lambda:repair(c,p,unused,None,0,ONE,files,use_here=True,exe=exe))
    reject("other caller",lambda:repair(c,p,unused,None,0,ONE,files,argument=arg_at("1-6","3-2"),exe=exe))
    reject("wrong formal",lambda:repair(c,p,unused,None,0,ONE,files,argument=arg_at("1-7","3-1"),exe=exe))
    # A retained variable can be overwritten with the same number. Only the
    # chosen assignment's counterfactual changes the observed read.
    mutable=source.replace("1-7 상수 색인위치 값:기준위치","1-7 변수 색인위치 종류:정수 값:8")
    mutable=mutable.replace("1-9 상수","1-9 바꾸기 대상:색인위치 값:8\n1-11 상수").replace("1-10 반환","1-12 반환")
    p,c=prepare("variable",mutable)
    b=query(p,"--file-offset",ident("variable","1-11"))["bindings"][0]
    assert {(o["role"],o["statement"]["id"]) for o in b["origins"]}=={("initial",ident("variable","1-7")),("assignment",ident("variable","1-9"))}
    reject("overwritten initializer",lambda:repair(c,p,unused,None,0,ONE,files,definition=ident("variable","1-7"),exe=exe))
    cases["variable"]["lastWrite"]=apply("assignment",p,c,files,ONE,definition=ident("variable","1-9"))
    one=files[:2]
    varying=fn(1,"body",[("inputFile",SOURCE)],"result<integer,file.error>",[OPEN,"var pos type:integer value:8",
        "loop mode:times count:2\n@-1 const got value:propagate(file.byte_at(r,pos))\n@-2 set target:pos value:pos+1",
        "return ok(7)"])+entry("integer")
    p,c=prepare("varying",varying,one,"성공(성공(7))")
    reject("different offsets in loop",lambda:repair(c,p,unused,None,0,"성공(성공(7))",one,use_here=True,exe=exe))
    assert "여러 위치를 읽었습니다" in rejected[-1]["reason"]
    graph=query(p,"--downstream",ident("varying","1-4"))
    assert len(graph["bindings"])==len({b["declaration"]["id"] for b in graph["bindings"]})
    zigzag=varying.replace("count:2","count:3").replace("value:pos+1","value:17-pos")
    p,c=prepare("mixed-ends",zigzag,files[2:],"성공(성공(7))")
    reject("different end inside group",lambda:repair(c,p,unused,None,0,"성공(성공(7))",files[2:],
                                                      definition=ident("mixed-ends","1-4"),exe=exe))
    assert "여러 위치에서 파일 끝" in rejected[-1]["reason"]
    masked=fn(1,"body",[("inputFile",SOURCE)],"result<integer,file.error>",[OPEN,
        "var pos type:integer value:8","set target:pos value:8","const got value:propagate(file.byte_at(r,pos))","return ok(7)"])+entry("integer")
    p,c=prepare("masked-result",masked,files[2:],"성공(성공(7))")
    reject("identical output but end remains",lambda:repair(c,p,unused,None,0,"성공(성공(7))",files[2:],
                                                          definition=ident("masked-result","1-4"),exe=exe))
    cases["masked-result"]["active"]=apply("active-write",p,c,files[2:],"성공(성공(7))",definition=ident("masked-result","1-5"))
    # Same two offsets in two calls on a single source row; named arguments
    # occur in different orders. An ordinal selects only the second call.
    math=fn(1,"sub",[("x","integer"),("y","integer")],"integer",["return x-y"])
    math+=fn(2,"main",[],"integer",["return sub(y:8,x:8)+sub(x:8,y:8)"])
    p,_=prepare("same-row",math,[],"0")
    formal_y=ident("same-row","1-2")
    expression=ident("same-row","2-2")
    calls=query(p,formal_y)["bindings"][0]["origins"]
    assert [o["callIndex"] for o in calls]==[0,1]
    dest=work/"signed.ons"
    rev=json.loads(p.read_bytes())["revision"]
    call(exe,"replace-arg-int",p,rev,dest,expression,"1",formal_y,"8","-9")
    assert call(exe,"run",dest).decode().strip()=="17"
    for old,formal,ordinal in [("7","1-2","1"),("8","2","1"),("8","1-2","2"),("8","1-2","-1")]:
        err="E_ID" if formal=="2" else "E_PATCH"
        call(exe,"replace-arg-int",p,rev,unused,expression,ordinal,ident("same-row",formal),old,"0",error=err)
        rejected.append({"case":f"argument {old} {formal} {ordinal}","reason":err})
    layered=source.replace("파일.바이트읽기(색인표,색인위치)","파일.바이트읽기(색인표,색인위치+0)")
    p,c=prepare("computed",layered)
    graph=query(p,"--file-offset",ident("computed","1-9"))
    assert graph["offset"][0]=="binary" and "offsetReadIndex" not in graph and len(graph["bindings"])==3
    assert scope_choices(graph,[])["staticOptions"]==[]
    reject("computed position",lambda:repair(c,p,unused,None,0,ONE,files,use_here=True,exe=exe))
    listed=fn(1,"main",[],"list<integer>",["const pos value:8","return [pos,pos,pos]"])
    p,_=prepare("same-read",listed,[],"[8, 8, 8]")
    rev=json.loads(p.read_bytes())["revision"]
    dest=work/"one-read.ons"
    call(exe,"replace-read-int",p,rev,dest,ident("same-read","1-3"),"1",ident("same-read","1-2"),"-9")
    assert call(exe,"run",dest).decode().strip()=="[8, -9, 8]"
    rec=fn(1,"bounce",[("n","integer")],"integer",[
        "if value:n=0\n@-1 then\n@-1-1 return 8\n@-2 else\n@-2-1 return bounce(n:n-1)"])
    p,_=prepare("recursive",rec+fn(2,"main",[],"integer",["return bounce(n:2)"]),[],"8")
    flow=query(p,ident("recursive","1"))
    assert {b["declaration"]["id"] for b in flow["bindings"]}=={ident("recursive","1"),ident("recursive","1-1")}
    assert len(flow["bindings"])==2
    body=["var total type:integer value:0",
          "loop mode:each name:x items:[2,3]\n@-1 set target:total value:total+x",
          "match some(total)\n@-1 case pattern:있음(item)\n@-1-1 return item\n@-2 case pattern:없음\n@-2-1 return 0"]
    p,_=prepare("bound-values",fn(1,"main",[],"integer",body),[],"5")
    for address,role in (("1-3","element"),("1-4-1","pattern")):
        binding=query(p,ident("bound-values",address))["bindings"][0]
        assert [o["role"] for o in binding["origins"]]==[role] and len(binding["uses"])==1
    depth=80
    chain=["const v0 value:8"]+[f"const v{i} value:v{i-1}" for i in range(1,depth)]
    many=fn(1,"body",[("inputFile",SOURCE)],"result<option<integer>,file.error>",[
        OPEN,*chain,f"return file.byte_at(r,v{depth-1})"])+entry()
    p,c=prepare("scale",many,files[2:],"성공(성공(없음))")
    last=f"1-{depth+4}"
    graph=query(p,"--file-offset",ident("scale",last))
    assert len(graph["bindings"])==depth
    cases["scale"]["depth"]=depth
    cases["scale"]["common"]=apply("chain-root",p,c,files[2:],"성공(성공(있음(73)))",definition=ident("scale","1-4"))
    assert not unused.exists()
    return {"runtime":sha(exe.read_bytes()),"previous":sha(archived.read_bytes()),"cases":cases,"rejected":rejected}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/omnis.exe")
    p.add_argument("--out",type=Path)
    p.add_argument("--report",type=Path)
    args=p.parse_args()
    if args.out: args.out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        report=suite(args.exe.resolve(),Path(folder),args.out)
    path=args.report or (args.out/"verification.json" if args.out else None)
    if path: path.write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf8")
    print(f'Verified {len(report["cases"])} value-flow cases and {len(report["rejected"])} rejected edits.')
