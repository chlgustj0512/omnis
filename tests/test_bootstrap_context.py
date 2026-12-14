"""Check executable type evidence, revision-scoped views and the seed against each other."""
import argparse
from functools import partial
import json
from pathlib import Path
import statistics
import subprocess
import tempfile
import time

from test_bootstrap_bind import rebuild
from test_bootstrap_calls import diagnostic, packaged
from test_bootstrap_expr import EXE, ROOT, corpus, digest, prepare, run, run_examples
from build_expr import BIND_LINKER, FLOW_SOURCE, checked_locals, compile_program, expand_contexts, prepare_binder
from source_fixture import fixed_id

GAME = ROOT / "examples/collections/미등록점수.omni"
OUT = ROOT / "output/bootstrap-context-0.23"


def execute(image):
    result = run([EXE, "run", image]).decode().strip()
    assert result == "[없음, 있음(0), 없음]", result
    return result


def focused(work, binder, build, previous):
    def source(expr, typ=None, declarations=""):
        annotation = f" type:{typ}" if typ else ""
        return ("1 function main\n1-1 output integer\n" +
                f"1-2 const values{annotation} value:{expr}\n1-3 return list.length(values)\n" + declarations)

    valid = {
        "none-first": ("[none,some(0)]", None),
        "lookup-first": ("[list.at([],1),some(0)]", None),
        "lookup-last": ("[some(0),[][1]]", None),
        "append-first": ("[list.append([],none),[some(3)]]", None),
        "append-last": ("[[some(3)],list.append([],none)]", None),
        "replace": ("[list.replace([],1,none),some([some(0)])]", None),
        "numeric": ("[1,2.5]", None),
        "numeric-reversed": ("[2.5,1]", None),
        "logic": ("[true,논리.모름]", None),
        "explicit": ("list<option<integer>>.of(none,some(0))", None),
        "all-absent-typed": ("[none,list.at([],2)]", "list<option<integer>>"),
        "observation": ('[미확인("대기"),확인(0)]', None),
    }
    records = "2 record R\n2-1 field score type:integer\n3 record S\n3-1 field score type:integer\n"
    invalid = {
        "no-evidence": (source("[list.at([],1),none]"), "E_TYPE"),
        "complementary-results": (source('[ok(1),err("x")]'), "E_TYPE"),
        "two-empty": (source("[[],[]]"), "E_TYPE"),
        "depth-bound": (source("[[]"+"[1]"*140+",none]"), "E_RESOURCE"),
        "mixed-index": (source('[list.at([],"1"),some(0)]'), "E_TYPE"),
        "bool-and-number": (source("[true,1]"), "E_TYPE"),
        "nominal": (source("[some(R(score:3)),some(S(score:3))]", declarations=records), "E_TYPE"),
        "array-extent": (source("[array<integer,2>.of(1)]"), "E_ARRAY_SIZE"),
        "incomplete-declaration": ("1 function main\n1-1 output list<option<integer>>\n"
                                   "1-2 const x value:none\n1-3 return [x,some(0)]\n", "E_TYPE"),
    }
    results, rejections = {}, {}
    for name,(expr,typ) in valid.items():
        src = work / (name + ".omni")
        src.write_text(source(expr,typ), encoding="utf8")
        native, own = work / (name+"-native.obc"), work / (name+"-own.obc")
        run([EXE,"build",src,native])
        stats = build(src,own)
        assert native.read_bytes()==own.read_bytes()
        assert run([EXE,"run",own]).decode().strip()=="2"
        view = checked_locals(src,binder,context=True,statement="1-2")
        row = {"type":view["contexts"][0]["type"], "basis":[n["basis"] for n in view["contexts"]],
               "byteIdentical":True, "checks":stats["localContracts"]}
        if previous:
            before = work / (name+"-before.obc")
            p = subprocess.run([previous,"build",src,before],capture_output=True,timeout=60)
            if p.returncode:
                assert b"E_TYPE" in p.stderr
                row["previous"]="E_TYPE"
            else:
                assert before.read_bytes()==own.read_bytes()
                row["previous"]="identical"
        results[name]=row
    assert results["numeric"]["type"]==results["numeric-reversed"]["type"]=="list<rational>"
    assert results["logic"]["type"]=="list<logic>"
    for name,(code,error) in invalid.items():
        src = work / (name + ".omni")
        src.write_text(code,encoding="utf8")
        msg = diagnostic([EXE,"check",src],error)
        assert msg==diagnostic([BIND_LINKER,"--context-contracts","--context-view",src,binder],error)
        rejections[name]=msg.replace(str(src),src.name)
    base = packaged(work,GAME.read_text(encoding="utf8"),"signups")
    statement = fixed_id("signups/1/1-3")
    before = checked_locals(base,binder,context=True,statement=statement)
    context_rows = before["contexts"]
    original_rows=checked_locals(GAME,binder,context=True,statement="1-3")["contexts"]
    assert [v["basis"] for v in original_rows]==["siblings","option-element","expected","payload","expected"]
    assert [v["basis"] for v in context_rows]==["annotation","option-element","annotation","annotation","annotation"]
    assert [v["type"] for v in context_rows]==[v["type"] for v in original_rows]
    assert all(v["statement"]["id"]==statement for v in context_rows)
    assert not checked_locals(base,binder,context=True,statement=fixed_id("signups/1/2-2"))["contexts"]
    diagnostic([BIND_LINKER,"--context-contracts","--context-view",base,"1-3",binder],"E_VIEW")
    after = work / "renamed.ons"
    decl = fixed_id("signups/1/1-1")
    run([EXE,"patch",base,before["revision"],after,decl,"name","접수점수"])
    changed = checked_locals(after,binder,context=True,statement=statement)
    assert changed["revision"]!=before["revision"] and changed["contexts"]==context_rows
    docs = [json.loads(p.read_bytes()) for p in (base,after)]
    a,b=({n["id"]:n for n in doc["nodes"]} for doc in docs)
    assert a.keys()==b.keys() and [k for k in a if a[k]!=b[k]]==[decl]
    assert execute(base)==execute(after)
    nominal=packaged(work,source("[list.at([],1),some(R(score:3))]",declarations=records),"nominal-view")
    types=checked_locals(nominal,binder,context=True,statement=fixed_id("nominal-view/1/1-2"))["contexts"]
    record_id=fixed_id("nominal-view/1/2")
    assert types[0]["canonicalType"]==["list",["option",["record",record_id]]]
    assert all(record_id in str(r["canonicalType"]) for r in types)
    stale=work/"stale.ons"
    diagnostic([EXE,"patch",after,before["revision"],stale,decl,"name","기록점수"],"E_REVISION")
    assert not stale.exists()
    # Change just one Omnis rule. The same native linker must use its answer.
    original=(work/"문맥검사기.omni").read_text(encoding="utf8")
    old_rule='9-11-1-1 반환 "option-element"'
    assert original.count(old_rule)==1
    mutant=work/"mutant.omni"
    mutant.write_text(original.replace(old_rule,'9-11-1-1 반환 "collection"'),encoding="utf8")
    altered=mutant.with_suffix(".obc")
    run([EXE,"build",mutant,altered])
    diagnostic([BIND_LINKER,"--context-contracts","--context-view",GAME,altered],"E_TYPE")
    return {"accepted":results,"rejected":rejections,"example":execute(GAME),"view":before,"sourceRows":original_rows,
            "oldCompiler":digest(previous) if previous else None,"preservedIds":len(a),"editedId":decl,
            "nominalType":types[0]["canonicalType"],"staleRejected":True,"mutatedRuleRejectedExample":True}


