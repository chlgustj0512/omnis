"""Evaluate signature-based search and renaming from a project, without supplying source locations."""
import argparse
import ast
from fractions import Fraction
from hashlib import sha256
from collections import Counter
import json
import operator
from pathlib import Path
import random
import tempfile

from benchmark import Counts, measure
from call_site_trials import main as trials
from compare import wire
from model_trials import MODEL
from operator_owners import ROOT, EXE, catalog, checked_locals, query, run, signature_menu
from source_fixture import fixed_id, pin
from build_expr import BIND_LINKER, prepare_binder

OUT=ROOT/"output/bootstrap-operators-0.23/discovery"
MODES=("omnis-inventory","omnis-query","python-inventory","python-query")
TASKS={
    "small":("정수 두 개를 나눠 정확한 분수를 만드는 연산이 들어 있는 함수의 이름을 정확몫으로 바꿔 줘.","small"),
    "medium":("두 정수를 나눈 나머지를 정수로 돌려주는 연산이 들어 있는 함수의 이름을 남은칸으로 바꿔 줘.","medium"),
    "large":("왼쪽 값은 분수이고 오른쪽 값은 정수인 나눗셈이 들어 있는 함수 이름을 조각몫으로 바꿔 줘.","large"),
}
PLANTED={"small":(2,("/","integer","integer"),"정확몫"),
         "medium":(24,("%","integer","integer"),"남은칸"),
         "large":(97,("/","rational","integer"),"조각몫")}
HOLDOUT_TASKS={
    "product":("정수 둘을 곱해서 정수를 돌려주는 곳을 찾아 함수 이름을 묶음수로 바꿔 줘.","product"),
    "difference":("분수에서 정수를 빼는 계산을 맡은 함수를 찾아 이름을 남은길이로 바꿔 줘.","difference"),
    "quotient":("앞에 놓인 정수를 뒤의 분수로 나누는 계산이 들어 있는 함수의 새 이름은 나눔비율이야.","quotient"),
}
HOLDOUT={"product":(5,("*","integer","integer"),"묶음수"),
         "difference":(32,("-","rational","integer"),"남은길이"),
         "quotient":(121,("/","integer","rational"),"나눔비율")}
RULE=("Translate the request into one typed search and rename. Use op for the operator, inputs for its two "
      "operand types in written order, result for its result type and name for the exact new Korean name. "
      "The tool searches the entire checked project, renames a unique owning function, then checks the candidate.")
ATOM={"type":"string","enum":["integer","rational"]}
SCHEMA={"type":"object","properties":{"op":{"type":"string","enum":["+","-","*","/","%"]},
        "inputs":{"type":"array","items":ATOM,"minItems":2,"maxItems":2},"result":ATOM,"name":{"type":"string"}},
        "required":["op","inputs","result","name"],"additionalProperties":False}
MENU_RULE=("Select one zero-based menu entry for the requested rename. Each row is [operator, input types in "
           "written order, result type, number of owning functions]. A unique owner is required. The editor "
           "already holds the exact new name and the window revision. Return only the entry number in JSON.")
MENU_SCHEMA={"type":"object","properties":{"entry":{"type":"integer","minimum":0}},
             "required":["entry"],"additionalProperties":False}
ALIASES={"integer":"int","rational":"Fraction"}


def result_type(op,a,b):
    return "rational" if op=="/" or "rational" in (a,b) else "integer"


def evaluate(op,x,y):
    return {"/":Fraction,"*":operator.mul,"-":operator.sub,"%":operator.mod,"+":operator.add}[op](x,y)


def make_source(size,target,key,holdout=False):
    names=[f"f{i:03d}" for i in range(1,size+1)]
    rng=random.Random(size*91)
    rng.shuffle(names)
    others=[("+","integer","integer"),("*","rational","integer"),("/","integer","rational"),
            ("/","rational","rational"),("-","integer","integer")]
    if holdout:
        others=[sig for sig in others if sig!=target]
    rows=[(name,*others[i%len(others)]) for i,name in enumerate(names)]
    pos=rng.randrange(size-1 if size>2 else size)
    goal=names[pos]
    rows[pos]=(goal,*target)
    if holdout:
        decoys=[i for i in range(size-1) if i!=pos]
        for i,sig in zip(rng.sample(decoys,2),[("+","rational","rational"),("-","integer","rational")],strict=True):
            rows[i]=(names[i],*sig)
    om=[]; py=["from fractions import Fraction\n"]
    for i,(name,op,a,b) in enumerate(rows,1):
        t=result_type(op,a,b)
        if size>2 and i==size:
            t=result_type(*target)
            om.append(f"{i} function verifyCall\n{i}-1 output {t}\n{i}-2 return {goal}(x:7,y:2)\n")
            py.append(f"def verifyCall() -> {ALIASES[t]}:\n    return {goal}(7,2)\n")
            continue
        om.append(f"{i} function {name}\n{i}-1 input x type:{a}\n{i}-2 input y type:{b}\n"
                  f"{i}-3 output {t}\n{i}-4 return x {op} y\n")
        expr="Fraction(x,y)" if op=="/" else f"x {op} y"
        py.append(f"def {name}(x: {ALIASES[a]}, y: {ALIASES[b]}) -> {ALIASES[t]}:\n    return {expr}\n")
    return pin("".join(om),key,1,True),"\n".join(py),goal,fixed_id(f"{key}/1/{pos+1}")


