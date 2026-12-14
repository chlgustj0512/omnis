"""Freeze and cross-check the Windows ownership transfer and scheduler fuel evidence."""
import json
import shutil
import tempfile
import zipfile
from pathlib import Path

from review_files import BUILD, EXE, ROOT, call, digest
from source_fixture import pin

OUT = ROOT / "output/seed-0.23-dev-handoff"
OLD = ROOT / "output/seed-0.23-dev-files"


def main():
    OUT.mkdir(exist_ok=True)
    builds = ("omnis", "omnis-debug", "omnis-gc-stress")
    stems = [stem + suffix for stem in builds for suffix in ("-handoff", "-fuel", "-files")]
    stems += ["handoff-regressions", "analysis-report", "omnis-clock", "test-report", "test-report-debug", "pe-report"]
    reports = {key: json.loads((BUILD / (key + ".json")).read_bytes()) for key in stems}
    focus = reports["omnis-handoff"]
    assert len(focus["cases"]) == 17 and len(focus["views"]) == 6 and len(focus["host_faults"]) == 2
    for c in focus["cases"].values():
        assert c["kernel"]["remaining"] == 0
        assert c["kernel"]["acquired"] == c["kernel"]["closed"] == len(c["opened"])
    cases = {k: {f: v for f, v in c.items() if f != "kernel"} for k, c in focus["cases"].items()}
    ref = reports["omnis-fuel"]["cases"]
    for stem in builds:
        for suffix in ("-handoff", "-fuel", "-files"):
            rep = reports[stem + suffix]
            assert rep["passed"] and rep["executable_sha256"] == digest(BUILD / (stem + ".exe"))
        if stem != "omnis":
            assert reports[stem + "-handoff"]["cases"] == cases
        assert reports[stem + "-handoff"]["views"] == focus["views"]
        for kind, group in reports[stem + "-fuel"]["cases"].items():
            assert group["first_success"] == ref[kind]["first_success"]
            assert [(r["budget"], r["value"], r["turns"]) for r in group["budgets"]] == [
                (r["budget"], r["value"], r["turns"]) for r in ref[kind]["budgets"]]
    assert [r["budget"] for r in ref["option"]["budgets"] if r.get("previous_source") != r.get("previous_obc")] == [12, 13]
    checks = reports["handoff-regressions"]
    assert len(checks) == 37 and all(item["exit"] == 0 for item in checks.values())
    assert all(r["exit"] == r["warnings"] == 0 and all(
        digest(ROOT / "src/seed" / f) == h for f, h in r["inputs"].items()) for r in reports["analysis-report"])
    assert reports["pe-report"]["sha256"] == reports["omnis-clock"]["executable_sha256"] == digest(EXE)
    assert reports["omnis-clock"]["passed"]
    for key, stem in [("test-report", "omnis"), ("test-report-debug", "omnis-debug")]:
        assert reports[key]["passed"] and reports[key]["sha256"] == digest(BUILD / (stem + ".exe"))
    examples = ROOT / "examples/files"
    demo = examples / "읽기인계.omni"
    data = examples / "인사.txt"
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as folder:
        raw, pkg, img = [Path(folder) / n for n in ("source.omni", "package.ons", "image.obc")]
        shutil.copyfile(OLD / "첫바이트.ons", pkg)
        call(EXE, "build", pkg, img)
        assert img.read_bytes() == (OLD / "첫바이트.obc").read_bytes() and img.read_bytes()[8] == 11
        assert call(EXE, "trace-tasks", img, "--read-file", data) == (OLD / "첫바이트.trace.jsonl").read_bytes()
        legacy_hash = digest(img)
        raw.write_bytes(pin(demo.read_text(encoding="utf8"), "handoff/example", 0, True).encode())
        pkg.unlink()
        img.unlink()
        call(EXE, "pack", pkg, raw)
        call(EXE, "build", pkg, img)
        assert digest(img) == cases["example"]["image_sha256"] and img.read_bytes()[8] == 12
        trace = call(EXE, "trace-tasks", img, "--read-file", data)
        assert [json.loads(line) for line in trace.splitlines()] == cases["example"]["trace"]
        for f in (raw, pkg, img):
            assert call(EXE, "run", f, "--read-file", data).decode().strip() == cases["example"]["value"]
        shutil.copyfile(pkg, OUT / "읽기인계.ons")
        shutil.copyfile(img, OUT / "읽기인계.obc")
        (OUT / "읽기인계.trace.jsonl").write_bytes(trace)
    archive = [*sorted((ROOT / "src/seed").glob("*.*")), ROOT / "build.ps1", EXE, BUILD / "omnis-file-probe.exe",
               data, demo, examples / "첫바이트.omni", *(ROOT / "tests" / f for f in
               ("file_probe.c", "test_file_handoff.py", "test_task_fuel.py", "test_files.py",
                "source_fixture.py", "review_files.py", "review_handoff.py"))]
    with zipfile.ZipFile(OUT / "development.zip", "w", compression=zipfile.ZIP_DEFLATED) as z:
        for path in archive:
            z.write(path, path.relative_to(ROOT))
    for stem in stems:
        shutil.copyfile(BUILD / (stem + ".json"), OUT / (stem + ".json"))
    result = {"host": "Windows x64", "programs_per_build": len(cases), "views": focus["views"],
              "budgets_per_build": sum(len(g["budgets"]) for g in ref.values()),
              "previous_source_disagreed_at": [12, 13], "unchanged_profile_11_image": legacy_hash,
              "regression_commands_passed": len(checks), "builds": list(builds),
              "operating_system_faults": list(focus["host_faults"]),
              "inputs": {p.relative_to(ROOT).as_posix(): digest(p) for p in archive},
              "evidence": {p.name: digest(p) for p in sorted(OUT.iterdir()) if p.name != "verification.json"}}
    (OUT / "verification.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf8")
    print(len(cases), "programs,", result["budgets_per_build"], "budgets per build,", len(checks), "regression commands")


if __name__ == "__main__":
    main()
