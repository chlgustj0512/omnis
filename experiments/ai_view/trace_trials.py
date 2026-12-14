"""Matched full and ticket-scoped trace questions with independent answers."""
import argparse
import hashlib
import json
from pathlib import Path
import random
import statistics
import time

from benchmark import Counts
from compare import wire
from model_trials import MODEL, OPTIONS, api
from omnis_view import ROOT, parse_reply
from trace_view import select_events

EVIDENCE = ROOT / "output/seed-0.23-dev-handoff/omnis-handoff.json"
# (name, ticket, destinations in execution order, cleanup owner, closed successfully)
TASKS = [("example", 3, [1], 1, True), ("two-hops", 4, [2, 1], 1, True),
         ("close-order", 5, [], 3, True), ("at-capacity", 3, [1], 1, True),
         ("receiver-close", 3, [1], 1, False)]
SHAPE = {"type": "object", "properties": {"destinations": {"type": "array", "items": {"type": "integer"}},
         "owner": {"type": "integer"}, "closed": {"type": "boolean"}},
         "required": ["destinations", "owner", "closed"], "additionalProperties": False}
RULE = ("Read an observed execution trace. For the specified file ticket, return all file-move to values in order, "
        "the actor of cleanup-run, and whether file-close succeeded (file-close-failed means false). "
        "A numbered event is [original line,event]. Answer using the supplied JSON schema.")


def trial(rows, task, mode, seed, count):
    name, ticket, moves, owner, closed = task
    expected = {"destinations": moves, "owner": owner, "closed": closed}
    raw = ("\n".join(map(wire, rows)) + "\n").encode()
    digest = hashlib.sha256(raw).hexdigest()
    started = time.perf_counter()
    lookup = {"tool": "read_trace", "sha256": digest}
    if mode == "ticket":
        lookup["tickets"] = [ticket]
        packet = select_events(raw, [ticket], digest)
    else:
        packet = {"sha256": digest, "lines": len(rows), "events": rows[:-1], "result": rows[-1]}
    question = f"Report destinations, owner and closed for file ticket {ticket}."
    feed = [{"role": "system", "content": RULE}, {"role": "user", "content": question + "\n" + wire(packet)}]
    transcript = [lookup, packet, {"rule": RULE, "question": question, "schema": SHAPE}]
    attempts = []
    for _ in range(2):
        response = api("/api/chat", {"model": MODEL, "messages": feed, "format": SHAPE,
                       "stream": False, "keep_alive": "15m", "options": {**OPTIONS, "seed": seed}})
        reply = response["message"]["content"]
        try:
            answer = parse_reply(reply)
            # JSON distinguishes true/false from 1/0.
            good = json.dumps(answer, sort_keys=True) == json.dumps(expected, sort_keys=True)
        except ValueError:
            good = False
        receipt = {"verified": good}
        attempts.append({"reply": reply, "prompt": response["prompt_eval_count"], "generated": response["eval_count"],
                         "model_ns": response["total_duration"], "stop": response.get("done_reason"), "receipt": receipt})
        transcript.extend([reply, receipt])
        if good or len(attempts) == 2:
            break
        retry = wire(receipt) + " Retry once."
        transcript.append(retry)
        feed.extend([{"role": "assistant", "content": reply}, {"role": "user", "content": retry}])
    elapsed = time.perf_counter() - started
    return {"task": name, "ticket": ticket, "seed": seed, "mode": mode, "expected": expected,
            "lookup": lookup, "packet": packet, "question": question, "attempts": attempts, "success": good,
            "seconds": elapsed, "unique_wire_tokens": count(wire(transcript)), "packet_tokens": count(wire(packet))}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, required=True)
    dest = p.parse_args().out
    dest.mkdir(parents=True, exist_ok=True)
    src = json.loads(EVIDENCE.read_bytes())
    traces = {name: src["host_faults" if name == "receiver-close" else "cases"][name]["trace"] for name, *_ in TASKS}
    config = {"model": next(m for m in api("/api/tags")["models"] if m["name"] == MODEL),
              "server": api("/api/version"), "seeds": [17, 29], "options": OPTIONS, "rule": RULE, "schema": SHAPE,
              "max_retries": 1, "input_sha256": hashlib.sha256(EVIDENCE.read_bytes()).hexdigest(),
              "scripts": {n: hashlib.sha256(Path(__file__).with_name(n).read_bytes()).hexdigest() for n in
                          ("trace_trials.py", "trace_view.py", "model_trials.py", "benchmark.py")}}
    meta = dest / "config.json"
    if meta.exists() and json.loads(meta.read_bytes()) != config:
        raise ValueError("inputs or settings changed; choose a different output directory")
    meta.write_text(wire(config), encoding="utf8")
    log = dest / "trials.jsonl"
    records = [json.loads(x) for x in log.read_bytes().splitlines()] if log.exists() else []
    done = {(r["task"], r["mode"], r["seed"]) for r in records}
    count = Counts()
    api("/api/chat", {"model": MODEL, "messages": [{"role": "user", "content": "Return an empty JSON object."}],
                      "format": "json", "options": OPTIONS, "stream": False})
    for seed in config["seeds"]:
        jobs = [(task, mode) for task in TASKS for mode in ("full", "ticket")]
        random.Random(seed).shuffle(jobs)
        for task, mode in jobs:
            if (task[0], mode, seed) in done:
                continue
            row = trial(traces[task[0]], task, mode, seed, count)
            with log.open("a", encoding="utf8", newline="\n") as out:
                out.write(wire(row) + "\n")
            records.append(row)
            print(task[0], mode, seed, row["success"], flush=True)
    result = {}
    for mode in ("full", "ticket"):
        samples = [r for r in records if r["mode"] == mode]
        assert len(samples) == len(TASKS) * len(config["seeds"])
        successes = sum(r["success"] for r in samples)
        attempts = [a for r in samples for a in r["attempts"]]
        tokens = sum(a["prompt"] + a["generated"] for a in attempts)
        result[mode] = {"successes": successes, "runs": len(samples), "retries": len(attempts) - len(samples),
                        "model_tokens": tokens, "model_tokens_per_success": tokens / successes if successes else None,
                        "median_seconds": statistics.median(r["seconds"] for r in samples),
                        "unique_wire_per_success": {k: sum(r["unique_wire_tokens"][k] for r in samples) / successes
                           if successes else None for k in samples[0]["unique_wire_tokens"]}}
    (dest / "summary.json").write_text(json.dumps(result, indent=2), encoding="utf8")
    print(result)


if __name__ == "__main__":
    main()