def python_rows(tree):
    types={v:k for k,v in ALIASES.items()}
    symbols={ast.Add:"+",ast.Sub:"-",ast.Mult:"*",ast.Mod:"%"}
    for fn in (n for n in tree.body if isinstance(n,ast.FunctionDef)):
        expr=fn.body[0].value
        if isinstance(expr,ast.BinOp):
            op=symbols[type(expr.op)]
            args=[expr.left,expr.right]
        elif isinstance(expr,ast.Call) and expr.func.id=="Fraction":
            op="/"; args=expr.args
        else:
            continue
        inputs={a.arg:types[a.annotation.id] for a in fn.args.args}
        yield [fn.name,op,[inputs[v.id] for v in args],types[fn.returns.id]]


def prepare_cases(work,count,menu_mode=False,holdout=False):
    kernel=prepare_binder(work,None,EXE,operators=True)
    planted=HOLDOUT if holdout else PLANTED
    views={m:{} for m in MODES}
    data={}; costs={}
    for goal,(size,target,new_name) in planted.items():
        source,py,fn,uid=make_source(size,target,"op-search-"+goal,holdout)
        path=work/(goal+".omni"); pkg=path.with_suffix(".ons")
        path.write_text(source,encoding="utf8"); run([EXE,"pack",pkg,path])
        report,om_cost=measure(lambda:checked_locals(pkg,kernel,operators=True))
        om_rows=[[r["function"]["name"],r["op"],[v["type"] for v in r["operands"]],r["type"]]
                 for r in report["operators"]]
        p_rows,py_cost=measure(lambda:list(python_rows(ast.parse(py))))
        assert sorted(om_rows)==sorted(p_rows)
        prepared=json.loads(pkg.read_bytes())
        data[goal]=(pkg,prepared,py,fn,uid)
        for lang,rows,rev in (("omnis",om_rows,report["revision"]),("python",p_rows,sha256(py.encode()).hexdigest())):
            for mode in ("query","inventory"):
                view={"review":rev}
                if mode=="inventory":
                    view.update(columns=["function","op","inputs","result"],rows=rows)
                if menu_mode:
                    frozen=signature_menu(rows,rev)
                    if holdout:
                        assert sum(v[-1]==1 for v in frozen["menu"])>=3
                    if lang=="omnis":
                        actual=catalog(pkg,compiler=kernel)
                        assert actual["window"]==frozen["window"] and actual["menu"]==frozen["menu"]
                    view.update(frozen,newName=new_name)
                views[lang+"-"+mode][goal]=view
        costs[goal]={"omnisInventory":om_cost,"pythonInventory":py_cost,"functions":size,
                     "operatorRows":len(om_rows),"sourceTokens":{"omnis":count(source),"python":count(py)}}
    def verify(mode,answer,goal):
        size,(symbol,a,b),new_name=planted[goal]
        pkg,base,py,gold,uid=data[goal]
        view=views[mode][goal]
        if menu_mode:
            if type(answer) is not dict or set(answer)!={"entry"} or type(answer["entry"]) is not int:
                raise ValueError("Supply the entry number.")
            entry=answer["entry"]
            if not 0<=entry<len(view["menu"]): raise ValueError("Choose an entry inside this window.")
            op,inputs,t,_=view["menu"][entry]
            answer={"op":op,"inputs":inputs,"result":t,"name":view["newName"]}
        elif type(answer) is not dict or set(answer)!=set(SCHEMA["required"]):
            raise ValueError("Supply the four fields of the search command.")
        if answer["name"]!=new_name:
            raise ValueError("The requested new name differs.")
        op,inputs,t=(answer[k] for k in ("op","inputs","result"))
        if op not in SCHEMA["properties"]["op"]["enum"] or not isinstance(inputs,list) or len(inputs)!=2 or not all(
                v in ("integer","rational") for v in [*inputs,t]):
            raise ValueError("Invalid search signature.")
        x=Fraction(7,3) if a=="rational" else 7
        y=Fraction(2,3) if b=="rational" else 2
        want=str(evaluate(symbol,x,y))
        caller_output=str(evaluate(symbol,7,2))
        if mode.startswith("omnis"):
            with tempfile.TemporaryDirectory(dir=work) as folder:
                dest=Path(folder)/"candidate.ons"
                if menu_mode:
                    res=catalog(pkg,entry=entry,window=view["window"],rename=view["newName"],destination=dest,compiler=kernel)
                else:
                    res=query(pkg,op,inputs,t,revision=base["revision"],rename=new_name,destination=dest,compiler=kernel)
                if res["status"]!="renamed": raise ValueError("Search returned "+res["status"])
                candidate=json.loads(dest.read_bytes())
                old,new=({n["id"]:n for n in d["nodes"]} for d in (base,candidate))
                if old.keys()!=new.keys() or [k for k in old if old[k]!=new[k]]!=[uid]:
                    raise ValueError("Candidate changed a different function.")
                assert new[uid]=={**old[uid],"attributes":{**old[uid]["attributes"],"name":new_name}}
                image=dest.with_suffix(".obc"); run([EXE,"build",dest,image])
                for artefact in (dest,image):
                    assert run([EXE,"run",artefact,new_name,"--arg",str(x),"--arg",str(y)]).decode().strip()==want
                    if size>2:
                        assert run([EXE,"run",artefact,"verifyCall"]).decode().strip()==caller_output
                revision=candidate["revision"]
        else:
            tree=ast.parse(py)
            rows=list(python_rows(tree))
            if menu_mode and signature_menu(rows,sha256(py.encode()).hexdigest())["window"]!=view["window"]:
                raise ValueError("Search window is stale.")
            names={name for name,sym,ins,res in rows if (sym,ins,res)==(op,inputs,t)}
            if len(names)!=1: raise ValueError("Search returned "+("ambiguous" if names else "missing"))
            selected,=names
            for n in ast.walk(tree):
                if isinstance(n,ast.FunctionDef) and n.name==selected: n.name=new_name
                if isinstance(n,ast.Call) and n.func.id==selected: n.func.id=new_name
            if ast.dump(tree)!=ast.dump(ast.parse(py.replace(gold,new_name))):
                raise ValueError("Candidate changed a different function.")
            scope={}
            exec(compile(tree,"<operator-control>","exec"),scope)
            assert str(scope[new_name](x,y))==want
            if size>2: assert str(scope["verifyCall"]())==caller_output
            revision=sha256(ast.unparse(tree).encode()).hexdigest()
        return {"verified":True,"name":new_name,"revision":revision,"output":want}
    return views,verify,costs


