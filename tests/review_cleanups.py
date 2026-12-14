"""Compare unchanged 0.22 tasks and measure the space reserved by cleanup."""
import hashlib
import json
import argparse
from pathlib import Path
from statistics import median
import subprocess
import tempfile
from zipfile import ZipFile

from source_fixture import pin


ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / "output/seed-0.22-2026-12-08"
BUILD = ROOT / "build"


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def run(*args):
    return subprocess.check_output(args, encoding="utf8", timeout=35).strip()


def main(tmp, reference=None):
    baseline = json.loads((OLD / "manifest.json").read_bytes())
    binaries = {}
    with ZipFile(OLD / "baseline.zip") as archived:
        for key, name, expected in [
            ("exe", "omnis.exe", baseline["executable"]["sha256"]),
            ("bench", "omnis-bench-core.exe", baseline["measurement"]["bench_sha256"])]:
            previous = tmp / ("old-" + name)
            raw = archived.read("build/" + name)
            assert sha(raw) == expected
            previous.write_bytes(raw)
            binaries[key] = {"old": previous, "new": BUILD / name}

    samples = {}
    def measure(key, paths, count=11):
        rows = {name: [] for name in paths}
        for trial in range(count):
            names = list(paths)
            if trial % 2:
                names.reverse()
            for name in names:
                bench, image, entry = paths[name]
                rows[name].append(json.loads(run(bench, image, entry, "--obc")))
        for history in rows.values():
            assert all(r["value"] == history[0]["value"] for r in history)
        samples[key] = {k: {"samples": v, "median": {m: median(s[m] for s in v) for m in
                        ("gc_eval_peak","peak_working_set","eval_ms")}, "value": v[0]["value"]} for k, v in rows.items()}

    compatibility = {}
    for example in ("화면닫기","저녁준비"):
        src = ROOT / "examples/tasks" / (example + ".omni")
        paths = {}
        artifacts = {}
        for label, exe in binaries["exe"].items():
            dst = tmp / (label + example + ".obc")
            run(exe, "build", src, dst)
            artifacts[label] = (dst.read_bytes(), run(exe, "trace-tasks", dst))
            paths[label] = (binaries["bench"][label], dst, "주함수")
        assert artifacts["old"] == artifacts["new"]
        compatibility[example] = dict(image_bytes=len(artifacts["new"][0]),image_sha256=sha(artifacts["new"][0]),
                                      trace_sha256=sha(artifacts["new"][1].encode()))
        measure(example, paths)
    refusal = subprocess.run([binaries["exe"]["old"], "check", ROOT/"examples/tasks/정리순서.omni"],
                             capture_output=True, encoding="utf8")
    assert refusal.returncode and "E_TYPE" in refusal.stderr

    paths = {}
    for count in (0, 1, 16, 63):
        src = tmp / f"count-{count}.omni"
        image = src.with_suffix(".obc")
        code = f"""1 function finish
1-1 output result<boolean,text>
1-2 return ok(true)
2 function body
2-1 output result<integer,task.start_error>
2-2 loop mode:times count:{count}
2-2-1 const registered value:propagate(task.cleanup(finish()))
2-3 return ok(9)
3 function main
3-1 output result<result<integer,task_reason<task.start_error>>,task.start_error>
3-2 const t value:propagate(task.scope(body()))
3-3 return ok(task.wait(t))
"""
        src.write_bytes(pin(code,"cost/cleanups",0,True).encode())
        run(binaries["exe"]["new"], "build", src, image)
        trace = [json.loads(line) for line in run(binaries["exe"]["new"],"trace-tasks",image).splitlines()]
        assert trace[-1]["value"] == "성공(성공(9))" and sum(e["event"]=="cleanup-run" for e in trace)==count
        paths[str(count)] = (binaries["bench"]["new"], image, "main")
    measure("registrations", paths)
    if reference:
        for n, (_, image, entry) in paths.items():
            measure("paired/" + n, {"before": (reference, image, entry), "after": paths[n]})
        binaries["registration_benchmark"] = {"before":reference, "after":binaries["bench"]["new"]}
    return {"binaries": {k:{mode:sha(p.read_bytes()) for mode,p in v.items()} for k,v in binaries.items()},
            "compatibility": compatibility, "old_new_syntax_diagnostic":refusal.stderr.strip(),
            "samples_per_condition":11, "samples":samples}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference-bench", type=Path, help="compare the previous cleanup implementation on the same saved image")
    arguments = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        result = main(Path(folder), arguments.reference_bench.resolve() if arguments.reference_bench else None)
    (BUILD/"cleanup-costs.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    for name, row in result["samples"]["registrations"].items():
        print(name, row["median"])
