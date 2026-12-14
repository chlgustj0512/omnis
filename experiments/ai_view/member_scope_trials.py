"""Measure completed scope-selection tasks with two Omnis views and a Python AST control."""
import argparse
import ast
import copy
import json
from pathlib import Path
import random
import sys
import tempfile
import time

from omnis_view import EXE, ROOT
sys.path.insert(0, str(ROOT/"tests"))
from benchmark import Counts, measure
from compare import wire
from model_trials import MODEL, OPTIONS, api
from review_member_edit import fingerprint, overview, review, seal
from edit_member_constant import edit as edit_shared_constant
from test_file_sites import call, forms
from test_files import fn

MODES = ("omnis-details", "omnis-overview", "python-overview")
RULE = ("Use the preview of an edit to one result position. Its two candidates were executed on the same input. "
        "Choose the candidate satisfying the user's goal. Report its scope and the total number of changed "
        "output positions, including the selected one. Some previews show only the first few changes. "
        "The tool binds your reply to the reviewed source and input and verifies the complete result.")
SCHEMA = {"type":"object", "properties":{"scope":{"enum":["single","shared"],"type":"string"},
          "changed":{"type":"integer"}}, "required":["scope","changed"],"additionalProperties":False}
BOUND_RULE = ("Use the preview of an edit to one result position. Its two candidates were executed on the same input. "
              "Choose the candidate satisfying the user's goal. Return its scope. The tool binds your reply to the "
              "reviewed input and source, verifies the complete result and reports the changed count itself.")
BOUND_SCHEMA = {"type":"object","properties":{"scope":SCHEMA["properties"]["scope"]},
                "required":["scope"],"additionalProperties":False}


def execute_python(tree):
    env = {}
    exec(compile(tree, "<scope-fixture>", "exec"), {}, env)
    return env["result"]


def python_view(source, offset, new, limit=8):
    """Independent control for typed constants, arithmetic and a fixed tuple of names."""
    root = ast.parse(source)
    base = fingerprint(source.encode())
    selected = root.body[-1].value.elts[offset].id
    definitions = {n.target.id:n for n in root.body if isinstance(n, ast.AnnAssign)}
    old = definitions[selected].value.value
    before = execute_python(root)
    uses = sum(any(isinstance(n, ast.Name) and isinstance(n.ctx, ast.Load) and n.id == selected for n in ast.walk(row))
               for row in root.body)
    choices, versions = {}, {}
    for scope in ("single","shared"):
        edit = copy.deepcopy(root)
        line = definitions[selected].lineno - 1
        if scope == "shared":
            edit.body[line].value = ast.copy_location(ast.Constant(new), edit.body[line].value)
        else:
            items = edit.body[-1].value.elts
            items[offset] = ast.copy_location(ast.Constant(new), items[offset])
        updated = ast.unparse(edit)
        after = execute_python(ast.parse(updated))
        delta = [[[str(i)], str(a), str(b)] for i, (a,b) in enumerate(zip(before, after, strict=True)) if a != b]
        choices[scope] = {"available":True,"changed":len(delta),"unverified":0,"preview":delta[:limit]}
        versions[scope] = (updated, fingerprint(updated.encode()), after)
    review_id = seal([base, offset, new, [versions[s][1] for s in ("single","shared")]])
    return {"review":review_id,"path":[str(offset)],"old":str(old),"new":str(new),"declaration":str(line+1),
            "staticUseStatements":uses,"choices":choices}, versions


