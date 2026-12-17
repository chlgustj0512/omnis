"""Measure line sensitivity in the page bootstrap without editing build inputs.

Use a page build produced locally from this checkout. This probe
executes that build, never participates in constructing it, and treats
improvements in line independence as observations, not test failures.
"""
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from bootstrap_host import RV_IMAGES, direct_rv, host_outputs, host_view_count

ROOT = Path(__file__).resolve().parents[1]
STAGES = (("view", "조립대상"), ("stateview", "상태대상"), ("romview", "읽기대상"),
          ("denseview", "목록대상"), ("pageview", "묶음대상"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inside(parent, relative):
    path = (parent / relative).resolve(strict=True)
    if not path.is_relative_to(parent) or not path.is_file():
        raise ValueError(relative)
    return path


def page_stages(meta):
    if not direct_rv(meta):
        return STAGES
    assert RV_IMAGES.items() <= meta["verified"].items(), "incomplete page build"
    return tuple(row for row in STAGES if row[0] + ".obc" in RV_IMAGES)


def probe(stage, work, stages):
    exe = stage / "omnis.exe"
    output = []
    for name, entry in stages:
        image = stage / (name + ".obc")
        plan = json.loads(subprocess.check_output([exe, "run", image, entry], timeout=60))
        log = json.loads((stage / (name + "s.json")).read_bytes())
        for rule, receipt in zip(plan, log, strict=True):
            action, source, _, input_hash, expected = rule
            target = receipt["output"]
            assert source == receipt["source"] and input_hash == receipt["inputHash"]
            assert expected == receipt["receipt"]["sha256"]
            # Later stages consume earlier outputs from the same generation.
            parent = stage if source.startswith(("base/", "prev/", "prior20/")) else ROOT / "src"
            original = inside(parent, source)
            reference = inside(stage, target)
            assert digest(original) == input_hash and digest(reference) == expected
            folder = work / str(len(output))
            folder.mkdir()
            shifted = folder / "shifted.txt"
            shifted.write_bytes(b"\n" + original.read_bytes())
            assert digest(shifted) != input_hash
            for src in (original, shifted):
                dest = folder / ("control.txt" if src == original else "trial.txt")
                cmd = [exe, "fold-files", image, action, "누적", "완성",
                       "--read-file", src, "--write-text", dest]
                result = subprocess.run(cmd, capture_output=True, timeout=60)
                assert not result.stderr, (name, source, result.stderr)
                r = json.loads(result.stdout)
                if src == original:
                    assert result.returncode == 0 and r["sha256"] == expected == digest(dest)
                elif result.returncode:
                    assert result.returncode == 1 and not dest.exists(), (name, source, r)
                    outcome = r["error"]
                    assert outcome in ("E_VIEW_START", "E_VIEW_END", "E_VIEW_ORDER"), (name, source, r)
                else:
                    assert r["sha256"] == digest(dest)
                    data = dest.read_bytes()
                    if data == reference.read_bytes():
                        outcome = "identical"
                    elif data == b"\n" + reference.read_bytes():
                        outcome = "leading-newline"
                    else:
                        outcome = "changed"
            assert digest(original) == input_hash and digest(reference) == expected
            output.append(dict(stage=name, rule=action, source=source, output=target, outcome=outcome))
    return output


def consumers(rows, dest, host):
    """Follow staged file edges only. A source-relative path can have
    exactly the same spelling as a staged output without depending on it."""
    meta = json.loads((dest / "rebuild.json").read_bytes())
    includes = json.loads((dest / "compiler-includes.json").read_bytes())
    assert meta["host"] == host
    files = set(includes) | {key for unit in includes.values() for _, key in unit}
    staged = {key.removeprefix("stage:") for key in files if key.startswith("stage:")}
    outputs = {r["output"]: r for r in rows}
    assert len(outputs) == len(rows)
    copied = set(outputs).intersection(meta["imports"])
    direct = copied.intersection(staged)
    reached = set()
    for key in direct:
        seen = set()
        while True:
            if key in seen:
                raise ValueError("cyclic view dependency")
            seen.add(key)
            reached.add(key)
            key = outputs[key]["source"]
            if not key.startswith(("base/", "prev/", "prior20/")):
                break
    for key, row in outputs.items():
        row["usage"] = ("direct" if key in direct else "upstream" if key in reached
                        else "copied" if key in copied else "bootstrap")
    return dict(Counter(r["usage"] for r in rows))


def check_regressions(rows, baseline):
    """Only existing fragile transformations may remain on the compiler path."""
    if baseline.get("format") != "omnis-view-probe/1" or baseline.get("generations") != 2:
        raise ValueError("expected a two-generation view probe report")

    def identity(row):
        return row["stage"], row["rule"], row["source"], row["output"]

    def on_path(row):
        return row["usage"] in ("direct", "upstream")

    failures = {"E_VIEW_START", "E_VIEW_END", "E_VIEW_ORDER"}
    known = {identity(row): row for row in baseline["rows"] if row["outcome"] in failures}
    issues = []
    sensitive = Counter()
    for row in rows:
        if row["outcome"] in ("identical", "leading-newline"):
            continue
        key = identity(row)
        old = known.get(key)
        sensitive[row["usage"]] += 1
        if row["outcome"] not in failures:
            issues.append(("unexpected output", key, row["outcome"]))
        elif not old:
            issues.append(("new line dependency", key))
        elif on_path(row) and not on_path(old):
            issues.append(("now used by compiler", key))
    if issues:
        raise ValueError(f"bootstrap view regressions: {issues}")
    return sensitive


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("dest", type=Path, help="local build-check output with the include map")
    cli.add_argument("--baseline", type=Path, help="reject new line dependencies against this report")
    cli.add_argument("--report", type=Path)
    args = cli.parse_args()
    dest = args.dest.resolve(strict=True)
    base = dest / "base"
    meta = json.loads((base / "rebuild.json").read_bytes())
    assert meta["generations"] == 2
    assert host_outputs(meta) <= meta["verified"].keys()
    stages = page_stages(meta)
    manifests = []
    for name in ("first", "second"):
        stage = base / name
        for key, value in meta["verified"].items():
            assert digest(inside(stage, key)) == value.lower(), key
        with TemporaryDirectory() as temp:
            for key, _ in stages:
                assert {key + ".obc", key + "s.json"} <= meta["verified"].keys()
            manifests.append(probe(stage, Path(temp), stages))
    assert manifests[0] == manifests[1]
    rows = manifests[0]
    assert sum(row["stage"] == "view" for row in rows) == host_view_count(meta)
    for stage, _ in stages:
        group = [r for r in rows if r["stage"] == stage]
        print(stage, len(group), dict(Counter(r["outcome"] for r in group)))
    totals = dict(Counter(r["outcome"] for r in rows))
    usage = consumers(rows, dest, meta["verified"]["omnis.exe"])
    print("두 세대 일치", len(rows), totals, usage)
    if args.baseline:
        fragile = check_regressions(rows, json.loads(args.baseline.read_bytes()))
        print(f"줄 위치 의존 · 직접 {fragile['direct']}개, 선행 {fragile['upstream']}개, "
              f"그 밖의 조립 {fragile['copied'] + fragile['bootstrap']}개, 새 의존 없음")
    if args.report:
        header = dict(format="omnis-view-probe/1", host=meta["verified"]["omnis.exe"],
                      generations=2, totals=totals, usage=usage)
        with args.report.open("x", encoding="utf8", newline="\n") as file:
            lines = ",\n".join("    " + json.dumps(r, ensure_ascii=False) for r in rows)
            file.write(json.dumps(header, indent=2)[:-2] + ',\n  "rows": [\n' + lines + '\n  ]\n}\n')


if __name__ == "__main__":
    main()
