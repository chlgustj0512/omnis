"""Bounded local inference. Only public repository fixtures are sent to the loopback service."""
import argparse
import json
from pathlib import Path
import random
import tempfile
import time
from urllib.request import ProxyHandler, build_opener, Request

from compare import ARMS, SELECTED_ARMS, Trial, messages, wire
from fixtures import fixtures, held_out, package
from omnis_view import LiteralMismatch, bind_command, bound_schema, literal_hint, parse_reply
from surfaces import DIFF_RULE, SIZES, SURFACES, apply_diff, make

SERVER = "http://127.0.0.1:11434"
CLIENT = build_opener(ProxyHandler({}))
MODEL = "qwen2.5-coder:7b"
OPTIONS = {"temperature":0.2,"num_ctx":8192,"num_predict":180}


def api(path, data=None):
    req = Request(SERVER + path, None if data is None else wire(data).encode(),
                  {"Content-Type":"application/json"})
    with CLIENT.open(req, timeout=240) as response:
        return json.load(response)


def perform(case, pkg, arm, seed, bound, control=None, row_hints=False, matched=None):
    start = time.perf_counter()
    selected = None
    locked = None
    if arm in SELECTED_ARMS:
        address = arm.removesuffix("-full-reply").removesuffix("-new-only")
        trial = Trial(case,pkg,address)
        selected = trial.correct["row"]
        if address == "omnis-uuid":
            selected = trial.view.select(selected,trial.view.revision)
        if arm.endswith("-new-only"):
            locked = selected
    else:
        trial = make(case,pkg,arm,control) if control or arm in ("python-ast","omnis-deps") else Trial(case, pkg, arm)
    if matched is not None:
        # Recreate the recorded, local benchmark window only. Editable rows
        # and validators still come from the newly checked fixture.
        trial.view.ticket = matched["expected"]["window"]
        trial.correct["window"] = trial.view.ticket
        if trial.correct != matched["expected"]:
            raise ValueError("the matched window now selects a different literal")
    feed = messages(trial,selected)
    shape = bound_schema(trial.view,locked) if bound else "json"
    if bound:
        feed[0]["content"] = ('Return an edit object. A line ending in #A7 is edited with row "A7". '
                              'Use integers for old and new. The tool binds your answer to this window.')
    if selected is not None:
        feed[0]["content"] = ("The editor already selected one literal. Follow the request for that row. "
                              + ("Return only the new integer in the new field." if locked is not None else
                                 "Return the selected row address in row, its current integer in old and the new integer in new."))
    if arm == "python-diff":
        shape = {"type":"object","properties":{"diff":{"type":"string"}},"required":["diff"],"additionalProperties":False}
        feed[0]["content"] = DIFF_RULE
    if matched is not None:
        first = matched["attempts"][0]
        if feed != first["messages"] or shape != first["format"]:
            raise ValueError("the first prompt or edit schema differs from the reference")
    history = []
    for index in range(2):
        output = api("/api/chat", {"model":MODEL, "messages":feed, "format":shape, "stream":False,
                                  "keep_alive":"15m","options":{**OPTIONS,"seed":seed}})
        raw = output["message"]["content"]
        valid = False
        command = None
        try:
            command = parse_reply(raw)
            if arm == "python-diff":
                apply_diff(trial,command)
                command = {"window":trial.view.ticket,**command}
            else:
                if bound:
                    command = bind_command(trial.view,command,locked)
                trial.verify(command)
            valid = True
            receipt = {"tool":"edit","result":"verified"}
        except (ValueError, TypeError) as exc:
            receipt = {"tool":"edit","result":"rejected","reason":str(exc)}
            if row_hints and index==0 and isinstance(exc,LiteralMismatch):
                receipt["hint"] = literal_hint(trial.view,command)
        history.append({"messages":list(feed), "reply":raw, "receipt":receipt,
                        "counts":{k:output.get(k) for k in ("prompt_eval_count","eval_count","total_duration",
                               "load_duration","prompt_eval_duration","eval_duration","done_reason")}})
        if bound:
            history[-1]["format"] = shape
            history[-1]["dispatch"] = command if isinstance(command,dict) else None
        if valid:
            break
        feed.extend([{"role":"assistant","content":raw},{"role":"user","content":wire(receipt)+" Retry once."}])
    return {"case":case.name,"arm":arm,"seed":seed,"success":valid,"attempts":history,
            "seconds":time.perf_counter()-start,"expected":trial.correct}


