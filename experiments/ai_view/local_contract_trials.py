"""Compare verified renames from full and selected compiler views on fixed local fixtures."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import re
import sys
import tempfile
import time

from benchmark import Counts, measure
from compare import wire
from model_trials import MODEL, OPTIONS, api
from omnis_view import ROOT, native
from source_fixture import fixed_id, pin
import python_local_control

sys.path.insert(0, str(ROOT / "src/bootstrap/lower"))
from build_expr import BIND_SOURCE, checked_locals

OUT = ROOT / "output/bootstrap-bind-0.23"
GAME = ROOT / "examples/values/두갈래보상.omni"
SIZES = (2, 24, 97)
SEEDS = (17, 29)
NEW_NAME = "참가점수"
SCHEMA = {"type": "object", "properties": {"id": {"type": "string"}},
          "additionalProperties": False, "required": ["id"]}


def fixture(folder, size, binder, count):
    key = f"local-contracts-{size}"
    offset = (size - 2) // 2
    body = re.sub(r"^(\d+)", lambda m: str(offset + int(m[1])),
                  GAME.read_text(encoding="utf8"), flags=re.MULTILINE)
    for n in range(1, size + 1):
        if n in (offset + 1, offset + 2):
            continue
        if n % 3 == 0:
            body += f"{n} 함수 연습{n}\n{n}-1 입력 점수 종류:정수\n{n}-2 출력 정수\n{n}-3 반환 점수\n"
        else:
            body += f"{n} 함수 연습{n}\n{n}-1 출력 정수\n{n}-2 반환 {n}\n"
    source = folder / "source.omni"
    package = folder / "base.ons"
    source.write_text(pin(body, key, 1, True), encoding="utf8")
    native("pack", package, source)
    statement = fixed_id(f"{key}/1/{offset+1}-3-2-2")
    target = fixed_id(f"{key}/1/{offset+1}-3-2-1")
    views, metrics = {}, {}
    for arm, selection in (("full", None), ("selected", statement)):
        views[arm], metrics[arm] = measure(lambda: checked_locals(package, binder, statement=selection))
    assert views["selected"] == {**views["full"], "uses": [
        u for u in views["full"]["uses"] if u["statementId"] == statement]}
    resolved_ids = [u["id"] for u in views["selected"]["uses"]]
    assert resolved_ids == [target]
    oracle = folder / "reference.ons"
    # Exercise the direct, zero-inference path as an independent control.
    revision = views["full"]["revision"]
    native("patch", package, revision, oracle, resolved_ids[0], "name", NEW_NAME)
    before, after = [json.loads(p.read_bytes()) for p in (package, oracle)]
    old, new = [{n["id"]: n for n in doc["nodes"]} for doc in (before, after)]
    assert old.keys() == new.keys() and [k for k in old if old[k] != new[k]] == [target]
    for arg, value in (("있음(0)", "0"), ("있음(7)", "7"), ("없음", "1/2")):
        assert native("run", oracle, "보상", "--arg", arg).strip() == value
    control = {"functions": size, "uses": len(views["full"]["uses"]), "ids": len(old),
               "sourceTokens": count(body), "viewTokens": {a: count(wire(v)) for a, v in views.items()},
               "lookupCosts": metrics, "oracleSha256": hashlib.sha256(oracle.read_bytes()).hexdigest(),
               "directModelCalls": 0}
    return package, oracle, views, statement, control


def trial(folder, data, size, arm, seed, count):
    package, oracle, views, statement, _ = data
    python = package.suffix == ".py"
    query = {"tool": "python-ast" if python else "show-bindings", "scope": "all" if arm == "full" else statement}
    task = f"Rename the local read in statement {statement} to {NEW_NAME}. Return its declaration id."
    messages = [{"role": "system", "content": "Read the checked bindings. Return the requested declaration's id in a JSON object. The edit tool supplies the base revision and new name."},
                {"role": "user", "content": wire({"task": task, "bindings": views[arm]})}]
    attempts, events = [], [{"query": query, "response": views[arm]}]
    begin = time.perf_counter()
    for index in range(2):
        request = {"model": MODEL, "messages": list(messages), "format": SCHEMA, "stream": False,
                   "keep_alive": "15m", "options": {**OPTIONS, "seed": seed}}
        response = api("/api/chat", request)
        if response["done_reason"] != "stop" or response["prompt_eval_count"] >= OPTIONS["num_ctx"]:
            raise ValueError("model context or completion limit reached")
        raw = response["message"]["content"]
        receipt = {"verified": False}
        patch = None
        try:
            reply = json.loads(raw)
            if not isinstance(reply, dict) or set(reply) != {"id"} or not isinstance(reply["id"], str):
                raise ValueError("expected an id string")
            allowed = {u["id"] for u in views[arm]["uses"]}
            if reply["id"] not in allowed:
                raise ValueError("id outside the supplied declaration set")
            patch = {"base": views[arm]["revision"], "id": reply["id"], "attribute": "name", "value": NEW_NAME}
            output = folder / f"{arm}-{seed}-{index}{package.suffix}"
            if python:
                python_local_control.apply(package, patch, output)
            else:
                native("patch", package, patch["base"], output, patch["id"], "name", NEW_NAME)
            if output.read_bytes() != oracle.read_bytes():
                raise ValueError("candidate changed a different declaration")
            receipt = {"verified": True}
        except (ValueError, TypeError) as exc:
            receipt["reason"] = str(exc).replace(str(folder), "<fixture>")
        events.append({"modelRequest": request, "modelReply": raw, "edit": patch, "receipt": receipt})
        attempts.append({"request": request, "reply": raw, "receipt": receipt, "edit": patch,
                         "input": response["prompt_eval_count"], "output": response["eval_count"]})
        if receipt["verified"]:
            break
        messages.extend([{"role": "assistant", "content": raw}, {"role": "user", "content": wire(receipt) + " Retry once."}])
    seconds = time.perf_counter() - begin
    return {"size": size, "arm": arm, "seed": seed, "verified": receipt["verified"],
            "modelTokens": sum(a["input"] + a["output"] for a in attempts),
            "wireTokens": count(wire(events)), "attempts": attempts, "secondsAfterLookup": seconds}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--model", action="store_true", help="run the installed model on loopback")
    parser.add_argument("--python-control", action="store_true", help="use the typed Python AST and checked rename")
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    count = Counts()
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as tmp:
        work = Path(tmp)
        binder = work / "binder.obc"
        if not args.python_control:
            native("build", BIND_SOURCE, binder)
        fixtures = {}
        for size in SIZES:
            folder = work / str(size)
            if args.python_control:
                fixtures[size] = python_local_control.fixture(folder, size, NEW_NAME, count)
            else:
                folder.mkdir()
                fixtures[size] = fixture(folder, size, binder, count)
        controls = {size: data[-1] for size, data in fixtures.items()}
        prefix = "python" if args.python_control else "local"
        (args.out / f"{prefix}-views.json").write_text(json.dumps(controls, indent=2), encoding="utf8")
        if not args.model:
            return
        model = next(m for m in api("/api/tags")["models"] if m["name"] == MODEL)
        runs = []
        api("/api/chat", {"model": MODEL, "messages": [{"role": "user", "content": "Return an empty JSON object."}],
                          "format": "json", "stream": False, "options": OPTIONS})
        for seed in SEEDS:
            jobs = [(size, arm) for size in SIZES for arm in ("full", "selected")]
            random.Random(seed).shuffle(jobs)
            for size, arm in jobs:
                result = trial(work / str(size), fixtures[size], size, arm, seed, count)
                runs.append(result)
                print(size, arm, seed, result["verified"], flush=True)
        summary = {}
        for arm in ("full", "selected"):
            group = [r for r in runs if r["arm"] == arm]
            wins = sum(r["verified"] for r in group)
            total = sum(r["modelTokens"] for r in group)
            summary[arm] = {"trials": len(group), "verified": wins, "modelTokens": total,
                            "retries": sum(len(r["attempts"]) - 1 for r in group),
                            "tokensPerSuccess": total / wins if wins else None,
                            "serializedPerSuccess": {t: sum(r["wireTokens"][t] for r in group) / wins if wins else None
                                                     for t in group[0]["wireTokens"]}}
        report = {"model": model, "server": api("/api/version"), "summary": summary, "trials": runs}
        (args.out / f"{prefix}-model.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
