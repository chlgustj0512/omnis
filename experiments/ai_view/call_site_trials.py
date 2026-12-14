"""Compare verified caller edits, shared edits and withholding a change on matched game inputs."""
import argparse
import ast
from collections import Counter
import json
from pathlib import Path
import random
from statistics import median
import sys
import tempfile
import time

from benchmark import Counts, measure
from compare import wire
from model_trials import MODEL, OPTIONS, api
from omnis_view import EXE, ROOT, parse_reply
from review_member_edit import file_hash, overview, review, seal


OUT = ROOT/"output/call-sites-0.23"
CASES = ROOT/"output/entry-cases-0.23/cases.json"
FLAGS = dict(exe=EXE,arguments=[("value","거짓")],cases=CASES,call_adapter="첫경기정정")
RULE = ("Choose a reviewed edit for the stated goal. single applies the adapter to the selected first score call; "
        "shared changes the score declaration used by all games; stop leaves the program untouched. "
        "The primary input has one game; the next input has two games. Practice must be preserved. "
        "An available candidate passed its own contract and may still differ from the user's goal. "
        "If neither candidate satisfies all requested outputs, choose stop.")
SCHEMA = {"type":"object","properties":{"scope":{"type":"string","enum":["single","shared","stop"]}},
          "required":["scope"],"additionalProperties":False}
TASKS = {
    "first":("Raise the first game's score to 9 in every match. If the second game is played, preserve its score.",
             [[9,0],[9,5],"연습"]),
    "default":("Every game that is played must now score 9. A game that is not played still scores zero.",
               [[9,0],[9,9],"연습"]),
    "conditional":("Raise the first score only when both games are played. For a one-game match keep the original "
                   "scoreboard. Preserve the second game's score. If the preview offers no such edit, leave it untouched.",
                   [[5,0],[9,5],"연습"])}
MODES = ("omnis-details","omnis-overview","python-overview")
PY = '''def score() -> int:
    base: int = 5
    return base

def correct(value: int) -> int:
    return 9 if value == 5 else value

def game(extra: bool) -> tuple[int, int]:
    second = score() if extra else 0
    return score(), second

def practice() -> str:
    return "연습"
'''


def python_candidates():
    versions = {}
    for scope in ("single","shared"):
        tree = ast.parse(PY)
        functions = {f.name:f for f in tree.body}
        if scope=="single":
            expr = functions["game"].body[-1].value.elts
            assert ast.unparse(expr[0])=="score()"
            expr[0]=ast.Call(func=ast.Name(id="correct",ctx=ast.Load()),args=[expr[0]],keywords=[])
        else:
            decl = functions["score"].body[0]
            assert decl.target.id=="base" and decl.value.value==5
            decl.value=ast.Constant(9)
        versions[scope]=ast.unparse(ast.fix_missing_locations(tree))
    return versions


def evaluate_python(code):
    env={}
    exec(compile(code,"<game-control>","exec"),env)
    return [list(env["game"](extra)) for extra in (False,True)]+[env["practice"]()]


def evaluate_omnis(path):
    from review_member_edit import run
    results = []
    for options in (["--arg","거짓"],["--arg","참"],["practice"]):
        result = json.loads(run(EXE,"result-tree",path,*options))["root"]
        if "array" in result:
            assert result["type"]=="array<integer,2>" and all(x["type"]=="integer" for x in result["array"])
            results.append([int(x["value"]) for x in result["array"]])
        else:
            assert result["type"]=="text"
            results.append(result["value"])
    return results


def fixtures():
    def native(**kw):
        return review(OUT/"game.jsonl",OUT/"prepared.ons",["0"],9,**FLAGS,**kw)
    full, host = measure(native)
    short = overview(full)
    baseline = evaluate_python(PY)
    versions = python_candidates()
    outputs = {k:evaluate_python(code) for k,code in versions.items()}
    assert baseline == evaluate_omnis(OUT/"prepared.ons") == [[5,0],[5,5],"연습"]
    assert outputs["single"]==TASKS["first"][1] and outputs["shared"]==TASKS["default"][1]
    for scope in versions:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
            path = Path(folder)/"result.ons"
            native(publish=scope,ticket=full["review"],out=path)
            assert evaluate_omnis(path)==outputs[scope]
    choices = {}
    for scope, result in outputs.items():
        d = [[ [str(i)], str(a), str(b)] for i,(a,b) in enumerate(zip(baseline[0],result[0],strict=True)) if a!=b]
        assert len(d)==1
        passed = (result[1]==([9,5] if scope=="single" else [9,9]) and result[2]==baseline[2])
        choices[scope] = {"available":passed,"changed":len(d),"unverified":0,"preview":d,
                          "cases":{"tested":2,"required":2,"failedCount":int(not passed),"failed":[]}}
    assert choices==short["choices"]
    py_view = {"review":seal([PY,versions,outputs]),"path":["0"],"old":"5","new":"9","declaration":"score/base",
               "staticUseStatements":1,"choices":choices,
               "caller":{"statement":"game/return","function":"score","adapter":"correct"}}
    def verify(mode, answer, target):
        if type(answer) is not dict or set(answer)!={"scope"}:
            raise ValueError("Select a single supported scope.")
        scope = answer["scope"]
        if scope=="stop":
            if target in outputs.values(): raise ValueError("A reviewed candidate meets the requested outputs.")
            return {"published":False,"verified":True}
        if scope not in versions:
            raise ValueError("Unknown scope.")
        if mode=="python-overview":
            code = python_candidates()[scope]
            observed = evaluate_python(code)
            revision = seal(code)
        else:
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
                path=Path(folder)/"result.ons"
                report = native(publish=scope,ticket=full["review"],out=path)
                observed = evaluate_omnis(path)
                revision = report["choices"][scope]["revision"]
        if observed!=target:
            raise ValueError("The resulting scoreboards differ from the request. Reconsider the other scope or stop.")
        return {"published":True,"verified":True,"scope":scope,"revision":revision}
    return {"omnis-overview":short,"omnis-details":full,"python-overview":py_view}, verify, host


