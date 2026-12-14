"""Compare both sources of expression facts on the three recorded AI lookup tasks."""
import json
from pathlib import Path
from statistics import median
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/ai_view"))
from benchmark import Counts, measure
from binding_table import field_usage, target_table
from binding_table_trials import CASES, OUT, programs
from compare import wire
from source_bindings import inspect


def main():
    counts = Counts()
    previous = json.loads((OUT / "field-query-guide/qwen2.5-coder-7b/config.json").read_bytes())
    report = {}
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as directory:
        for key, case in CASES.items():
            source = Path(directory) / (key + ".omni")
            source.write_bytes(programs(case, key)[0].encode())
            samples = {"seed": [], "omnis": []}
            baseline = None
            for order in ((False, True), (True, False), (False, True)):
                for reader in order:
                    (info, code), sample = measure(lambda: inspect([source], "3-4", expression_reader=reader))
                    assert code == 0
                    info["sources"][0]["file"] = source.name
                    if baseline is None:
                        baseline = wire(info)
                    assert wire(info) == baseline
                    samples["omnis" if reader else "seed"].append(sample)
            query = field_usage(info, case.occurrence)
            assert wire(query) == wire(previous["views"]["omnis-query"][key])
            report[key] = {
                "functions":case.functions, "fieldReads":len(case.order),
                "serializedResponseTokens":{mode:counts(wire(value)) for mode, value in
                                            (("full", info), ("table", target_table(info)), ("field", query))},
                "sameFullResponseBytes":True, "sameRecordedFieldResponseBytes":True,
                "medianMs":{k:round(median(v["wall_ms"] for v in rows), 1) for k, rows in samples.items()},
                "medianSampledPeakMiB":{k:round(median(v["sampled_process_tree_rss_max"] for v in rows)/2**20, 1)
                                        for k, rows in samples.items()},
                "samples":samples,
            }
    path = ROOT / "output/source-expression-0.23/lookup-costs.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf8")
    for key, row in report.items():
        print(key, row["medianMs"], row["serializedResponseTokens"]["field"])


if __name__ == "__main__":
    main()
