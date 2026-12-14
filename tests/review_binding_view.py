"""Audit the matched jobs, retry-inclusive denominators, token counts and control sizes."""
from hashlib import sha256
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/ai_view"))
from benchmark import Counts
from binding_table_trials import CASES, FEATURES, OUT, QUERIES
from compare import wire


def read(path):
    return json.loads(path.read_bytes())


def main():
    count = Counts()
    controls = read(OUT/"controls/comparison.json")
    costs = read(OUT/"measurements.json")
    exe = sha256((ROOT/"build/omnis.exe").read_bytes()).hexdigest()
    assert controls["sha256_exe"] == costs["runtimeSha256"] == exe
    views = controls["cases"]["97-functions"]["views"]
    baseline = {k:v["tokens"]["o200k_base"] for k,v in views.items() if v is not None}
    for v in views.values():
        if v is not None:
            assert count(v["text"]) == v["tokens"]
    for name, value in {"python-plain":1185,"python-signatures":1668,"python-ast-signatures":70,"python-ast-plain":57,
                        "omnis-explicit":3621,"omnis-compact":3135,"omnis-deps-compact":127,"omnis-deps-explicit":143,
                        "omnis-historical-compact":2645,"omnis-historical-minimal":2249}.items():
        assert baseline[name] == value
    result = {"exeSha256":exe,"controls":list(controls["cases"]),"97FunctionTokens":baseline,"jobs":0,
              "models":{},"inputsSha256":{}}
    result["implementationSha256"] = {
        name:sha256((ROOT/name).read_bytes()).hexdigest()
        for name in ("build/omnis-source-syntax.exe","src/bootstrap/bind/이름연결.omni",
                     "experiments/ai_view/source_bindings.py","experiments/ai_view/binding_table.py",
                     "experiments/ai_view/binding_table_trials.py","experiments/ai_view/call_site_trials.py")}
    for name in ("qwen2.5-coder-7b","llama3.1-8b"):
        totals = {}
        for arm_set, directory in ((FEATURES, OUT/name),(QUERIES, OUT/"field-query"/name),
                                   (QUERIES, OUT/"field-query-guide"/name)):
            rows = [json.loads(line) for line in (directory/"tasks.jsonl").read_bytes().splitlines()]
            config = read(directory/"config.json")
            assert config["runtime"] == exe
            expected = {(k,a,s) for k in CASES for a in arm_set for s in (17,29)}
            assert len(rows) == len(expected) and expected == {tuple(r["job"]) for r in rows}
            if arm_set == FEATURES:
                settings = config
            else:
                assert (config["options"],config["digest"]) == (settings["options"],settings["digest"])
            guided = directory.parent.name == "field-query-guide"
            if guided:
                plain_queries = read(OUT/"field-query"/name/"config.json")
                assert config["jobs"] == plain_queries["jobs"]
                assert all(config["views"][a] == plain_queries["views"][a] for a in arm_set)
            summary = read(directory/"summary.json")
            for arm in arm_set:
                group = [r for r in rows if r["job"][1] == arm]
                done = sum(r["success"] for r in group)
                attempts = [a for r in group for a in r["attempts"]]
                model_tokens = sum(a["model"]["input"] + a["model"]["output"] for a in attempts)
                row = summary[arm]
                assert (row["tasks"],row["success"],row["totalModelTokens"],row["retries"]) == (
                    len(group),done,model_tokens,len(attempts)-len(group))
                assert row["modelTokensPerSuccess"] == (model_tokens/done if done else None)
                traffic = {k:0 for k in count("")}
                dispatches = {k:0 for k in traffic}
                for run in group:
                    assert run["wire"] == count(wire(run["events"]))
                    assert 1 <= len(run["attempts"]) <= 2 and run["success"] == run["attempts"][-1]["verified"]
                    for k in traffic:
                        traffic[k] += run["wire"][k]
                    for event in run["events"][1:]:
                        if "dispatch" in event:
                            for k,n in count(wire(event["dispatch"])).items():
                                dispatches[k] += n
                assert row["wirePerSuccess"] == {k:v/done if done else None for k,v in traffic.items()}
                totals[arm + ("-guide" if guided else "")] = {**row,"allWireTokens":traffic,"allDispatchedEditTokens":dispatches,
                               "failedAttempts":len(attempts)-done,
                               "allModelSeconds":sum(a["model"]["ms"] for a in attempts)/1000}
            result["jobs"] += len(rows)
        result["models"][name] = totals
    for file in [*OUT.rglob("tasks.jsonl"), *OUT.rglob("config.json"), OUT/"controls/comparison.json",OUT/"measurements.json"]:
        result["inputsSha256"][file.relative_to(OUT).as_posix()] = sha256(file.read_bytes()).hexdigest()
    assert result["jobs"] == 96
    for size in costs["sizes"].values():
        for view in size["views"].values():
            assert view["originalEqualsExpanded"]
        for direct in size["direct"].values():
            assert direct["modelCalls"] == 0 and direct["tokens"] == count(wire(direct["wire"]))
            assert direct["wire"][-1]["response"]["verified"]
    (OUT/"verification.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf8")
    print("PASS 96 jobs, both models, three encodings, six direct edits, eight original controls")


if __name__ == "__main__":
    main()
