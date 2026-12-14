"""Judge four edits with real file I/O using full events or the first verified difference."""
import argparse
import ast
import asyncio
from contextlib import contextmanager
import json
from itertools import zip_longest
from pathlib import Path
import tempfile

from benchmark import measure
from call_site_trials import main as run_trials
from file_effects import first_change, located
from omnis_view import ROOT, EXE
from review_member_edit import file_hash, file_verdict, review, run, seal

OUT=ROOT/"output/file-effects-0.23"
MODES=("omnis-log","omnis-witness","python-log","python-witness")
CASES={"A":("read","single"),"B":("read","shared"),
       "C":("close","single"),"D":("close","shared")}
RULE=("Decide whether to approve the proposed edit. The new points must be 9 and all other results must be unchanged. "
      "Every observed file operation must also match in order, input file, offset, and outcome. "
      "Ignore source line numbers and instruction addresses. For an unchanged sequence answer save, none and 0. "
      "Otherwise answer hold and identify the first mismatching file operation, counting from 1. "
      "file-read corresponds to read and file-close corresponds to close.")
SCHEMA={"type":"object","properties":{"decision":{"type":"string","enum":["save","hold"]},
        "event":{"type":"string","enum":["none","read","close","open"]},"index":{"type":"integer","minimum":0}},
        "required":["decision","event","index"],"additionalProperties":False}
PY_SCORE='''def score() -> int:
    base = 5
    return base

def correct(n: int) -> int:
    return n + 4
'''
PY_READ=PY_SCORE+'''
def main():
    with granted(1) as stream:
        for offset in ((0, 1) if score() == 5 else (1, 0)):
            stream.seek(offset)
            before = stream.tell()
            data = stream.read(1)
            events.append({"event":"file-read","grant":1,"offset":before,"bytes":len(data)})
    return [score(), 8]
'''
PY_CLOSE=PY_SCORE+'''
async def worker(grant: int, delay: int):
    with granted(grant):
        await asyncio.sleep(0)
        for _ in range(delay):
            await asyncio.sleep(0)
    return 5

async def main():
    left, right = await asyncio.gather(worker(1, (score()-5)*20), worker(2, 8))
    return [left, right, score()]
'''


def python_version(kind,scope,source=None):
    tree=ast.parse(source if source is not None else PY_READ if kind=="read" else PY_CLOSE)
    functions={f.name:f for f in tree.body}
    if scope=="shared":
        expr=functions["score"].body[0]
        assert expr.targets[0].id=="base" and expr.value.value==5
        expr.value=ast.Constant(9)
    elif scope=="single":
        fields=functions["main"].body[-1].value.elts
        idx=0 if kind=="read" else 2
        old=fields[idx]
        assert ast.unparse(old)=="score()"
        fields[idx]=ast.Call(func=ast.Name(id="correct",ctx=ast.Load()),args=[old],keywords=[])
    return ast.unparse(ast.fix_missing_locations(tree))


def python_run(source,kind,data_path=OUT/"record.bin"):
    events=[]
    @contextmanager
    def granted(grant):
        fh=data_path.open("rb")
        events.append({"event":"file-open","grant":grant})
        try:
            yield fh
        finally:
            fh.close()
            events.append({"event":"file-close","grant":grant})
    ns={"granted":granted,"events":events,"asyncio":asyncio}
    exec(compile(source,"<file-effect-control>","exec"),ns)
    result=ns["main"]()
    return (asyncio.run(result) if kind=="close" else result),events


def scoreboard(root):
    while "payload" in root:
        root=root["payload"]
    if "array" in root:
        return [int(x["value"]) for x in root["array"]]
    f=root["fields"]
    return [int(f[k]["payload"]["value"]) for k in ("left","right")]+[int(f["points"]["value"])]


def common_ops(rows):
    return [{k:r[k] for k in ("event","grant","offset","bytes") if k in r} for r in rows]


