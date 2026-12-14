"""Exercise immutable replacement via source, checked IR, packages and bytecode."""
import argparse
import io
import json
from pathlib import Path
import tempfile
import zipfile

from test_file_sites import ROOT, call, forms, sha
from test_files import OPEN, entry, fn
from operand_history import explain, terms

EXAMPLE = ROOT / "examples/collections/득점정정.omni"
PRIOR = ROOT / "output/member-trace-0.23"
OPT = "option<list<integer>>"
RESULT = "result<integer,text>"


def program(output, expression, *setup):
    return fn(1, "main", [], output, [*setup, "return " + expression])


def suite(exe, work, out):
    old = work / "previous.exe"
    with zipfile.ZipFile(PRIOR / "trial-runtime.zip") as archive:
        old.write_bytes(archive.read("build/omnis.exe"))
    previous = json.loads((PRIOR/"manifest.json").read_bytes())["executable"]
    assert previous == sha(old.read_bytes())
    checked = {}

    def check(name, text, expected, paths=(), options=()):
        raw, package, image = forms(exe, work, name, text)
        assert image.read_bytes()[8] == 16
        for file in (raw, package, image):
            for mode in (("run",) if file==image else ("run","run-ir")):
                value=call(exe, mode, file,*options).decode().strip()
                assert value==expected, (name,mode,file.suffix,value,expected)
            if paths:
                trace = call(exe, "trace-operands", file, "--members",*options)
                for path, value, producers in paths:
                    args = [a for key in path for a in ("--member",key)]
                    projected = json.loads(call(exe,"result-at",file,*args,*options))
                    assert projected["value"] == value
                    packet = explain(io.BytesIO(trace),member_path=path)
                    assert packet["allDataOriginsTraced"]
                    sources = [(packet["sites"][str(s[2])]["path"],s[-1]) for s in packet["steps"]
                               if s[1]=="literal" and len(s)>7]
                    assert sources == producers, (name, path, sources)
        checked[name] = expected
        return raw, package, image

    expected = "득점기록(원본: [5, 7], 정정: 있음([5, 8]))"
    raw, package, image = check("score-correction",EXAMPLE.read_text(encoding="utf8"),expected,[
        (["원본","2"],"7",[("2-2","7")]), (["정정","1"],"5",[("2-2","5")]),
        (["정정","2"],"8",[("2-3","2"),("2-4","8")])])
    call(old,"check",image,error="E_OBC")
    # No feature in the previous package: reproduce its original bytes and run both binaries.
    baseline = PRIOR/"score.ons"
    assert json.loads(package.read_bytes())["packageId"] != json.loads(baseline.read_bytes())["packageId"]
    images = [work / "prior.obc", work / "current.obc"]
    for engine, dest in zip((old,exe), images, strict=True):
        call(engine,"build",baseline,dest)
    assert images[0].read_bytes()==images[1].read_bytes()
    assert call(old,"run",images[0])==call(exe,"run",images[0])
    views = []
    for lang, spelling in (("en","list.replace"),("ko","목록.교체"),("both","목록(list).교체(replace)")):
        visible, restored = work/(lang+".omni"), work/(lang+".ons")
        call(exe,"unpack",package,visible,"--lang",lang,"--compact")
        assert spelling in visible.read_text(encoding="utf8")
        call(exe,"pack",restored,visible)
        assert restored.read_bytes()==package.read_bytes()
        views.append(lang)
    # Refactoring must find the replacement's third expression just as it
    # finds the list and the position. Edit by declaration ID and run both revisions.
    impact=json.loads(call(exe,"impact",package,"2-4"))
    assert [n["path"] for n in impact["directUses"]]==["2-5"]
    assert impact["revision"]==json.loads(package.read_bytes())["revision"]
    edited=work/"revised.ons"
    call(exe,"patch",package,impact["revision"],edited,impact["selected"]["id"],"value","9")
    assert call(exe,"run",edited).decode().strip()==expected.replace("[5, 8]","[5, 9]")
    assert call(exe,"run",package).decode().strip()==expected
    if out:
        for p in (raw,package,image): (out/("score"+p.suffix)).write_bytes(p.read_bytes())
        (out/"score.members.jsonl").write_bytes(call(exe,"trace-operands",package,"--members"))

    for i, expected in (("1","있음([8, 7])"),("2","있음([5, 8])"),("0","없음"),("-1","없음"),
                        ("3","없음"),("9"*90,"없음")):
        check("index-"+i[:4],program(OPT,f"list.replace([5,7],{i},8)"),expected)
    check("empty",program(OPT,"list.replace([],1,8)"),"없음")
    check("infer-from-sibling",program("list<option<list<option<integer>>>>","samples",
          "const samples value:[list.replace([],1,none),some([some(3)])]"),"[없음, 있음([있음(3)])]")
    check("wide",program(OPT,"list.replace([1],1,123456789012345678901234567890)"),
          "있음([123456789012345678901234567890])")
    check("new-none",program("option<list<option<integer>>>","list.replace([some(4)],1,none)"),"있음([없음])")
    check("identifier",program(OPT,"list.교체([replace,교체],2,replace)",
                               "const replace value:1","const 교체 value:2"),"있음([1, 1])")
    check("fork",program("list<option<list<integer>>>",
          "[some(a),some(b),list.replace(a,1,3),list.replace(b,2,4),some(a)]",
          "const a value:list.append([],1)","const b value:list.append(a,2)"),
          "[있음([1]), 있음([1, 2]), 있음([3]), 있음([1, 4]), 있음([1])]")
    check("nested",program("option<list<list<integer>>>","list.replace([[1],[2]],2,[3,4])"),
          "있음([[1], [3, 4]])",[(["2","2"],"4",[("1-2","4")])])
    check("iteration-snapshot",program("list<list<integer>>","[seen,xs]",
          "var xs type:list<integer> value:[1,2,3]","var seen type:list<integer> value:[]",
          "loop mode:each items:xs name:x\n@-1 set target:seen value:list.append(seen,x)"
          "\n@-2 match list.replace(xs,2,x+9)\n@-2-1 case pattern:some(ys)\n@-2-1-1 set target:xs value:ys"
          "\n@-2-2 case pattern:none"),"[[1, 2, 3], [1, 12, 3]]")
    check("miss",program(OPT,"list.replace([5],5,8)"),"없음")
    trace=call(exe,"trace-operands",work/"miss.ons","--members")
    miss=explain(io.BytesIO(trace))
    assert [s[-1] for s in miss["steps"] if s[1]=="literal"]==["5"]
    assert any(s["state"]=="out-of-range" and s["size"]==1 for s in miss["memberAccess"].values())
    worker=fn(2,"body",[],"result<"+OPT+",text>",["return ok(list.replace([4,5],2,9))"])
    _,_,job=check("task",worker+entry(OPT,"text",()),"성공(성공(있음([4, 9])))",
                 [(["2"],"9",[("2-2","2"),("2-2","9")])])
    assert job.read_bytes()[9]>=8
    source=fn(1,"body",[("inputFile","file.source")],"result<option<integer>,file.error>",[OPEN,
        "match list.replace([3],1,4+0)\n@-1 case pattern:none\n@-1-1 return ok(none)"
        "\n@-2 case pattern:some(xs)\n@-2-1 match xs[1]\n@-2-1-1 case pattern:none\n@-2-1-1-1 return ok(none)"
        "\n@-2-1-2 case pattern:some(offset)\n@-2-1-2-1 return file.byte_at(r,offset)"])+entry()
    grant=("--read-file",ROOT/"examples/files/인사.txt")
    for file in check("file-offset",source,"성공(성공(있음(83)))",options=grant):
        trace=call(exe,"trace-operands",file,"--members",*grant)
        answer=explain(io.BytesIO(trace),file_read=1)
        assert answer["fileRead"]["offset"]==4 and answer["allDataOriginsTraced"]
        assert [s[-1] for s in terms(answer)["steps"] if s[1]=="literal"]==["4","0"]
    # A feature envelope must also identify the correct base profile.
    from test_bytecode import seal
    def reject_profile(name,binary):
        dest=work/(name+".obc")
        dest.write_bytes(seal(binary))
        call(exe,"check",dest,error="E_OBC")
    base_bytes=images[0].read_bytes()[:-64]
    new_bytes=image.read_bytes()[:-64]
    reject_profile("spurious-feature",base_bytes[:8]+bytes([16])+base_bytes[8:])
    reject_profile("missing-feature",new_bytes[:8]+new_bytes[9:])
    reject_profile("recursive-feature",new_bytes[:9]+bytes([16])+new_bytes[10:])
    opt_results = "option<list<"+RESULT+">>"
    # The displaced slot has been handled. The retained and newly introduced
    # results both move into the return value, with their distinct payloads.
    check("pending-survivors",program(opt_results,'list.replace([prior,err("keep")],1,err("new"))',
          "const prior type:"+RESULT+" value:ok(1)",
          "match prior\n@-1 case pattern:ok(n)\n@-2 case pattern:err(e)"),
          '있음([실패("new"), 실패("keep")])')
    # Bounds do not suppress evaluation of the third argument.
    check("eager",fn(2,"value",[],RESULT,['return err("read failed")'])+
          program("result<"+OPT+",text>","ok(list.replace([5],0,propagate(value())))"),
          '실패("read failed")')
    # A stored original may be examined after the edit. In both branches
    # iteration handles every owed result in the original and in the candidate.
    inspect="\n@-1 case pattern:ok(n)\n@-2 case pattern:err(e)"
    check("named-owner",program("integer","7",
          "const x type:"+RESULT+" value:ok(8)",'const xs type:list<'+RESULT+'> value:[err("old")]',
          "const proposal value:list.replace(xs,1,x)","match x"+inspect,
          "loop mode:each items:xs name:r\n@-1 match r\n@-1-1 case pattern:ok(n)\n@-1-2 case pattern:err(e)",
          "match proposal\n@-1 case pattern:none\n@-2 case pattern:some(ys)\n@-2-1 loop mode:each items:ys name:r"
          "\n@-2-1-1 match r\n@-2-1-1-1 case pattern:ok(n)\n@-2-1-1-2 case pattern:err(e)"),"7")
    # Keeps source and newly allocated list elements alive under frequent collection.
    check("repeat",program("list<integer>","[list.length(xs),sum]",
          "var xs type:list<integer> value:[1,2,3]","var sum type:integer value:0",
          "loop mode:times count:300\n@-1 match list.replace(xs,2,sum+1)\n@-1-1 case pattern:some(ys)"
          "\n@-1-1-1 set target:xs value:ys\n@-1-1-2 set target:sum value:sum+1\n@-1-2 case pattern:none"),"[3, 300]")
    # A position-by-position independent oracle. Each length uses one
    # shared input, read back after all the attempts at that length.
    grid=["var answers type:list<"+OPT+"> value:[]"]
    expected_grid=[]
    grid_edits=0
    for size in range(9):
        original=[(i*3+size)%5 for i in range(size)]
        name=f"xs{size}"
        grid.append(f"const {name} type:list<integer> value:{original}")
        for index in range(-1,size+2):
            grid_edits+=1
            fresh=100+grid_edits
            grid.append(f"set target:answers value:list.append(answers,list.replace({name},{index},{fresh}))")
            result=original.copy()
            if 1<=index<=size:
                result[index-1]=fresh
                expected_grid.append(f"있음({result})")
            else:
                expected_grid.append("없음")
        grid.append(f"set target:answers value:list.append(answers,some({name}))")
        expected_grid.append(f"있음({original})")
    check("all-small-positions",program("list<"+OPT+">","answers",*grid),"["+", ".join(expected_grid)+"]")
    rejected={}
    for name,code,text in [
        ("index-type","E_TYPE",program(OPT,'list.replace([1],"1",2)')),
        ("item-type","E_TYPE",program(OPT,'list.replace([1],1,"2")')),
        ("list-type","E_TYPE",program(OPT,'list.replace(3,1,2)')),
        ("arity","E_SYNTAX",program(OPT,'list.replace([1],1)')),
        ("silent-fallback","E_TYPE",program("list<integer>",'list.replace([1],1,2)')),
        ("discard-old","E_UNHANDLED",program(opt_results,'list.replace([err("old")],1,ok(8))')),
        ("discard-new","E_UNHANDLED",program(opt_results,'list.replace([],1,err("new"))')),
        ("dynamic-new","E_UNHANDLED",program(opt_results,'list.replace(xs,at,err("new"))',
             'const xs type:list<'+RESULT+'> value:[]','const at value:1')),
        ("named-undischarged","E_UNHANDLED",program(opt_results,"list.replace(xs,1,x)",
             'const xs type:list<'+RESULT+'> value:[err("old")]','const x type:'+RESULT+' value:ok(8)')),
    ]:
        source=work/(name+".omni")
        source.write_text(text,encoding="utf8")
        call(exe,"check",source,error=code)
        dest=work/(name+".obc")
        call(exe,"build",source,dest,error=code)
        assert not dest.exists()
        rejected[name]=code
    return {"runtime":sha(exe.read_bytes()),"previous":previous,"programs":checked,"rejected":rejected,
            "languages":views,"oldImageBytesEqual":True,"rejectedProfiles":3,"oracleEdits":grid_edits,
            "editedId":impact["selected"]["id"],"revised":json.loads(edited.read_bytes())["revision"]}


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("exe",nargs="?",type=Path,default=ROOT/"build/omnis.exe")
    parser.add_argument("--out",type=Path)
    parser.add_argument("--report",type=Path)
    args=parser.parse_args()
    if args.out: args.out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        result=suite(args.exe.resolve(),Path(tmp),args.out)
    dest=args.report or (args.out/"verification.json" if args.out else None)
    if dest: dest.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print(f'PASS {len(result["programs"])} programs, {len(result["rejected"])} rejections, three language projections')
