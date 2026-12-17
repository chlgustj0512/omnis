"""Verify opt-in historical builds without invoking a release archive or AI."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import ROOT, digest, read, run

FEATURES = dict(values="value-sites", revision="build-revision", compare="compare-revisions",
                examples="pin-examples", roles="value-roles", diagnostics="diagnose",
                stream="plan-stream", side="group-examples", trace="trace-examples")
DEMO = ROOT / "examples/edit/전시요금.omni"


def check(name, folder, home, before=None):
    exe = folder / "omnis.exe"
    meta = read(folder / "rebuild.json")
    label = "group" if name == "side" else name
    assert meta["format"] == f"omnis-{label}-build/1"
    for generation, expected in zip(("first", "second"), meta["compiler"], strict=True):
        assert digest(folder / generation / "omnis.exe") == digest(exe) == expected.lower()
    for key, file in (("adapter", "host.c"), ("dispatch", "doctor.inc")):
        assert digest(ROOT / "src/assembly/variants" / file) == meta[key].lower()
    help_text = run(exe, "--help")
    doctor = run(exe, "doctor", "--json")
    assert json.loads(doctor)["ok"]
    assert run(exe, "run", DEMO) == "[0, 0]"
    if before:
        for cmd in (("--help",), ("doctor", "--json"), ("run", DEMO), ("gate-plan",)):
            assert run(exe, *cmd) == run(before / "omnis.exe", *cmd), (name, cmd)
    enabled = set(list(FEATURES)[:list(FEATURES).index(name) + 1])
    for stage, command in FEATURES.items():
        assert ("omnis " + command in help_text) == (stage in enabled), (name, command)
    assert help_text.startswith("omnis value-sites" if name == "values" else "omnis doctor")
    if "diagnostics" in enabled:
        assert json.loads(run(exe, "diagnose", DEMO))["ok"]
    if "stream" in enabled:
        image = home / "lines.obc"
        run(exe, "build", ROOT / "src/stream/줄표시.omni", image)
        plan = json.loads(run(exe, "plan-stream", image, "준비", "줄표시", "완료", "--read-file", DEMO))
        assert plan["action"] == "plan" and plan["plan"]["imageSha256"] == digest(image)
    if "side" in enabled:
        package, cases = home / "exhibition.ons", home / "inputs.examples"
        run(exe, "pack", package, DEMO)
        rev = read(package)["revision"]
        run(exe, "pin-examples", package, rev, cases, "--case", "기획전시요금", "--arg", "0",
            "--case", "기획전시요금", "--arg", "4")
        groups = json.loads(run(exe, "group-examples", package, rev, package, rev, cases, digest(cases)))
        assert groups["changedCases"] == 0 and [g["cases"] for g in groups["groups"]] == [[1, 2]]
        if "trace" in enabled:
            data = json.loads(run(exe, "trace-examples", package, rev, cases, digest(cases)))
            assert [s["visits"] for s in data["trace"]["statements"] if s.get("module") == "특별"] == [[[2, 4, 1]]]


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("variant", choices=FEATURES)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--before", type=Path, help="working build of the same variant for comparison")
    args = cli.parse_args()
    with TemporaryDirectory() as tmp:
        check(args.variant, args.folder, Path(tmp), args.before)
    print(f"{args.variant} · 두 세대와 공개 명령, 예제 동작 확인")
