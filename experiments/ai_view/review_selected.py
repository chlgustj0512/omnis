"""Cross-check live trials and replay explicit editor choices without calling a model."""
import argparse
import hashlib
import json
from pathlib import Path
from statistics import median
import tempfile
import zipfile

from benchmark import Counts, measure
from compare import Trial, run_py, wire
from derived_trials import derived
from fixtures import fixtures, held_out, package
from omnis_view import EXE, ROOT, bind_command, parse_reply


def load(path):
    return json.loads(path.read_bytes())


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def replay_goals(folder):
    """Replay model replies through the outcome check; keep model and replay costs distinct."""
    cases={case.name:case for case in derived()}
    config=load(folder/"model-config.json")
    records=[json.loads(line) for line in (folder/"model-trials.jsonl").read_bytes().splitlines()]
    index={(r["case"],r["arm"],r["seed"]):r for r in records}
    arms=load(folder/"model-summary.json")
    assert config["executable_sha256"]==digest(EXE)
    assert set(index)=={(c,a,s) for c in cases for a in arms for s in config["seeds"]} and len(index)==len(records)
    rows=[]
    with tempfile.TemporaryDirectory() as tmp:
        for name,case in cases.items():
            work=Path(tmp)/name
            work.mkdir()
            pkg=package(case,work)
            for arm in arms:
                address=arm.removesuffix("-full-reply").removesuffix("-new-only")
                trial=Trial(case,pkg,address)
                for seed in config["seeds"]:
                    record=index[name,arm,seed]
                    pair=index[name,address+"-full-reply",seed]
                    assert record["attempts"][0]["messages"][1:]==pair["attempts"][0]["messages"][1:]
                    assert record["expected"]==trial.correct
                    for a in record["attempts"]:
                        selected=trial.correct["row"]
                        command=bind_command(trial.view,parse_reply(a["reply"]),selected if arm.endswith("-new-only") else None)
                        assert command==a["dispatch"]
                        passed=False
                        try:
                            if command["row"]!=selected:
                                raise ValueError("different selected row")
                            if address=="omnis-uuid":
                                trial.view.apply(command,expected_output=case.after,entry=case.entry)
                            else:
                                actual=run_py(trial.view.apply(command),case.entry)
                                if actual!=case.after:
                                    raise ValueError(f"candidate output mismatch: expected {case.after!r}, observed {actual!r}")
                            passed=True
                            verdict="verified"
                        except ValueError as exc:
                            verdict=str(exc)
                        assert passed==(a["receipt"]["result"]=="verified")
                        rows.append({"case":name,"arm":arm,"seed":seed,"command":command,"passed":passed,"verdict":verdict})
    (folder/"outcome-replay.json").write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding="utf8")


def verify(out, current):
    counts=Counts()
    old=load(ROOT/"output/ai-view-0.22/comparison.json")
    latest=load(current)
    assert latest["sha256_exe"]==digest(EXE) and old["tokenizer_sha256"]==latest["tokenizer_sha256"]
    assert old["cases"].keys()==latest["cases"].keys()
    for key,case in latest["cases"].items():
        assert case["views"]==old["cases"][key]["views"]
    config=load(out/"model-config.json")
    assert config["executable_sha256"]==digest(EXE)
    if not all(digest(Path(__file__).with_name(k))==v for k,v in config["runner_sha256"].items()):
        # Published model trials keep the exact adapter they used. The fresh
        # replays below exercise the current adapter on the same requests.
        with zipfile.ZipFile(out/"trial-adapters.zip") as frozen:
            assert all(hashlib.sha256(frozen.read(k)).hexdigest()==v for k,v in config["runner_sha256"].items())
    summary=load(out/"model-summary.json")
    trials=[json.loads(l) for l in (out/"model-trials.jsonl").read_bytes().splitlines()]
    results={}
    corpus=[*fixtures(),*held_out()]
    expected={(c.name,lang+"-"+mode,seed) for c in corpus for lang in ("python-location","omnis-uuid")
              for mode in ("full-reply","new-only") for seed in config["seeds"]}
    index={(r["case"],r["arm"],r["seed"]):r for r in trials}
    assert expected==set(index) and len(index)==len(trials)
    for (name,arm,seed),trial in index.items():
        if arm.endswith("-full-reply"):
            paired=index[name,arm.removesuffix("-full-reply")+"-new-only",seed]
            assert trial["attempts"][0]["messages"][1:]==paired["attempts"][0]["messages"][1:]
            assert trial["expected"]==paired["expected"]
        if trial["success"]:
            assert trial["attempts"][-1]["dispatch"]==trial["expected"]
    for arm,s in summary.items():
        arm_trials=[r for r in trials if r["arm"]==arm]
        attempts=[a for r in arm_trials for a in r["attempts"]]
        assert sum(r["success"] for r in arm_trials)==s["verified"]
        assert sum(a["counts"]["eval_count"]+a["counts"]["prompt_eval_count"] for a in attempts)==s["model_tokens_all_attempts"]
        assert len(attempts)-len(arm_trials)==s["retry_count"]
    with tempfile.TemporaryDirectory() as tmp:
        for case in corpus:
            folder=Path(tmp)/case.name
            folder.mkdir()
            pkg=package(case,folder)
            trial=Trial(case,pkg,"omnis-uuid")
            row=trial.view.select(trial.correct["row"],trial.view.revision)
            # The editor already has the address, base revision and user-entered
            # number. Time a fresh view, bind, and the same independent oracle.
            def replay():
                live=Trial(case,pkg,"omnis-uuid")
                target=live.view.select(row,trial.view.revision)
                command=bind_command(live.view,{"new":case.new},target)
                assert command==trial.correct
                live.verify(command)
                return command
            samples=[]
            for _ in range(3):
                cmd,sample=measure(replay)
                samples.append(sample)
            fields={"request":{"base":trial.view.revision,"select":row,"new":case.new},
                    "dispatch":cmd,"receipt":{"tool":"edit","result":"verified"}}
            results[case.name]={"wire":fields,"serialized_tokens":counts(wire(fields)),
                                "correct":True,"model_calls":0,"host_samples":samples}
    raw=[sample for case in results.values() for sample in case["host_samples"]]
    report={"native_sha256":digest(EXE),"model_jobs":len(trials),"all_paired_input_packets_equal":True,
            "reference_views_equal_to_022":list(latest["cases"]),"tokenizer_sha256":latest["tokenizer_sha256"],
            "integer_tasks_no_model":results,"direct_replay_samples":len(raw),
            "direct_replay_ms_median":median(s["wall_ms"] for s in raw),
            "direct_replay_sampled_rss_median_bytes":median(s["sampled_process_tree_rss_max"] for s in raw),
            "scope":"Typed selection and number supplied by caller; time includes fixture oracle lookup, patch and execution checks. Host RSS includes the Python harness and its child processes."}
    (out/"verification.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    if (out/"derived/model-summary.json").exists():
        replay_goals(out/"derived")


if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--out",required=True,type=Path)
    p.add_argument("--comparison",required=True,type=Path)
    args=p.parse_args()
    verify(args.out,args.comparison)