def audit(folder,count):
    """Count individual fields on the actual message boundary, including failed attempts."""
    reports={}
    digests=set()
    for condition in ("model","menu-model","holdout/menu-model"):
        root=folder/condition
        config=json.loads((root/"config.json").read_bytes())
        summary=json.loads((root/"summary.json").read_bytes())
        jobs=list(map(json.loads,(root/"tasks.jsonl").read_bytes().splitlines()))
        assert len(jobs)==24 and {tuple(r["job"]) for r in jobs}==set(map(tuple,config["jobs"]))
        digests.add((config["runtime"],config["model"],config["digest"],wire(config["options"])))
        arms={}
        for mode in MODES:
            rows=[r for r in jobs if r["job"][1]==mode]
            verified=sum(r["success"] for r in rows)
            total=0
            stages={}; errors=Counter()
            for row in rows:
                fields={"initialView":[row["events"][0]["response"]],
                        "dispatch":[e["dispatch"] for e in row["events"][1:] if "dispatch" in e],
                        "receipt":[e["receipt"] for e in row["events"][1:]],
                        "wholeInteraction":[row["events"]]}
                for name,values in fields.items():
                    subtotal=stages.setdefault(name,Counter())
                    for v in values: subtotal.update(count(wire(v)))
                assert row["wire"]==count(wire(row["events"]))
                for attempt,event in zip(row["attempts"],row["events"][1:],strict=True):
                    m=attempt["model"]
                    total+=m["input"]+m["output"]
                    if not attempt["verified"]: errors[event["receipt"]["error"]]+=1
            recorded=summary[mode]
            assert (recorded["tasks"],recorded["success"],recorded["totalModelTokens"])==(len(rows),verified,total)
            assert sum(errors.values())==len(rows)+recorded["retries"]-verified
            assert recorded["wirePerSuccess"]=={k:(v/verified if verified else None)
                                                for k,v in stages["wholeInteraction"].items()}
            first_pass=sum(row["attempts"][0]["verified"] for row in rows)
            recovered=Counter(row["events"][1]["receipt"]["error"] for row in rows
                              if row["success"] and not row["attempts"][0]["verified"])
            assert first_pass+sum(recovered.values())==verified
            arms[mode]={"outcomes":recorded,"firstPassSuccess":first_pass,"recoveredAfter":recovered,
                        "fieldTokenTotals":stages,"rejectedAttempts":errors}
        reports[condition]=arms
    assert len(digests)==1
    seed,model,model_hash,options=digests.pop()
    payload={"jobs":72,"seedSha256":seed,"model":model,"modelDigest":model_hash,"options":json.loads(options),
             "linkerSha256":sha256(BIND_LINKER.read_bytes()).hexdigest(),
             "conditions":reports,"units":"Field totals cover all jobs including failures. Whole interaction counts the serialized event list once. Individual fields do not add to this total."}
    (folder/"audit.json").write_text(json.dumps(payload,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",payload["jobs"],"logged jobs")


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model",action="store_true")
    parser.add_argument("--replay",action="store_true")
    parser.add_argument("--menu",action="store_true",help="편집기가 새 이름을 보관하고 모델은 목록에서 연산을 선택")
    parser.add_argument("--holdout",action="store_true",help="같은 규칙으로 새 과제와 여러 단일 후보를 시험")
    parser.add_argument("--audit",action="store_true",help="세 실험의 저장된 왕복과 변경 요청을 세 규칙으로 검산")
    parser.add_argument("--out",type=Path,default=OUT)
    args=parser.parse_args()
    if args.audit:
        if args.model or args.replay or args.menu or args.holdout: parser.error("--audit는 단독 실행하세요.")
        audit(args.out,Counts())
        return
    if args.replay and not args.model: parser.error("--replay는 --model과 함께 사용하세요.")
    if args.holdout:
        args.out=args.out/"holdout"
    args.out.mkdir(parents=True,exist_ok=True)
    count=Counts()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        views,verify,costs=prepare_cases(Path(d),count,args.menu,args.holdout)
        if args.model:
            folder=args.out/("menu-model" if args.menu else "model")
            if not args.replay and (folder/"tasks.jsonl").exists(): parser.error("새 기록 폴더를 지정하세요.")
            trials(folder,args.replay,prepare=lambda:(views,verify,costs),tasks=HOLDOUT_TASKS if args.holdout else TASKS,modes=MODES,
                   rule=MENU_RULE if args.menu else RULE,schema=MENU_SCHEMA if args.menu else SCHEMA,
                   query_for=lambda mode:{"op":"open","view":mode.rsplit("-",1)[1]},per_task_view=True,model_name=MODEL,
                   python_source="Generated by make_source; Fraction(x,y) represents exact division.",
                   condition="No file, row, function name or declaration ID supplied. "+
                             ("The newName field is supplied by the user interface. Both views contain the same typed menu and use the same edit."
                              if args.menu else "Both views use the same unique signature search and edit."))
        else:
            results={}
            for mode in MODES:
                results[mode]={}
                for goal,(_, (op,a,b),name) in (HOLDOUT if args.holdout else PLANTED).items():
                    t=result_type(op,a,b)
                    answer={"op":op,"inputs":[a,b],"result":t,"name":name}
                    if args.menu:
                        answer={"entry":views[mode][goal]["menu"].index([op,[a,b],t,1])}
                    receipt,m=measure(lambda:verify(mode,answer,goal))
                    view=views[mode][goal]
                    events=[{"request":{"op":"open","case":goal,"view":mode.rsplit("-",1)[1]},"response":view},
                            {"dispatch":{"review":view["review"],"answer":answer},"receipt":receipt}]
                    results[mode][goal]={"wire":count(wire(events)),"editAndVerify":m,"receipt":receipt}
            (args.out/("menu-direct.json" if args.menu else "direct.json")).write_text(json.dumps({"cases":results,"inventory":costs,"modelCalls":0},
                                                           ensure_ascii=False,indent=2),encoding="utf8")
            print("PASS 12 direct edits")


if __name__=="__main__":
    main()