def views(work,binder):
    from benchmark import Counts
    from compare import wire
    count=Counts()
    results={}
    for functions in (2,24,97):
        text=GAME.read_text(encoding="utf8")+"".join(
            f"\n{n} 함수 접수{n}\n{n}-1 출력 목록<선택<정수>>\n{n}-2 반환 [있음({n}),없음]\n"
            for n in range(3,functions+1))
        base=packaged(work,text,f"views{functions}")
        sid=fixed_id(f"views{functions}/1/1-3")
        full=checked_locals(base,binder,context=True)
        small=checked_locals(base,binder,context=True,statement=sid)
        assert small=={**full,"contexts":[r for r in full["contexts"] if r["statement"]["id"]==sid]}
        assert [r["type"] for r in small["contexts"] if r["form"]=="at"]==["option<integer>"]
        cost={}
        for label,q,res in (("full",{},full),("selected",{"atStatement":sid},small)):
            request={"op":"show-context",**q}
            cost[label]={"rows":len(res["contexts"]),"requestAndResponse":count(wire([request,res]))}
            grouped=checked_locals(base,binder,context=True,statement=sid if q else None,grouped=True)
            assert expand_contexts(grouped)==res
            cost[label+"Grouped"]={"groups":len(grouped["groups"]),
                                   "requestAndResponse":count(wire([{**request,"group":True},grouped]))}
        results[str(functions)]=cost
    return {"cases":results,"modelCalls":0,"scope":"read-only; statement given; serialized request and response"}


