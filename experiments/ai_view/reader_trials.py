"""Replay fixed ownership reports and compare full vs. expandable views on a local model."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import random
import statistics
import time

from benchmark import Counts, measure
from compare import wire
from model_trials import MODEL, OPTIONS, api
from omnis_view import EXE, parse_reply
from reader_view import ReaderView


LIST = ("List every diagnosed use, findings first then conditional. For each write the group "
        "and the use.path separated by one space. If both groups are empty return an empty rows array.")
CAUSES = ("List all transfer site.path values of the first findings entry in report order, "
          "one path per string.")
RULE = "Use the supplied OMNIS diagnostic reply. Return a JSON object with a rows array of strings."
SCHEMA = {"type": "object", "properties": {"rows": {"type": "array", "items": {"type": "string"}}},
          "required": ["rows"], "additionalProperties": False}
CASES = {"keep-keep-primary": (LIST, []), "move-keep-primary": (LIST, ["conditional 1-9"]),
         "move-move-primary": (LIST, ["findings 1-9"]), "selected-ab-x": (CAUSES, ["1-11", "1-12"])}


def lookup(raw, mode, detail):
    view = ReaderView(raw)
    if mode == "full":
        return [{"request": ["read"], "response": {"report": view.digest, "body": view.report}}]
    result = [{"request": ["overview"], "response": view.overview()}]
    if detail:
        args = [view.digest, "findings", 0]
        result.append({"request": ["detail", *args], "response": view.detail(*args)})
    return result


def run(raw, name, mode, seed, count):
    question, target = CASES[name]
    exchanges, metrics = measure(lambda: lookup(raw, mode, question == CAUSES))
    messages = [{"role": "system", "content": RULE}, {"role": "user", "content":
                 question + "\n" + wire([x["response"] for x in exchanges])}]
    traffic = list(exchanges)
    attempts = []
    begin = time.perf_counter()
    for _ in range(2):
        request = {"model": MODEL, "messages": list(messages), "format": SCHEMA, "stream": False,
                   "keep_alive": "5m", "options": {**OPTIONS, "seed": seed}}
        response = api("/api/chat", request)
        answer = response["message"]["content"]
        try:
            passed = parse_reply(answer) == {"rows": target}
        except (TypeError, ValueError):
            passed = False
        traffic.extend([request, response, {"verified": passed}])
        attempts.append(response)
        if passed:
            break
        messages.extend([{"role": "assistant", "content": answer},
                         {"role": "user", "content": "Verification failed. Recheck the requested fields and order."}])
    return {"task": name, "mode": mode, "seed": seed, "verified": passed, "lookupMetrics": metrics,
            "chatSeconds": time.perf_counter() - begin, "lookupCount": len(exchanges), "traffic": traffic,
            "wire": count(wire(traffic)), "retries": len(attempts)-1,
            "modelTokens": sum(r["prompt_eval_count"] + r["eval_count"] for r in attempts)}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--evidence", type=Path, required=True)
    p.add_argument("--out", type=Path, required=True)
    args = p.parse_args()
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    source = json.loads(args.evidence.read_bytes())
    assert source["executable"] == hashlib.sha256(EXE.read_bytes()).hexdigest()
    corpus = {c["name"]: wire(c["current"]).encode() for c in source["cases"]}
    count = Counts()
    model = next(m for m in api("/api/tags")["models"] if m["name"] == MODEL)
    config = {"model": model, "server": api("/api/version"), "settings": OPTIONS, "seeds": [17, 29],
              "taskOrderSeed": 23, "maxRetries": 1, "tasks": CASES, "executable": source["executable"],
              "rule": RULE, "schema": SCHEMA, "evidenceSha256": hashlib.sha256(args.evidence.read_bytes()).hexdigest()}
    # Check every address against the original diagnostic, including field IDs and transfer witnesses.
    for raw in corpus.values():
        v = ReaderView(raw)
        for group in ("findings", "conditional"):
            assert len(v.overview()[group]) == len(v.report[group])
            for index, hit in enumerate(v.report[group]):
                assert v.detail(v.digest, group, index) == hit
    jobs = [(name, mode, seed) for name in CASES for mode in ("full", "overview") for seed in config["seeds"]]
    random.Random(config["taskOrderSeed"]).shuffle(jobs)
    groups = defaultdict(list)
    with (out/"model-trials.jsonl").open("w", encoding="utf8") as output:
        for name, mode, seed in jobs:
            row = run(corpus[name], name, mode, seed, count)
            output.write(wire(row)+"\n")
            output.flush()
            groups[mode].append(row)
            groups[name+"/"+mode].append(row)
            print(name, mode, seed, row["verified"], flush=True)
    summary = {}
    for mode, rows in groups.items():
        ok = sum(r["verified"] for r in rows)
        summary[mode] = {"verified": ok, "jobs": len(rows), "retries": sum(r["retries"] for r in rows),
                         "lookups": sum(r["lookupCount"] for r in rows),
                         "modelTokensPerSuccess": sum(r["modelTokens"] for r in rows)/ok if ok else None,
                         "wireTokensPerSuccess": {k: sum(r["wire"][k] for r in rows)/ok if ok else None for k in rows[0]["wire"]},
                         "medianChatSeconds": statistics.median(r["chatSeconds"] for r in rows)}
    (out/"model-summary.json").write_text(json.dumps({"config": config, "summary": summary}, ensure_ascii=False, indent=2), encoding="utf8")


if __name__ == "__main__":
    main()