def start(work,modes):
    views={mode:{} for mode in modes}
    details={}
    verdicts={}
    for key,(kind,scope) in CASES.items():
        path=OUT/("score.ons" if kind=="read" else "scoped-edit.ons")
        cap=OUT/("true.jsonl" if kind=="read" else "scoped-edit.jsonl")
        inputs=[("file",OUT/"record.bin")]
        if kind=="close":
            inputs.append(inputs[0])
        inputs.append(("value","true" if kind=="read" else "20"))
        native_args=[part for tag,v in inputs for part in ("--arg" if tag=="value" else "--read-file",v)]
        opts=dict(arguments=inputs,call_adapter="점수정정" if kind=="read" else "apply")
        member=["0" if kind=="read" else "points"]
        report=review(cap,path,member,9,**opts)
        old=review(cap,path,member,9,**opts,file_effects="returns-only")
        candidate=work/(key+".ons")
        review(cap,path,member,9,**opts,file_effects="returns-only",publish=scope,ticket=old["review"],out=candidate)
        evidence=report["choices"][scope]["fileEffects"]
        verdicts[key]=file_verdict(report,scope)
        records,values=[],[]
        for art in (path,candidate):
            raw=run(EXE,"trace-files",art,"--effects",*native_args).splitlines()
            values.append(scoreboard(json.loads(raw[-1])["root"]))
            records.append(list(located(raw)))
        change=evidence.get("firstDifference")
        decision={"decision":"hold","event":change["after"]["operation"]["event"].removeprefix("file-"),
                  "index":change["index"]} if change else {"decision":"save","event":"none","index":0}
        py_source=python_version(kind,scope)
        py_outputs=[python_run(source,kind) for source in (python_version(kind,None),py_source)]
        assert values==[item[0] for item in py_outputs]
        py_ops=[item[1] for item in py_outputs]
        assert py_ops==[common_ops([event["operation"] for event in group]) for group in records]
        before,after=py_ops
        found=next(((i,a,b) for i,(a,b) in enumerate(zip_longest(before,after),1) if a!=b),None)
        assert (found[0] if found else 0)==decision["index"]
        py_evidence={"state":"changed" if found else "preserved","beforeCount":len(before),"afterCount":len(after)}
        if found:
            i,a,b=found
            py_evidence["firstDifference"]={"index":i,"before":{"operation":a},"after":{"operation":b}}
        for mode in modes:
            python=mode.startswith("python")
            v={"review":seal([py_source,py_outputs]) if python else report["review"],
               "beforeResult":values[0],"afterResult":values[1]}
            if mode.endswith("log"):
                v.update(beforeEvents=py_ops[0] if python else records[0],afterEvents=py_ops[1] if python else records[1])
            elif mode.endswith("action"):
                v["fileEffects"]=first_change(py_evidence if python else evidence)
            else:
                v["fileEffects"]=py_evidence if python else {k:x for k,x in evidence.items() if not k.endswith("Sha256")}
            views[mode][key]=v
        details[key]=(cap,path,member,opts,report,decision,py_source,py_ops,values)
    def verify(mode,answer,key):
        cap,path,member,opts,report,decision,py_source,py_ops,values=details[key]
        kind,scope=CASES[key]
        if type(answer) is not dict or type(answer.get("index")) is not int or answer!=decision:
            raise ValueError("Check both results and the earliest difference in file order or position.")
        with tempfile.TemporaryDirectory(dir=work) as folder:
            if mode.startswith("python"):
                dest=Path(folder)/"candidate.py"
                actual=python_run(py_source,kind)
                unchanged=actual[1]==py_ops[0]
                if unchanged:
                    dest.write_text(py_source,encoding="utf8")
                    assert python_run(dest.read_text(encoding="utf8"),kind)==actual
                assert actual[0]==values[1] and unchanged==dest.exists()
            else:
                dest=Path(folder)/"candidate.ons"
                try:
                    review(cap,path,member,9,**opts,publish=scope,ticket=report["review"],out=dest)
                except ValueError as e:
                    if decision["decision"]!="hold" or "후보를 저장할 수 없습니다" not in str(e):
                        raise
                assert dest.exists()==(decision["decision"]=="save")
        return {"verified":True,"published":decision["decision"]=="save"}
    return views,verify,verdicts


def main(replay,action_view,direct):
    modes=("omnis-action","python-action") if action_view else MODES
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        if direct:
            (_,verify,verdicts),setup=measure(lambda:start(Path(folder),()))
            expected={"A":("save","none",0),"B":("hold","read",2),"C":("save","none",0),"D":("hold","close",3)}
            results={}
            for key,v in verdicts.items():
                e=v["fileEffects"]
                answer={"decision":"save" if v["available"] else "hold","event":e.get("afterAction","none"),
                        "index":e.get("firstIndex",0)}
                assert tuple(answer[k] for k in ("decision","event","index"))==expected[key]
                receipt,cost=measure(lambda:verify("omnis-direct",answer,key))
                results[key]={"verdict":v,"answer":answer,"receipt":receipt,"recheck":cost}
            (OUT/"direct.json").write_text(json.dumps({"runtime":file_hash(EXE),"modelCalls":0,"cases":results,
                                               "setupIncludingPythonControl":setup},ensure_ascii=False,indent=2),encoding="utf8")
            print("PASS 4 explicit contracts: 2 saved, 2 withheld, zero model calls")
            return
        def prepare():
            (views,verify,_),cost=measure(lambda:start(Path(folder),modes))
            return views,verify,cost
        run_trials(OUT/("model-action" if action_view else "model"),replay,prepare=prepare,
                   tasks={k:("Review candidate "+k+".",k) for k in CASES},
                   modes=modes,rule=RULE,schema=SCHEMA,query_for=lambda m:{"tool":"inspectFileEffects","view":m},
                   python_source={"read":PY_READ,"close":PY_CLOSE},per_task_view=True,
                   condition="Preselected edit, four held/accepted cases, single retry, matched observed I/O.")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    run_mode=p.add_mutually_exclusive_group()
    run_mode.add_argument("--replay",action="store_true")
    run_mode.add_argument("--direct",action="store_true",help="Verify the four specified contracts without model inference.")
    p.add_argument("--action-view",action="store_true")
    args=p.parse_args()
    main(args.replay,args.action_view,args.direct)