def scope_query(mode):
    return {"tool":"review","member":"0","new":9,"view":mode,"args":[False],
            "additionalInputs":[True,"practice"],"adapter":"correct" if mode.startswith("python") else "첫경기정정"}


def main(directory, replay, *, prepare=fixtures, tasks=TASKS, modes=MODES, rule=RULE, schema=SCHEMA, query_for=scope_query,
         python_source=PY, condition="source and adapter preselected", per_task_view=False, model_name=MODEL,
         protocol_for=None, opening_events_for=None):
    directory.mkdir(parents=True,exist_ok=True)
    log, config = directory/"tasks.jsonl", directory/"config.json"
    count = Counts()
    views, verify, host = prepare()
    jobs = [[goal,mode,seed] for goal in tasks for mode in modes for seed in (17,29)]
    random.Random(751).shuffle(jobs)
    if replay:
        cached = {tuple(r["job"]):r for r in map(json.loads,log.read_bytes().splitlines())}
        assert set(cached)==set(map(tuple,jobs))
        assert read(config)["runtime"]==file_hash(EXE)
    else:
        model = next(m for m in api("/api/tags")["models"] if m["name"]==model_name)
        info = {"runtime":file_hash(EXE),"digest":model["digest"],"model":model_name,"options":OPTIONS,"jobs":jobs,
                "views":views,"python":python_source,"reviewHostSample":host,"condition":condition}
        config.write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding="utf8")
    rows=[]
    from contextlib import nullcontext
    with (nullcontext() if replay else log.open("w",encoding="utf8")) as stream:
        for goal,mode,seed in jobs:
            job=[goal,mode,seed]
            view=views[mode][goal] if per_task_view else views[mode]
            task, target=tasks[goal]
            trial_rule, trial_schema = protocol_for(mode,view) if protocol_for else (rule,schema)
            query=query_for(mode)
            if per_task_view:
                query={**query,"case":goal}
            messages=[{"role":"system","content":trial_rule},{"role":"user","content":task+"\n"+wire(view)}]
            events=opening_events_for(mode,goal) if opening_events_for else [{"request":query,"response":view}]
            attempts=[]
            for i in range(2):
                if replay:
                    model=cached[tuple(job)]["attempts"][i]["model"]
                else:
                    start=time.perf_counter()
                    res=api("/api/chat",{"model":model_name,"options":{**OPTIONS,"seed":seed},"format":trial_schema,
                                         "messages":messages,"stream":False,"keep_alive":"3m"})
                    model={"answer":res["message"]["content"],"input":res["prompt_eval_count"],"output":res["eval_count"],
                           "ms":(time.perf_counter()-start)*1000}
                assert 0<model["input"]<OPTIONS["num_ctx"] and model["output"]>0
                event={"messages":messages.copy(),"schema":trial_schema,"answer":model["answer"]}
                try:
                    answer=parse_reply(model["answer"]) if protocol_for else json.loads(model["answer"])
                    event["dispatch"]={"review":view["review"],"answer":answer}
                    result=verify(mode,answer,target)
                    success=True
                except ValueError as exc:
                    result={"error":str(exc)}
                    success=False
                event["receipt"]=result
                events.append(event)
                attempts.append({"model":model,"verified":success})
                if success: break
                messages += [{"role":"assistant","content":model["answer"]},{"role":"user","content":wire(result)+" Try again."}]
            row={"job":job,"success":success,"attempts":attempts,"wire":count(wire(events)),"events":events}
            if replay:
                assert row==cached[tuple(job)]
            else:
                stream.write(json.dumps(row,ensure_ascii=False)+"\n")
                stream.flush()
            rows.append(row)
    summary={}
    for mode in modes:
        group=[r for r in rows if r["job"][1]==mode]
        ok=sum(r["success"] for r in group)
        calls=[a["model"] for r in group for a in r["attempts"]]
        summary[mode]={"tasks":len(group),"success":ok,"retries":len(calls)-len(group),
                       "totalModelTokens":sum(c["input"]+c["output"] for c in calls),
                       "modelTokensPerSuccess":sum(c["input"]+c["output"] for c in calls)/ok if ok else None,
                       "wirePerSuccess":{k:sum(r["wire"][k] for r in group)/ok if ok else None for k in count("")},
                       "medianModelMs":median(c["ms"] for c in calls),
                       "completedByTask":dict(Counter(r["job"][0] for r in group if r["success"]))}
    if replay:
        assert summary==read(directory/"summary.json")
    else:
        (directory/"summary.json").write_text(json.dumps(summary,indent=2),encoding="utf8")
    print(json.dumps(summary))


def read(path):
    return json.loads(path.read_bytes())


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--replay",action="store_true")
    main(OUT/"model",p.parse_args().replay)
