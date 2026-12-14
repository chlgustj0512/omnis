"""Time the same inactive-to-active edit at three sizes and compare every result with Python."""
import ast
import json
from pathlib import Path
import tempfile

from benchmark import Counts, measure
from call_site_costs import EXE, ROOT, forms, fn
from compare import wire
from review_member_edit import file_hash, overview, review, run


def python_control(text,index):
    tree=ast.parse(text)
    values=next(f for f in tree.body if f.name=="main").body[-1].value.elts
    original=values[index]
    assert ast.unparse(original)=="score()"
    values[index]=ast.Call(func=ast.Name(id="guard",ctx=ast.Load()),
                           args=[original,ast.Name(id="enabled",ctx=ast.Load())],keywords=[])
    source=ast.unparse(ast.fix_missing_locations(tree))
    ns={}
    exec(compile(source,"<conditional-control>","exec"),ns)
    return [list(ns["main"](v)) for v in (False,True)]


def main():
    counts=Counts()
    data={}
    correct=(ROOT/"examples/collections/첫경기정정.omni").read_text(encoding="utf8")
    for n in (3,17,97):
        ty=f"array<integer,{n}>"
        exprs=",".join(["score()"]*n)
        source=(correct+fn(2,"score",[],"integer",["const base value:5","return base"])
                +fn(3,"main",[("enabled","boolean")],ty,[f"return {ty}.of({exprs})"]))
        py=("def score() -> int:\n    return 5\n"
            "def correct(n: int) -> int:\n    return 9 if n == 5 else n\n"
            "def guard(n: int, enabled: bool) -> int:\n    return correct(n) if enabled else n\n"
            f"def main(enabled: bool):\n    return ({exprs})\n")
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
            work=Path(folder)
            _,base,_=forms(EXE,work,"guard-scale-"+str(n),source)
            original=json.loads(base.read_bytes())
            adapter=next(d for d in original["nodes"] if d["attributes"].get("name")=="첫경기정정")
            pkg=work/"prepared.ons"
            _,setup=measure(lambda:run(EXE,"guard-function",base,original["revision"],pkg,adapter["id"],"guard"))
            visible=run(EXE,"show",pkg,"--lang","en","--compact").decode()
            cap=work/"capture.jsonl"
            cap.write_bytes(run(EXE,"trace-operands",pkg,"--members","--call-sites","--arg","false"))
            sheet=work/"sheet.json"
            sheet.write_text(json.dumps({"format":"omnis-review-cases/1","cases":[
                {"name":"enabled","args":[{"value":"true"}],"expect":"selected"}]}),encoding="utf8")
            def check(guarded,**kw):
                return review(cap,pkg,[str(n-1)],9,primary_expect="unchanged",arguments=[("value","false")],
                              call_adapter="guard" if guarded else "첫경기정정",
                              call_args=[("적용여부","enabled")] if guarded else [],cases=sheet,**kw)
            baseline,old_cost=measure(lambda:check(False))
            assert not any(c["available"] for c in baseline["choices"].values())
            samples=[]
            query={"tool":"review","member":str(n-1),"old":5,"new":9,"adapter":"guard","bindings":{"적용여부":"enabled"},
                   "primary":"unchanged","record":file_hash(cap),"base":original["packageId"],
                   "revision":json.loads(pkg.read_bytes())["revision"],"tests":json.loads(sheet.read_bytes())}
            for i in range(3):
                r,preview_cost=measure(lambda:check(True))
                assert r["choices"]["single"]["appliedIn"]=="enabled" and r["choices"]["single"]["available"]
                path=work/f"new-{i}.ons"
                receipt,save_cost=measure(lambda:check(True,publish="single",ticket=r["review"],out=path))
                actual=[]
                for value in ("false","true"):
                    root=json.loads(run(EXE,"result-tree",path,"--arg",value))["root"]
                    assert root["type"]==ty
                    actual.append([int(v["value"]) for v in root["array"] if v["type"]=="integer"])
                control,py_cost=measure(lambda:python_control(py,n-1))
                assert actual==control==[[5]*n,[5]*(n-1)+[9]]
                samples.append({"preview":preview_cost,"recheckAndSave":save_cost,"pythonEditAndRun":py_cost})
            publish={"tool":"publish","scope":"single","ticket":r["review"]}
            def exchange(view):
                return counts(wire([query,view,publish,overview(receipt)]))
            data[str(n)]={"sourceTokens":{"omnisCompact":counts(visible),"pythonTyped":counts(py)},
                          "samples":samples,"prepare":setup,"baseline":{"available":False,"cost":old_cost,
                          "replyTokens":counts(wire(overview(baseline)))},"candidate":{"available":True,
                          "exchangeTokens":{"full":exchange(r),"overview":exchange(overview(r))},
                          "query":query,"publish":publish,"overview":overview(r),"receipt":overview(receipt)},
                          "traceBytes":cap.stat().st_size,"packageBytes":pkg.stat().st_size}
    out=ROOT/"output/guarded-calls-0.23/costs.json"
    out.write_text(json.dumps({"executable":file_hash(EXE),"modelCalls":0,"sizes":data},ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS 9 checked publications and 9 independent Python edits at 3, 17 and 97 calls")


if __name__=="__main__":
    main()