def main():
    arg = argparse.ArgumentParser()
    arg.add_argument("--out",type=Path,required=True)
    arg.add_argument("--bound", action="store_true")
    arg.add_argument("--holdout", action="store_true")
    arg.add_argument("--focused-holdout",action="store_true",help="two focused read views with duplicate old literals")
    arg.add_argument("--selected-literals", action="store_true",
                     help="compare full and value-only replies, with the very same editor selection")
    arg.add_argument("--surfaces",type=Path,help="verified comparison.json for matched full and focused read views")
    arg.add_argument("--row-hints",action="store_true",help="compare both focused read views with literal mismatch hints")
    arg.add_argument("--match-windows",type=Path,help="reuse the reference trial's first prompt and window in a paired experiment")
    args = arg.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    cases = {c.name:c for c in (held_out() if args.holdout or args.focused_holdout else fixtures())}
    arms = ARMS
    if args.selected_literals:
        if not args.bound or args.surfaces or args.holdout:
            arg.error("the selected-literal trial uses --bound and includes both duplicate-value cases")
        cases.update((c.name,c) for c in held_out())
        arms = SELECTED_ARMS
    if args.surfaces:
        if not args.bound or args.holdout:
            arg.error("surface controls use the bound protocol and the three standard cases")
        cases = {name:c for name,c in cases.items() if name in SIZES}
        arms = SURFACES
    if args.row_hints:
        if not (args.surfaces or args.focused_holdout):
            arg.error("--row-hints requires --bound with --surfaces or --focused-holdout")
        arms = ["python-ast","omnis-deps"]
    if args.focused_holdout:
        if not args.bound or args.surfaces or args.holdout or args.selected_literals:
            arg.error("--focused-holdout uses --bound and its own two read views")
        arms = ["python-ast","omnis-deps"]
    seeds = [17,29]
    metadata = {"model":next(m for m in api("/api/tags")["models"] if m["name"]==MODEL),
                "server":api("/api/version"),"options":OPTIONS,"seeds":seeds,
                "retry_limit":1, "warmup":"one unscored JSON response"}
    meta = args.out/"model-config.json"
    if args.bound:
        metadata["protocol"] = "bound-schema"
    if args.holdout:
        metadata["suite"] = "duplicate-literal-holdout"
    if args.selected_literals:
        import hashlib
        from omnis_view import EXE
        metadata.update(suite="preselected-literals", executable_sha256=hashlib.sha256(EXE.read_bytes()).hexdigest(),
                        runner_sha256={p:hashlib.sha256(Path(__file__).with_name(p).read_bytes()).hexdigest()
                                      for p in ("model_trials.py","compare.py","fixtures.py","omnis_view.py")})
    if args.surfaces:
        import hashlib
        metadata.update(suite="representation-controls",comparison_sha256=hashlib.sha256(args.surfaces.read_bytes()).hexdigest())
    if args.focused_holdout:
        metadata["suite"] = "focused-duplicate-literals"
    if args.row_hints:
        metadata["rowHints"] = True
    matches = {}
    if args.match_windows:
        import hashlib
        if not args.row_hints:
            arg.error("--match-windows is a comparison against a reference without hints")
        source_log = args.match_windows / "model-trials.jsonl"
        base = json.loads((args.match_windows / "model-config.json").read_bytes())
        for key in ("suite","options","model","seeds","retry_limit","comparison_sha256"):
            if metadata.get(key) != base.get(key):
                raise ValueError("different reference model, fixtures or settings")
        if base.get("rowHints"):
            raise ValueError("the reference already uses hints")
        rows = [json.loads(line) for line in source_log.read_bytes().splitlines()]
        matches = {(r["case"],r["arm"],r["seed"]):r for r in rows}
        if len(matches) != len(rows) or any((c,a,s) not in matches for c in cases for a in arms for s in seeds):
            raise ValueError("missing or duplicate reference trials")
        metadata["matchedWindowsSha256"] = hashlib.sha256(source_log.read_bytes()).hexdigest()
    if meta.exists() and json.loads(meta.read_bytes()) != metadata:
        raise ValueError("model configuration changed; choose a fresh output folder")
    meta.write_text(json.dumps(metadata,indent=2),encoding="utf8")
    log = args.out/"model-trials.jsonl"
    done = {(x["case"],x["arm"],x["seed"]) for x in map(json.loads,log.read_bytes().splitlines())} if log.exists() else set()
    if len(done)==len(cases)*len(arms)*len(seeds):
        return
    api("/api/chat",{"model":MODEL,"stream":False,"format":"json","messages":[{"role":"user","content":"Return an empty JSON object."}],"options":OPTIONS})
    with tempfile.TemporaryDirectory() as work:
        pkgs = {}
        for name,case in cases.items():
            folder = Path(work)/name
            folder.mkdir()
            pkgs[name] = package(case,folder)
        for seed in seeds:
            jobs = [(name,arm,seed) for name in cases for arm in arms]
            random.Random(seed).shuffle(jobs)
            for name,arm,s in jobs:
                if (name,arm,s) in done:
                    continue
                result = perform(cases[name],pkgs[name],arm,s,args.bound,args.surfaces,args.row_hints,
                                 matches.get((name,arm,s)))
                with log.open("a",encoding="utf8",newline="\n") as stream:
                    stream.write(wire(result)+"\n")
                print(name,arm,s,result["success"],round(result["seconds"],2),flush=True)
    (args.out/"model-residency.json").write_text(wire(api("/api/ps")),encoding="utf8")


if __name__ == "__main__":
    main()
