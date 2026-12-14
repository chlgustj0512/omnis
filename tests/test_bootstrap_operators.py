"""Run the live Omnis operator contracts through actual source, package and image entry points."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from functools import partial
from itertools import product
import json
from pathlib import Path
import statistics
import tempfile
import time
from unittest.mock import patch

from test_bootstrap_bind import rebuild
from test_bootstrap_calls import diagnostic, packaged
from test_bootstrap_expr import EXE, ROOT, corpus, digest, prepare, run, run_examples
from build_expr import BIND_LINKER, FLOW_SOURCE, checked_locals, compile_program, prepare_binder
from source_fixture import fixed_id
from operator_owners import catalog, query

GAME = ROOT / "examples/numbers/조명눈금.omni"
OUT = ROOT / "output/bootstrap-operators-0.23"
OPERATORS = ("+","-","*","/","%","^","=","!=","<","<=",">",">=","and","or","structural_equal")
TYPES = ("integer","rational","boolean","logic","text","signed<4>","unsigned<4>","bits<4>",
         "option<logic>","observation<integer>")


def execute(artifact):
    cases = [
        ([], "1/2"), (["밝기비율","--arg","1"], "1/8"),
        (["한단계높임","--arg","254"], "성공(255)"), (["한단계높임","--arg","255"], '실패("E_RANGE")'),
        (["같은측정","--arg",'미확인("대기")',"--arg",'미확인("대기")'], "모름"),
        (["같은기록","--arg",'미확인("대기")',"--arg",'미확인("대기")'], "참"),
        (["같은기록","--arg",'미확인("대기")',"--arg",'미확인("중단")'], "거짓"),
        (["같은측정","--arg","확인(1)","--arg","확인(2)"], "거짓"),
    ]
    for args,expected in cases:
        assert run([EXE,"run",artifact,*args]).decode().strip()==expected,(artifact,args)
    return cases


def expected_type(op,a,b):
    exact={"integer","rational"}
    truth={"boolean","logic"}
    equal=op in ("=","!=")
    order=op in ("<","<=",">",">=")
    if any(t.startswith(("signed<","unsigned<")) for t in (a,b)):
        if a==b and (equal or order):
            return "boolean"
        return f"result<{a},text>" if a==b and op in ("+","-","*") else None
    if op=="structural_equal":
        return "boolean" if a==b=="observation<integer>" else None
    if op in ("and","or"):
        return ("logic" if "logic" in (a,b) else "boolean") if {a,b}<=truth else None
    if equal or order:
        if {a,b}<=exact or (equal and (a==b or {a,b}<=truth)):
            return "logic" if any("logic" in t or "observation" in t for t in (a,b)) else "boolean"
        return None
    if not {a,b}<=exact or (op=="%" and {a,b}!={"integer"}) or (op=="^" and b!="integer"):
        return None
    return "rational" if op in ("/","^") or "rational" in (a,b) else "integer"


def matrix(work,binder):
    successful,invalid=[],[]
    for op,a,b in product(OPERATORS,TYPES,TYPES):
        expected=expected_type(op,a,b)
        expr="관측.구조같음(x,y)" if op=="structural_equal" else f"x {op} y"
        (successful if expected else invalid).append((op,a,b,expr,expected))
    for op,a in product(("+","-","not"),TYPES):
        expected=None
        if op=="not":
            if a in ("logic","boolean"):
                expected=a
        elif a.startswith(("signed<","unsigned<")):
            expected=f"result<{a},text>" if op=="-" else a
        elif a in ("integer","rational"):
            expected=a
        (successful if expected else invalid).append((op,a,None,f"{op} x",expected))

    def declaration(n,t):
        _,a,b,expr,expected=t
        rows=[f"{n} function f{n}",f"{n}-1 input x type:{a}"]
        if b:
            rows.append(f"{n}-2 input y type:{b}")
        rows.extend((f"{n}-3 output {expected or 'integer'}",f"{n}-4 return {expr}"))
        return "\n".join(rows)+"\n"

    src=work/"accepted.omni"
    src.write_text("".join(declaration(i,t) for i,t in enumerate(successful,1)),encoding="utf8")
    run([EXE,"check",src])
    answers=checked_locals(src,binder,operators=True)["operators"]
    assert len(answers)==len(successful)
    actual={r["function"]["name"]:r for r in answers}
    for i,(op,a,b,_,expected) in enumerate(successful,1):
        row=actual[f"f{i}"]
        assert (row["op"],row["type"])==(op,expected)
        assert [x["type"] for x in row["operands"]]==([a,b] if b else [a])

    def reject(item):
        i,case=item
        src=work/f"bad-{i}.omni"
        src.write_text(declaration(1,case),encoding="utf8")
        native=diagnostic([EXE,"check",src],"E_TYPE")
        own=diagnostic([BIND_LINKER,"--operator-contracts","--operator-view",src,binder],"E_TYPE")
        assert own==native,(case,native,own)
        return own.split(" E_TYPE: ",1)[-1]

    with ThreadPoolExecutor(max_workers=4) as pool:
        messages=list(pool.map(reject,enumerate(invalid)))
    return {"types":TYPES,"binaryOperators":OPERATORS,"accepted":len(successful),"rejected":len(invalid),
            "passedByOperator":{op:sum(t[0]==op for t in successful) for op in (*OPERATORS,"not")},
            "diagnostics":{msg:messages.count(msg) for msg in sorted(set(messages))}}


def focused(work,binder,build):
    regular=work/"native.obc"
    own=work/"own.obc"
    run([EXE,"build",GAME,regular])
    receipt=build(GAME,own)
    assert regular.read_bytes()==own.read_bytes()
    assert execute(GAME)==execute(own)
    dataset=[
        ("positive-power","integer","2^3","8"),("power-zero","integer","2^0","1"),
        ("negative-power","rational","2^(-3)","1/8"),("exact-mixed","rational","1/3+2/7","13/21"),
        ("bigint","integer","(2^100)+1","1267650600228229401496703205377"),
        ("fixed-left","result<signed<4>,text>","signed<4>.of(7)+1",'실패("E_RANGE")'),
        ("fixed-right","result<signed<4>,text>","-8+signed<4>.of(1)","성공(-7)"),
        ("fixed-negation","result<signed<4>,text>","-signed<4>.of(-8)",'실패("E_RANGE")'),
        ("short-and","logic","false and (1/0=0)","거짓"),
        ("unknown-or","logic","논리.모름 or true","참"),
        ("nested-unknown","logic","[논리.모름]=[논리.모름]","모름"),
        ("nominal-equal","boolean","R(x:1)=R(x:1)","참"),
    ]
    edges=("1 record R\n1-1 field x type:integer\n"+
           "".join(f"{i} function case{i}\n{i}-1 output {t}\n{i}-2 return {expr}\n"
                   for i,(_,t,expr,_) in enumerate(dataset,2))+
           "20 function variable\n20-1 input e type:integer\n20-2 output rational\n20-3 return 2^e\n")
    pkg=packaged(work,edges,"operators-edges")
    native=work/"edges-seed.obc"
    image=work/"edges-own.obc"
    run([EXE,"build",pkg,native]); build(pkg,image)
    assert native.read_bytes()==image.read_bytes()
    for i,(_,_,_,value) in enumerate(dataset,2):
        for artifact in (pkg,native,image):
            assert run([EXE,"run",artifact,f"case{i}"]).decode().strip()==value,(i,artifact,value)
    for exponent,want in ((-5,"1/32"),(0,"1"),(3,"8")):
        for artifact in (pkg,native,image):
            assert run([EXE,"run",artifact,"variable","--arg",str(exponent)]).decode().strip()==want
    all_rows=checked_locals(pkg,binder,operators=True)
    selected=checked_locals(pkg,binder,operators=True,op="/")
    assert selected=={**all_rows,"operators":[r for r in all_rows["operators"] if r["op"]=="/"]}
    assert selected["operators"]
    scope=fixed_id("operators-edges/1/5-2")
    assert checked_locals(pkg,binder,operators=True,op="/",statement=scope)["operators"]==[
        r for r in selected["operators"] if r["statement"]["id"]==scope]
    record=fixed_id("operators-edges/1/1")
    assert next(r for r in all_rows["operators"] if r["function"]["name"]=="case13")["operands"]==[
        {"type":"R","canonicalType":["record",record]}]*2
    assert checked_locals(pkg,binder,operators=True,op="그리고")["operators"]==[
        r for r in all_rows["operators"] if r["op"]=="and"]
    failures={
        "implicit-width-range":("result<unsigned<4>,text>","16+unsigned<4>.of(0)","E_RANGE"),
        "unhandled":("integer","unsigned<4>.of(15)+1","E_UNHANDLED"),
        "nominal-mismatch":("boolean","R(x:1)=S(x:1)","E_TYPE"),
    }
    rejected={}
    for name,(t,expr,code) in failures.items():
        src=work/(name+".omni")
        tail="1-2 const v value:"+expr+"\n1-3 return 0" if name=="unhandled" else "1-2 return "+expr
        src.write_text(f"1 function main\n1-1 output {t}\n"+tail+
                       "\n2 record R\n2-1 field x type:integer\n3 record S\n3-1 field x type:integer\n",encoding="utf8")
        control=diagnostic([EXE,"check",src],code)
        assert control==diagnostic([BIND_LINKER,"--operator-contracts","--operator-view",src,binder],code)
        rejected[name]=control.replace(str(src),src.name)

    policy=(work/"연산검사기.omni").read_text(encoding="utf8")
    rule='14-19-1-1 반환 "rational"'
    assert policy.count(rule)==1
    for replacement,code in (("arithmetic","E_TYPE"),("invalid-response","E_BIND_PROFILE")):
        src=work/(replacement+".omni"); kernel=src.with_suffix(".obc")
        src.write_text(policy.replace(rule,'14-19-1-1 반환 "'+replacement+'"'),encoding="utf8")
        run([EXE,"build",src,kernel])
        diagnostic([BIND_LINKER,"--operator-contracts","--operator-view",GAME,kernel],code)
    return {"imageSha256":digest(own),"bytes":own.stat().st_size,"receipt":receipt,"values":execute(own),
            "edges":dataset,"variablePower":[[-5,"1/32"],[0,"1"],[3,"8"]],"rejected":rejected,
            "projectionEqualsFilter":True,"recordTypeId":record,"changedRuleRejected":True,"unknownResponseRejected":True}


def timing(work,expr,flow,binder):
    names=["seed","context","operators"]
    times={name:[] for name in names}
    for i in range(7):
        digests=[]
        for name in names[i%3:]+names[:i%3]:
            dest=work/f"{name}{i}.obc"
            start=time.perf_counter()
            if name=="seed":
                run([EXE,"build",GAME,dest])
            else:
                compile_program(GAME,dest,compiler=expr,flow_compiler=flow,binding_compiler=binder,
                                context=True,operators=name=="operators")
            times[name].append(round(1000*(time.perf_counter()-start),3))
            digests.append(digest(dest))
        assert len(set(digests))==1
    return {"samplesMs":times,"medianMs":{k:statistics.median(v) for k,v in times.items()}}


def discovery(work,binder,out):
    from test_bootstrap_calls import LIB, LOCK, START
    linked=checked_locals(START,binder,operators=True,op="+",lock=LOCK,libraries=[LIB])
    assert linked["lockSha256"]==digest(LOCK) and len(linked["units"])==2
    plus,=linked["operators"]
    assert plus["function"]["module"]=="경기" and plus["function"]["unit"]==1
    text=("1 function divide module:A visibility:public\n1-1 input x type:integer\n1-2 output rational\n"
          "1-3 return x/2 + x/3\n2 function divide module:B visibility:public\n2-1 input x type:integer\n"
          "2-2 output rational\n2-3 return x/5\n3 function main\n3-1 output rational\n3-2 return A::divide(6)\n")
    pkg=packaged(work,text,"owner-scope")
    select=partial(query,op="/",inputs=["integer","integer"],result="rational",compiler=binder)
    candidate=work/"renamed.ons"
    unclear=select(pkg,rename="split",destination=candidate)
    assert unclear["status"]=="ambiguous" and not candidate.exists()
    assert sorted(m["occurrences"] for m in unclear["matches"])==[1,2]
    assert select(pkg,module="unknown",rename="split",destination=candidate)["status"]=="missing" and not candidate.exists()
    change=select(pkg,module="A",revision=unclear["revision"],rename="split",destination=candidate)
    assert change["status"]=="renamed" and change["matches"][0]["occurrences"]==2
    before,after=(json.loads(f.read_bytes()) for f in (pkg,candidate))
    old,new=({n["id"]:n for n in d["nodes"]} for d in (before,after))
    uid=fixed_id("owner-scope/1/1")
    assert old.keys()==new.keys() and [k for k in old if old[k]!=new[k]]==[uid]
    assert run([EXE,"run",pkg])==run([EXE,"run",candidate]) and run([EXE,"run",candidate]).decode().strip()=="5"
    assert run([EXE,"run",candidate,"B::divide","--arg","6"]).decode().strip()=="6/5"
    menu=catalog(pkg,compiler=binder)
    index=menu["menu"].index(["/",["integer","integer"],"rational",2])
    nofile=work/"no-menu.ons"
    ambiguous=catalog(pkg,compiler=binder,window=menu["window"],entry=index,rename="both",destination=nofile)
    assert ambiguous["status"]=="ambiguous" and not nofile.exists()
    narrow=catalog(pkg,module="A",compiler=binder)
    i=narrow["menu"].index(["/",["integer","integer"],"rational",1])
    assert catalog(pkg,module="B",compiler=binder,window=narrow["window"],entry=i,
                   rename="wrongScope",destination=nofile)["status"]=="stale" and not nofile.exists()
    assert catalog(candidate,module="A",compiler=binder,window=narrow["window"],entry=i,
                   rename="wrongVersion",destination=nofile)["status"]=="stale" and not nofile.exists()
    other=work/"same-candidate.ons"
    assert catalog(pkg,module="A",compiler=binder,window=narrow["window"],entry=i,
                   rename="split",destination=other)["status"]=="renamed" and other.read_bytes()==candidate.read_bytes()
    for invalid in (-1,len(narrow["menu"]),True):
        try:
            catalog(pkg,module="A",compiler=binder,window=narrow["window"],entry=invalid,rename="bad",destination=nofile)
        except ValueError:
            assert not nofile.exists()
        else:
            raise AssertionError("out-of-window selection")
    stale=work/"stale.ons"
    assert select(candidate,module="A",revision=before["revision"],rename="late",destination=stale)["status"]=="stale"
    assert not stale.exists()
    nominal=packaged(work,"1 record R\n1-1 field v type:integer\n2 function eq\n2-1 input x type:R\n"
                     "2-2 input y type:R\n2-3 output boolean\n2-4 return x=y\n","owner-nominal")
    key=["record",fixed_id("owner-nominal/1/1")]
    assert query(nominal,"=",["R","R"],"boolean",compiler=binder)["status"]=="missing"
    assert query(nominal,"=",[key,key],"boolean",compiler=binder)["status"]=="unique"
    light=packaged(work,GAME.read_text(encoding="utf8"),"light-operator-demo")
    light_menu=catalog(light,compiler=binder)
    exact=light_menu["menu"].index(["/",["integer","integer"],"rational",1])
    draft=work/"조명후보.ons"
    picked=catalog(light,compiler=binder,entry=exact,window=light_menu["window"],rename="점등비율",destination=draft)
    assert picked["status"]=="renamed" and run([EXE,"run",draft]).decode().strip()=="1/2"
    assert run([EXE,"run",draft,"점등비율","--arg","1"]).decode().strip()=="1/8"
    before,after=(json.loads(p.read_bytes()) for p in (light,draft))
    expected=picked["matches"][0]["function"]["id"]
    for n in before["nodes"]:
        if n["id"]==expected:
            assert n["attributes"]["name"]=="밝기비율"
            n["attributes"]["name"]="점등비율"
    assert before["nodes"]==after["nodes"]
    (out/"조명원본.ons").write_bytes(light.read_bytes())
    (out/"조명후보.ons").write_bytes(draft.read_bytes())
    return {"linked":linked,"ambiguous":unclear,"renamed":change,"ids":len(old),"staleRejected":True,
            "light":{"menu":light_menu,"entry":exact,"change":picked,"output":"1/2"},
            "menu":menu,"oneModuleMenu":narrow,"menuCandidateMatchesTypedEdit":True,
            "nominalTypeKey":key,"main":"5","otherModule":"6/5"}


def width_cost(work,binder,previous,expr,flow):
    if previous is None:
        raise ValueError("같은 검사기를 사용한 최적화 전 연결기를 --previous-linker로 지정하세요.")
    fixtures={"light":GAME,"compiler":work/"식생성기.omni"}
    result={}
    for label,src in fixtures.items():
        args=["--operator-contracts","--operator-view",src,binder]
        assert run([previous,*args])==run([BIND_LINKER,*args])
        # Checking sites traverses the same source without serializing every operator.
        args=["--operator-contracts","--sites",src,binder]
        samples={"before":[],"after":[]}
        for i in range(11):
            paths=[("before",previous),("after",BIND_LINKER)]
            if i%2: paths.reverse()
            outputs=[]
            for key,path in paths:
                start=time.perf_counter()
                outputs.append(run([path,*args]))
                if i: samples[key].append(round(1000*(time.perf_counter()-start),3))
            assert outputs[0]==outputs[1]
        result[label]={"inputSha256":digest(src),"samplesMs":samples,
                       "medianMs":{k:statistics.median(v) for k,v in samples.items()}}
    calls={}
    images=[]
    for name,linker in (("before",previous),("after",BIND_LINKER)):
        dest=work/(name+".obc")
        with patch("build_expr.BIND_LINKER",linker):
            receipt=compile_program(GAME,dest,compiler=expr,flow_compiler=flow,
                                    binding_compiler=binder,operators=True)
        calls[name]=receipt["localContracts"]
        images.append(digest(dest))
    assert images[0]==images[1] and calls["after"]["operatorWidthChecks"]<calls["before"]["operatorWidthChecks"]
    return {"checks":result,"lightContractCalls":calls,"lightImageSha256":images[0],
            "baselineLinkerSha256":digest(previous),
            "baselineVmSha256":digest(previous.with_name("omnis-local-vm.dll"))}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite",choices=("focused","matrix","self","corpus","examples","time","width-cost","discovery"))
    parser.add_argument("--out",type=Path,default=OUT)
    parser.add_argument("--previous-linker",type=Path)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        binder=prepare_binder(work,None,EXE,operators=True)
        expr=prepare(work); flow=work/"flow.obc"
        run([EXE,"build",FLOW_SOURCE,flow])
        build=partial(compile_program,compiler=expr,flow_compiler=flow,binding_compiler=binder,operators=True)
        if args.suite=="focused": result=focused(work,binder,build)
        elif args.suite=="matrix": result=matrix(work,binder)
        elif args.suite=="discovery": result=discovery(work,binder,args.out)
        elif args.suite=="corpus": result=corpus(work,expr,EXE,build)
        elif args.suite=="examples": result=run_examples(work,expr,args.out,build)
        elif args.suite=="time": result=timing(work,expr,flow,binder)
        elif args.suite=="width-cost": result=width_cost(work,binder,args.previous_linker,expr,flow)
        else:
            result=rebuild(work,expr,flow,binder,args.out,contract_source=work/"연산검사기.omni",operators=True,
                           game_source=GAME,verify_game=execute)
            assert all(build["localContracts"]["operatorChecks"] for g in result["generations"][1:] for build in g["builds"])
    result.update(compilerSha256=digest(EXE),linkerSha256=digest(BIND_LINKER),
                  vmSha256=digest(BIND_LINKER.with_name("omnis-local-vm.dll")))
    (args.out/f"{args.suite}.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",args.suite)


if __name__=="__main__":
    main()
