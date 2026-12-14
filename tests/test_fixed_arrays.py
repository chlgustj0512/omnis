"""Compare fixed arrays across language projections, traces, bytecode and machine outputs."""
import argparse
import io
import json
from pathlib import Path
import tempfile
import zipfile

from test_file_sites import ROOT, call, forms, sha
from test_files import fn, entry
from operand_history import constant_origin, explain


def program(result, expression, *setup):
    return fn(1,"main",[],result,[*setup,"return "+expression])


def suite(exe, work, out):
    prior=ROOT/"output/list-replace-0.23"
    old=work/"old.exe"
    with zipfile.ZipFile(prior/"trial-runtime.zip") as archive:
        old.write_bytes(archive.read("build/omnis.exe"))
    assert sha(old.read_bytes())==json.loads((prior/"manifest.json").read_bytes())["executable"]
    checked,rejected={},{}
    def case(name,source,expected):
        files=forms(exe,work,name,source)
        assert files[2].read_bytes()[8]==17
        for file in files:
            for mode in (("run",) if file.suffix==".obc" else ("run","run-ir")):
                assert call(exe,mode,file).decode().strip()==expected,(name,mode,file)
            explain(io.BytesIO(call(exe,"trace-operands",file,"--members")))
        checked[name]=expected
        return files

    typ="array<integer,3>"
    sample="array<integer,3>.of(11,14,11)"
    example=(ROOT/"examples/collections/세칸배열.omni").read_text(encoding="utf8")
    raw,pkg,obc=case("three",example,"배열[5, 8, 5]")
    call(old,"check",obc,error="E_OBC")
    for lang in ("en","ko","both"):
        view,rebuilt=work/(lang+".omni"),work/(lang+".ons")
        call(exe,"unpack",pkg,view,"--lang",lang,"--compact")
        call(exe,"pack",rebuilt,view)
        assert rebuilt.read_bytes()==pkg.read_bytes()
    cap=call(exe,"trace-operands",pkg,"--members")
    def origin(path,snapshot=pkg):
        return constant_origin(explain(io.BytesIO(cap),member_path=path),snapshot.read_bytes())
    first,last=origin(["0"]),origin(["2"])
    assert first["value"]==last["value"]=="5" and first["statement"]["id"]!=last["statement"]["id"]
    assert last["statement"]["path"]=="1-4"
    candidate=work/"changed.ons"
    call(exe,"patch",pkg,last["packageRevision"],candidate,last["statement"]["id"],"value","9")
    assert call(exe,"run",candidate).decode().strip()=="배열[5, 8, 9]"
    assert call(exe,"run",pkg).decode().strip()==checked["three"]
    try: origin(["2"],candidate)
    except ValueError: pass
    else: raise AssertionError("stale capture accepted")
    for name,i,want in (("first","0","있음(11)"),("last","2","있음(11)"),("negative","-1","없음"),
                         ("past","3","없음"),("large","9"*85,"없음")):
        case(name,program("option<integer>",f"array.at({sample},{i})"),want)
    case("static",program("integer",f"array.get({sample},1)"),"14")
    case("empty",program("integer","array.length(array<text,0>.of())"),"0")
    case("convert-miss",program("option<"+typ+">",typ+".from_list([1,2])"),"없음")
    case("convert-empty",program("option<array<boolean,0>>","array<boolean,0>.from_list([])"),"있음(배열[])")
    case("two-origins",program("list<option<integer>>",
         "[array.at(a,0),list.at(array.to_list(a),1),list.at(array.to_list(a),0)]",
         "const a value:"+sample),"[있음(11), 있음(11), 없음]")
    inner="array<integer,2>"
    _,mixed,_=case("wrapped",program("result<option<"+inner+">,text>",
                   f"ok({inner}.from_list([p,q]))","const p value:3","const q value:6"),"성공(있음(배열[3, 6]))")
    mixed_cap=call(exe,"trace-operands",mixed,"--members")
    selected=constant_origin(explain(io.BytesIO(mixed_cap),member_path=["0"]),mixed.read_bytes())
    assert selected["value"]=="3" and selected["path"][0]["through"]==["ok","some"]
    case("iterate",program("integer","sum","var sum type:integer value:0","const a value:"+sample,
         "loop mode:each items:a name:x\n@-1 set target:sum value:sum+x"),"36")
    r="result<integer,text>"
    case("failure",program(r,"array.get(array<"+r+',1>.of(err("bad")),0)'), '실패("bad")')
    case("retained-results",program("list<"+r+">","array.to_list(array<"+r+',2>.of(ok(1),err("b")))'),
         '[성공(1), 실패("b")]')
    job=fn(2,"body",[],"result<"+typ+",text>",["return ok("+sample+")"])+entry(typ,"text",())
    _,_,image=case("async",job,"성공(성공(배열[11, 14, 11]))")
    assert image.read_bytes()[9]>=8
    selected=json.loads(call(exe,"result-at",image,"--member","1"))
    assert selected["path"][0]["through"]==["ok","ok"] and selected["value"]=="14"
    _,_,image=case("replace-list",program("option<list<integer>>",f"list.replace(array.to_list({sample}),1,99)"),
                  "있음([99, 14, 11])")
    assert image.read_bytes()[9]==16
    for path,value in ((["1"],"99"),(["2"],"14")):
        packet=json.loads(call(exe,"result-at",image,"--member",path[0]))
        assert packet["value"]==value
        assert explain(io.BytesIO(call(exe,"trace-operands",image,"--members")),member_path=path)["allDataOriginsTraced"]
    call(exe,"result-at",pkg,"--member","3",error="E_VIEW")
    case("logic",program("logic","a=a","const a value:array<logic,1>.of(logic.unknown_value)"),"모름")
    case("record-element","1 record Card\n1-1 field score type:integer\n"+
         fn(2,"main",[],"array<Card,1>",["return array<Card,1>.of(Card(score:7))"]),"배열[Card(score: 7)]")
    for name,expr in (("calculated","base+1"),("wide","9"*45)):
        _,other,_=case(name,program("array<integer,1>",f"array<integer,1>.of({expr})","const base value:2"),
                       "배열["+("3" if name=="calculated" else expr)+"]")
        record=call(exe,"trace-operands",other,"--members")
        try: constant_origin(explain(io.BytesIO(record),member_path=["0"]),other.read_bytes())
        except ValueError: pass
        else: raise AssertionError("unsupported origin was offered")
    for name,src,code in (
        ("size",program(typ,typ+".of(11,14)"),"E_ARRAY_SIZE"),
        ("wrong-element",program(typ,typ+'.of(11,"x",11)'),"E_TYPE"),
        ("wrong-shape",program("array<integer,2>",sample),"E_TYPE"),
        ("implicit-list",program(typ,"[11,14,11]"),"E_TYPE"),
        ("not-list",program("option<integer>","a[1]","const a value:"+sample),"E_TYPE"),
        ("bad-offset",program("integer",f"array.get({sample},3)"),"E_ARRAY_OFFSET"),
        ("variable-offset",program("integer",f"array.get({sample},x)","const x value:0"),"E_ARRAY_OFFSET"),
        ("bound",program("array<integer,1048577>","[]"),"E_ARRAY_SIZE"),
        ("missed-results",program("option<array<"+r+",0>>","array<"+r+',0>.from_list([err("b")])'),"E_UNHANDLED"),
        ("loss",program(r,"array.get(array<"+r+',2>.of(ok(1),err("b")),0)'),"E_UNHANDLED"),
        ("size-loss",program("integer","array.length(array<"+r+',1>.of(err("b")))'),"E_UNHANDLED")):
        file=work/(name+".omni"); file.write_text(src,encoding="utf8")
        call(exe,"check",file,error=code)
        rejected[name]=code
    for name,expr,result,want in (
        ("top-bit","array.get(array<bits<32>,2>.of(0b"+"0"*32+",0b1"+"0"*31+"),1)","bits<32>","0b1"+"0"*31),
        ("signed","array.get(array<signed<4>,2>.of(signed<4>.of(-2),signed<4>.of(-7)),1)","signed<4>","-7"),
        ("nested","array.get(array.get(array<array<bits<2>,2>,1>.of(array<bits<2>,2>.of(0b10,0b11)),0),1)","bits<2>","0b11")):
        file,_,_=case(name,program(result,expr),want)
        elf=work/(name+".elf"); call(exe,"build-rv64",file,elf)
        assert call(exe,"run-rv64",elf).decode().strip()==want
        assert call(exe,"sim-circuit",file,"main").decode().strip()==want
        from test_rv64 import independent, segment
        assert independent(segment(elf))[0]==want
    port=work/"ports.omni"
    port.write_text(fn(1,"main",[("p","array<bits<2>,3>")],"array<bits<2>,3>",["return p"]),encoding="utf8")
    assert call(exe,"sim-circuit",port,"main","0b011011").decode().strip()=="배열[0b11, 0b10, 0b01]"
    hdl=work/"ports.v"; call(exe,"build-circuit",port,"main",hdl)
    call(exe,"verify-circuit",port,"main",hdl)
    for file in (prior/"score.ons",prior/"score.obc"):
        assert call(exe,"run",file)==call(old,"run",file)
    before,after=work/"old.obc",work/"new.obc"
    for engine,file in ((old,before),(exe,after)): call(engine,"build",prior/"score.ons",file)
    assert before.read_bytes()==after.read_bytes()
    if out:
        out.mkdir(parents=True,exist_ok=True)
        (out/"three.ons").write_bytes(pkg.read_bytes())
        (out/"three.jsonl").write_bytes(cap)
        (out/"origin.json").write_text(json.dumps(last,ensure_ascii=False,indent=2),encoding="utf8")
    return {"executable":sha(exe.read_bytes()),"previous":sha(old.read_bytes()),"programs":checked,
            "rejections":rejected,"priorImageEqual":True,"projections":["ko","en","both"],"hardwareCases":4}


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/omnis.exe")
    p.add_argument("--out",type=Path)
    p.add_argument("--report",type=Path)
    args=p.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        report=suite(args.exe.resolve(),Path(folder),args.out)
    dest=args.report or (args.out/"verification.json" if args.out else None)
    if dest: dest.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",len(report["programs"]),"programs,",len(report["rejections"]),"rejections")