def fixture(folder, size, count):
    folder.mkdir()
    typ = f"array<integer,{size}>"
    names = ["score" if j%3 == 0 else "bonus" if j%3 == 1 else "practice" for j in range(size)]
    names[-1] = "score"
    source = fn(1, "main", [], typ, ["const score value:5","const practice value:5","const bonus value:score+3",
                                       "return "+typ+".of("+",".join(names)+")"])
    raw, pkg, _ = forms(EXE,folder,"score-"+str(size),source)
    cap = folder/"members.jsonl"
    trace, recording = measure(lambda: call(EXE,"trace-operands",pkg,"--members"))
    cap.write_bytes(trace)
    def native_review(**options):
        return review(cap,pkg,[str(size-1)],9,**options)
    report, generation = measure(native_review)
    brief = overview(report)
    py = "score: int = 5\npractice: int = 5\nbonus: int = score+3\nresult = ("+",".join(names)+",)\n"
    (python, versions), py_cost = measure(lambda: python_view(py,size-1,9))
    assert python["choices"] == brief["choices"]
    expected = {s:tuple(9 if (s=="shared" and name=="score" or i==size-1) else
                        12 if s=="shared" and name=="bonus" else 8 if name=="bonus" else 5
                        for i,name in enumerate(names)) for s in ("single","shared")}
    views = {"omnis-details":report,"omnis-overview":brief,"python-overview":python}
    def apply(mode, reply, scope, bound):
        if not isinstance(reply,dict) or set(reply)!=({"scope"} if bound else {"scope","changed"}):
            raise ValueError("Invalid reply fields.")
        if not bound and type(reply["changed"]) is not int:
            raise ValueError("Reply requires scope and integer changed.")
        chosen = reply["scope"]
        if chosen not in ("single","shared"):
            raise ValueError("Unknown edit scope.")
        if mode.startswith("python"):
            regenerated, candidates = python_view(py,size-1,9)
            assert regenerated == python and versions == candidates
            candidate, rev, _ = candidates[chosen]
            reported = regenerated["choices"][chosen]["changed"]
            observed = execute_python(ast.parse(candidate))
            baseline = execute_python(ast.parse(py))
        else:
            with tempfile.TemporaryDirectory(dir=folder) as temp:
                dest = Path(temp)/"verified.ons"
                saved = native_review(publish=chosen,ticket=report["review"],out=dest)
                rev = saved["choices"][chosen]["revision"]
                reported = overview(saved)["changedCount"]
                def values(path):
                    return tuple(int(v["value"]) for v in json.loads(call(EXE,"result-tree",path))["root"]["array"])
                observed, baseline = values(dest), values(pkg)
        actual = sum(a!=b for a,b in zip(baseline,observed,strict=True))
        if observed != expected[scope] or chosen != scope or actual != (reported if bound else reply["changed"]):
            raise ValueError("The scope, complete output or count differs from the request.")
        return {"verified":True,"revision":rev,"changed":actual}
    metrics = {"source":{"omnis":count(source),"python":count(py)}, "capture":recording,
               "captureBytes":len(trace),"omnisPreviews":generation,"pythonPreviews":py_cost,
               "viewTokens":{m:count(wire(v)) for m,v in views.items()}}
    return views, apply, metrics


def trial(job, view, verify, count, bound, saved=None):
    size, scope, mode, seed = job
    goal = ("Preserve the original value at offset 0 and every other position except the selected one."
            if scope=="single" else "Offset 0 must receive the new value too. All uses of the shared score, including its bonus, must follow the change.")
    task = f"Change the final position of this {size}-position result from 5 to 9. {goal}"
    query = {"tool":"review","member":str(size-1),"new":9,"view":mode}
    transcript = [{"request":query,"response":view}]
    messages = [{"role":"system","content":BOUND_RULE if bound else RULE},{"role":"user","content":task+"\n"+wire(view)}]
    schema = BOUND_SCHEMA if bound else SCHEMA
    attempts = []
    for i in range(2):
        if saved:
            call_info = saved["attempts"][i]["model"]
        else:
            start = time.perf_counter()
            res = api("/api/chat",{"model":MODEL,"options":{**OPTIONS,"seed":seed},"messages":messages,
                      "format":schema,"stream":False,"keep_alive":"3m"})
            call_info = {"text":res["message"]["content"],"input":res["prompt_eval_count"],"output":res["eval_count"],
                         "ms":(time.perf_counter()-start)*1000}
        event = {"messages":messages.copy(),"schema":schema,"answer":call_info["text"]}
        try:
            answer = json.loads(call_info["text"])
            event["dispatch"] = {"review":view["review"],"answer":answer}
            result = verify(mode,answer,scope,bound)
            success = True
        except ValueError as err:
            result = {"error":str(err)}
            success = False
        event["result"] = result
        transcript.append(event)
        attempts.append({"model":call_info,"valid":success})
        if success: break
        messages += [{"role":"assistant","content":call_info["text"]},{"role":"user","content":wire(result)+" Try again."}]
    entry = {"job":job,"success":success,"attempts":attempts,"wireTokens":count(wire(transcript)),
             "transcript":transcript}
    if saved:
        assert entry == saved
    return entry