def timing(work,expr,flow,binder):
    times={k:[] for k in ("seed","calls","context")}
    for i in range(5):
        order=list(times)
        hashes=[]
        for name in order[i%3:]+order[:i%3]:
            target=work/f"{name}-{i}.obc"
            start=time.perf_counter()
            if name=="seed":
                run([EXE,"build",GAME,target])
            else:
                compile_program(GAME,target,compiler=expr,flow_compiler=flow,binding_compiler=binder,
                                calls=True,context=name=="context")
            times[name].append(round(1000*(time.perf_counter()-start),3))
            hashes.append(digest(target))
        assert len(set(hashes))==1
    return {"samplesMs":times,"medianMs":{k:statistics.median(v) for k,v in times.items()}}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("suite",choices=("self","corpus","examples","focused","views","time"))
    parser.add_argument("--out",type=Path,default=OUT)
    parser.add_argument("--previous",type=Path,help="변경 전 기본 실행기를 지정하면 이전 승인 결과도 비교")
    args=parser.parse_args()
    args.out.mkdir(exist_ok=True,parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as directory:
        work=Path(directory)
        expr=prepare(work)
        binder=prepare_binder(work,None,EXE,context=True)
        flow=work/"flow.obc"
        run([EXE,"build",FLOW_SOURCE,flow])
        build=partial(compile_program,compiler=expr,flow_compiler=flow,binding_compiler=binder,context=True)
        if args.suite=="self":
            result=rebuild(work,expr,flow,binder,args.out,contract_source=work/"문맥검사기.omni",context=True,
                           game_source=GAME,verify_game=execute)
            assert all(g["builds"][0]["localContracts"]["contextSources"] for g in result["generations"][1:])
        elif args.suite=="corpus":
            result=corpus(work,expr,EXE,build)
            if args.previous:
                comparisons={}
                for i,(filename,record) in enumerate(result["byteIdentical"].items()):
                    old=work/f"old-{i}.obc"
                    src=ROOT/filename
                    if src==GAME:
                        diagnostic([args.previous,"build",src,old],"E_TYPE")
                        continue
                    run([args.previous,"build",src,old])
                    assert digest(old)==record["sha256"],filename
                    comparisons[filename]=digest(old)
                result.update(previousSha256=digest(args.previous),identicalToPrevious=comparisons)
        elif args.suite=="examples":
            result=run_examples(work,expr,args.out,build)
        elif args.suite=="focused":
            result=focused(work,binder,build,args.previous)
        elif args.suite=="views":
            result=views(work,binder)
        else:
            result=timing(work,expr,flow,binder)
    result.update(compilerSha256=digest(EXE),linkerSha256=digest(BIND_LINKER),
                  vmSha256=digest(BIND_LINKER.with_name("omnis-local-vm.dll")))
    (args.out/f"{args.suite}.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",args.suite)


if __name__=="__main__":
    main()
