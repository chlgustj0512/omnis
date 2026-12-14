"""Measure the full direct edit on identical calls in 3-, 17- and 97-position returns."""
import ast
import json
from pathlib import Path
import sys
import tempfile

from benchmark import Counts, measure
from compare import wire
from omnis_view import EXE, ROOT
from review_member_edit import file_hash, overview, review, run

sys.path.insert(0,str(ROOT/"tests"))
from test_file_sites import forms
from test_files import fn


def python_edit(source,index):
    tree=ast.parse(source)
    statement=next(f for f in tree.body if f.name=="main").body[0]
    selected=statement.value.elts[index]
    assert ast.unparse(selected)=="score(n)"
    statement.value.elts[index]=ast.Call(func=ast.Name(id="correct",ctx=ast.Load()),args=[selected],keywords=[])
    code=ast.unparse(ast.fix_missing_locations(tree))
    env={}
    exec(compile(code,"<score-control>","exec"),env)
    return [list(env["main"](n)) for n in (5,6)]


def main():
    count=Counts()
    sizes={}
    helper=(ROOT/"examples/collections/첫경기정정.omni").read_text(encoding="utf8")
    for n in (3,17,97):
        ty=f"array<integer,{n}>"
        code=(helper+fn(2,"score",[("n","integer")],"integer",["const base value:5",
              "if value:n=5\n@-1 then\n@-1-1 return base\n@-2 else\n@-2-1 return n"])
              +fn(3,"main",[("n","integer")],ty,["return "+ty+".of("+",".join(["score(n)"]*n)+")"]))
        py=("def score(n: int) -> int:\n    base = 5\n    return base if n == 5 else n\n"
            "def correct(value: int) -> int:\n    return 9 if value == 5 else value\n"
            "def main(n: int):\n    return ("+",".join(["score(n)"]*n)+")\n")
        want=[[5]*(n-1)+[9],[6]*n]
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
            work=Path(temp)
            _,pkg,_=forms(EXE,work,"site-"+str(n),code)
            caps={}
            for version,flags in ((2,[]),(3,["--call-sites"])):
                cap=work/f"v{version}.jsonl"
                cap.write_bytes(run(EXE,"trace-operands",pkg,"--members",*flags,"--arg","5"))
                caps[version]=cap
            sheet=work/"cases.json"
            sheet.write_text(json.dumps({"format":"omnis-review-cases/1","cases":[
                {"name":"6점 보존","args":[{"value":"6"}],"expect":"unchanged"}]}),encoding="utf8")
            opts=dict(arguments=[("value","5")],cases=sheet)
            def inspect(version, **kw):
                return review(caps[version],pkg,[str(n-1)],9,**opts,**kw)
            old, old_cost=measure(lambda:inspect(2))
            assert not old["choices"]["single"]["available"] and old["choices"]["single"]["changedCount"]==n
            measurements=[]
            for trial in range(3):
                report, preview_cost=measure(lambda:inspect(3,call_adapter="첫경기정정"))
                assert report["choices"]["single"]["available"] and report["choices"]["single"]["changedCount"]==1
                path=work/f"first-{trial}.ons"
                saved, save_cost=measure(lambda:inspect(3,call_adapter="첫경기정정",publish="single",
                                                        ticket=report["review"],out=path))
                observed=[]
                for v in (5,6):
                    tree=json.loads(run(EXE,"result-tree",path,"--arg",str(v)))["root"]
                    assert tree["type"]==ty and all(item["type"]=="integer" for item in tree["array"])
                    observed.append([int(item["value"]) for item in tree["array"]])
                py_result, py_cost=measure(lambda:python_edit(py,n-1))
                assert observed==py_result==want
                measurements.append({"preview":preview_cost,"recheckAndSave":save_cost,"pythonAstApplyAndRun":py_cost})
            def reply(r): return count(wire(overview(r)))
            sizes[str(n)]={"source":code,"python":py,"sourceTokens":{"omnis":count(code),"python":count(py)},
                "baseline":{"available":False,"changed":n,"overviewTokens":reply(old),"preview":old_cost},
                "callEdit":{"available":True,"changed":1,"overviewTokens":reply(report),
                            "detailTokens":count(wire(report)),"receiptTokens":reply(saved)},
                "traceBytes":{v:p.stat().st_size for v,p in caps.items()},"measurements":measurements}
    out=ROOT/"output/call-sites-0.23/costs.json"
    out.write_text(json.dumps({"executable":file_hash(EXE),"sizes":sizes,"modelCalls":0},ensure_ascii=False,indent=2),
                   encoding="utf8")
    print("Verified 9 call-site publications and 9 Python AST controls at 3, 17 and 97 positions.")


if __name__=="__main__":
    main()