def main(out, replay, bound):
    out.mkdir(parents=True,exist_ok=True)
    log = out/"scope-model.jsonl"
    saved = {tuple(r["job"]):r for r in map(json.loads,log.read_bytes().splitlines())} if replay else {}
    count = Counts()
    jobs = [[n,s,m,k] for n in (3,17,97) for s in ("single","shared") for m in MODES for k in (17,29)]
    random.Random(910).shuffle(jobs)
    if not replay:
        config = next(m for m in api("/api/tags")["models"] if m["name"]==MODEL)
        config = {k:config[k] for k in ("name","digest")} | {"options":OPTIONS,"jobs":jobs,"runtime":fingerprint(EXE.read_bytes())}
        (out/"scope-model-config.json").write_text(json.dumps(config,indent=2),encoding="utf8")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        cases = {n:fixture(Path(temp)/str(n),n,count) for n in (3,17,97)}
        if not replay:
            (out/"scope-costs.json").write_text(json.dumps({n:c[2] for n,c in cases.items()},indent=2),encoding="utf8")
        rows = []
        from contextlib import nullcontext
        with (nullcontext() if replay else log.open("w",encoding="utf8")) as stream:
            for job in jobs:
                size, scope, mode, seed = job
                views, verify, _ = cases[size]
                row = trial(job,views[mode],verify,count,bound,saved[tuple(job)] if replay else None)
                rows.append(row)
                if stream:
                    stream.write(json.dumps(row,ensure_ascii=False)+"\n")
                    stream.flush()
    summary = {}
    for mode in MODES:
        subset = [r for r in rows if r["job"][2]==mode]
        ok = sum(r["success"] for r in subset)
        used = sum(a["model"]["input"]+a["model"]["output"] for r in subset for a in r["attempts"])
        summary[mode] = {"completed":ok,"tasks":len(subset),"retries":sum(len(r["attempts"])-1 for r in subset),
                         "modelTokensPerSuccess":used/ok if ok else None,"wirePerSuccess":{
                           name:sum(r["wireTokens"][name] for r in subset)/ok if ok else None
                           for name in subset[0]["wireTokens"]}}
    if replay:
        assert len(saved)==len(rows) and summary==json.loads((out/"scope-summary.json").read_bytes())
    else:
        (out/"scope-summary.json").write_text(json.dumps(summary,indent=2),encoding="utf8")
    print(json.dumps(summary))


def direct_controls(out):
    """Time verified non-model paths, starting with an already available capture."""
    out.mkdir(exist_ok=True, parents=True)
    measurements = {}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as temp:
        for size in (3,17,97):
            folder = Path(temp)/str(size)
            fixture(folder,size,Counts())
            cap, pkg = folder/"members.jsonl", folder/("score-"+str(size)+".ons")
            path = [str(size-1)]
            def answer(scope):
                values = [9 if i==size-1 or scope=="shared" and i%3==0 else
                          (12 if scope=="shared" else 8) if i%3==1 else 5 for i in range(size)]
                return "배열["+ ", ".join(map(str,values))+"]"
            def edit(mode, dest):
                scope = "single" if mode=="review-single" else "shared"
                expected = answer(scope)
                if mode=="previous-shared":
                    edit_shared_constant(cap,pkg,path,9,dest,expected=expected)
                else:
                    observed = review(cap,pkg,path,9)
                    saved = review(cap,pkg,path,9,publish=scope,ticket=observed["review"],out=dest)
                    assert overview(saved)["changedCount"] == saved["choices"][scope]["changedCount"]
                assert call(EXE,"run",dest).decode().strip() == expected
                return json.loads(dest.read_bytes())["revision"]
            rows = []
            for attempt in range(3):
                modes = ["previous-shared","review-shared","review-single"]
                random.Random(size+attempt).shuffle(modes)
                for mode in modes:
                    rev, cost = measure(lambda:edit(mode,folder/f"{mode}-{attempt}.ons"))
                    rows.append({"mode":mode,"revision":rev,**cost})
            assert len({r["revision"] for r in rows if r["mode"]!="review-single"}) == 1
            measurements[size] = rows
    (out/"direct.json").write_text(json.dumps({"modelCalls":0,"cases":measurements},indent=2),encoding="utf8")
    print("27 verified direct edits")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path)
    p.add_argument("--replay",action="store_true")
    p.add_argument("--bound",action="store_true",help="Return only scope; obtain the verified count from the tool.")
    p.add_argument("--direct",action="store_true",help="Time old and reviewed direct edits with explicit scope.")
    args = p.parse_args()
    if args.direct:
        direct_controls(args.out or ROOT/"output/member-scope-0.23")
    else:
        main(args.out or ROOT/"output/member-scope-0.23"/("bound" if args.bound else "ai"),args.replay,args.bound)
