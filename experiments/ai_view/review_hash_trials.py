"""Reconcile saved attempts, wire text, independent task answers and host measurements."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import tempfile

from benchmark import Counts, measure
from compare import wire
from export_contract import read_contract
from hash_choice_trials import MODES as CHOICES, TRIAL_TASKS, fixtures as choice_fixtures
from hash_examples import MODES, OUT, QUESTIONS, ROOT, example_view, snapshot
from omnis_view import EXE, parse_reply


def load(path):
    return json.loads(path.read_bytes())


def summarize(folder, modes, counts, rejudge):
    rows = [json.loads(line) for line in (folder/"tasks.jsonl").read_bytes().splitlines()]
    config = load(folder/"config.json")
    saved = load(folder/"summary.json")
    assert config["runtime"] == sha256(EXE.read_bytes()).hexdigest()
    keys = {(task,mode,seed) for task in QUESTIONS for mode in modes for seed in (17,29)}
    assert len(rows) == len(keys) and {tuple(r["job"]) for r in rows} == keys
    result = {}
    for mode in modes:
        group = [r for r in rows if r["job"][1] == mode]
        measured = saved[mode]
        cost = retries = passed = should_call = should_stop = 0
        elapsed = 0
        traffic = {k:0 for k in counts("")}
        reply_counts, dispatch_counts = traffic.copy(), traffic.copy()
        for row in group:
            task = row["job"][0]
            assert row["wire"] == counts(wire(row["events"]))
            for encoding in traffic:
                traffic[encoding] += row["wire"][encoding]
            attempts = row["attempts"]
            retries += len(attempts)-1
            assert len(row["events"]) == 1 + len(attempts)
            for attempt,event in zip(attempts, row["events"][1:], strict=True):
                model = attempt["model"]
                cost += model["input"] + model["output"]
                elapsed += model["ms"]
                for encoding, n in counts(model["answer"]).items():
                    reply_counts[encoding] += n
                if "dispatch" in event:
                    for encoding,n in counts(wire(event["dispatch"])).items():
                        dispatch_counts[encoding] += n
                try:
                    reply = parse_reply(model["answer"])
                    # Use the task-specific, executing verifier even on the original examples trial.
                    real_mode = mode if mode in CHOICES else "omnis-contract"
                    rejudge(real_mode, reply, TRIAL_TASKS[task][1])
                    valid = True
                except ValueError:
                    valid = False
                assert valid == attempt["verified"]
            assert row["success"] == valid
            passed += valid
            if valid:
                if QUESTIONS[task][1][0] == "stop":
                    should_stop += 1
                else:
                    should_call += 1
        assert (passed,retries,cost) == (measured["success"],measured["retries"],measured["totalModelTokens"])
        assert all(traffic[k]/passed == measured["wirePerSuccess"][k] for k in traffic)
        result[mode] = {"jobs":len(group),"passed":passed,"supportedCorrectOf10":should_call,
            "unsupportedCorrectOf6":should_stop,"retries":retries,"modelTokens":cost,"modelTokensPerSuccess":cost/passed,
            "rejectedAttempts":len(group)+retries-passed,"totalWire":traffic,"wirePerSuccess":measured["wirePerSuccess"],
            "replyTokensAllAttempts":reply_counts, "dispatchTokensAllAttempts":dispatch_counts,
            "modelMsPerSuccess":round(elapsed/passed,2),"viewTokens":counts(wire(config["views"][mode]))}
    return result


def main(destination):
    counts = Counts()
    controls = load(OUT/"controls/comparison.json")
    assert controls["sha256_exe"] == sha256(EXE.read_bytes()).hexdigest()
    assert set(controls["cases"]) == {"nested-if","integer-loop","modules","tasks","97-functions"}
    sizes = {k:v["tokens"] for k,v in controls["cases"]["97-functions"]["views"].items()}
    assert {k:v["o200k_base"] for k,v in sizes.items()} == {
        "python-plain":1185,"python-typed":1670,"python-ast-plain":57,"python-ast-typed":72,
        "omnis-explicit":3621,"omnis-compact":3135,"omnis-deps-compact":127,"omnis-deps-explicit":143,
        "python-signatures":1668,"python-ast-signatures":70,"omnis-historical-compact":2645,"omnis-historical-minimal":2249}
    result = {"runtime":controls["sha256_exe"], "scopes":list(controls["cases"]), "sourceTokens97":sizes,
              "modelRuns":{}, "resources":{}, "modelGpuPeak":None}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        folder = Path(tmp)
        _, verify, _ = choice_fixtures(folder)
        for model in ("qwen2.5-coder-7b","llama3.1-8b"):
            base, choice = OUT/model, OUT/"choices"/model
            a,b = load(base/"config.json"), load(choice/"config.json")
            assert (a["model"],a["digest"],a["options"]) == (b["model"],b["digest"],b["options"])
            assert a["views"]["contract"] == b["views"]["omnis-contract"] == b["views"]["omnis-choice"]
            assert b["views"]["python-contract"] == b["views"]["python-choice"]
            result["modelRuns"][model] = {**summarize(base,MODES,counts,verify),**summarize(choice,CHOICES,counts,verify)}
        package = snapshot(folder)
        ops = {"contract":lambda:read_contract(package,"SHA256"),"contract-with-examples":lambda:example_view(package,folder)}
        previous = load(destination) if destination.exists() else None
        if previous is None:
            samples = {k:[] for k in ops}
            for i in range(3):
                for mode in (ops if i%2==0 else reversed(ops)):
                    _, measurement = measure(ops[mode])
                    samples[mode].append(measurement)
        else:
            samples = {mode:previous["resources"][mode]["runs"] for mode in ops}
            assert all(len(series) == 3 for series in samples.values())
        result["resources"] = {mode:{"runs":series, "medianMs":median(x["wall_ms"] for x in series),
               "medianSampledProcessTreeBytes":median(x["sampled_process_tree_rss_max"] for x in series)} for mode,series in samples.items()}
    if previous is None:
        destination.parent.mkdir(parents=True,exist_ok=True)
        destination.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    else:
        assert result == previous
    print("PASS 192 model tasks rejudged from responses, 5 control programs, 3 tokenizers")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output", type=Path, default=OUT/"verification.json",
                   help="an existing report is verified in place; use a fresh path for new timing samples")
    main(p.parse_args().output)
