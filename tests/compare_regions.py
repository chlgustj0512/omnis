"""Compare two local runners on the same tracked sources. No timing gate."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from check_refactor import ROOT, digest, run


def invoke(*cmd):
    return subprocess.run(cmd, capture_output=True, timeout=120)


def failure(p):
    code = re.search(rb"\bE_[A-Z_0-9]+\b", p.stderr)
    assert p.returncode and code and not p.stdout, (p.args, p.returncode, p.stderr[:180])
    return p.returncode, code[0].decode()


def compare(folder, previous, current, compare_plans=False):
    paths = subprocess.check_output(["git", "ls-files", "-z", "examples/*.omni"], cwd=ROOT)
    stats, excluded, rejected, blockers = Counter(), {}, Counter(), Counter()
    gained, lost = [], []
    for k, source in enumerate(paths.decode().rstrip("\0").split("\0")):
        path = ROOT/source
        stats["sources"] += 1
        old, new = folder/f"a{k}.obc", folder/f"b{k}.obc"
        a = invoke(previous, "build", path, old)
        b = invoke(current, "build", path, new)
        if a.returncode or b.returncode:
            assert failure(a) == failure(b) and not old.exists() and not new.exists(), source
            excluded[source] = failure(a)[1]
            continue
        assert (a.stdout, a.stderr) == (b.stdout, b.stderr) and digest(old) == digest(new), source
        stats["identicalImages"] += 1
        # A bounded sample of simple top-level declarations. No attempt to
        # synthesize arguments, resolve modules, grant resources or link apps.
        text = path.read_text(encoding="utf-8-sig")
        for name in re.findall(r"(?m)^\d+ (?:함수|function) (\w+)[ \t]*\r?$", text):
            stats["entries"] += 1
            report = json.loads(run(current, "inspect-region", new, name))
            if compare_plans:
                prior = json.loads(run(previous, "inspect-region", old, name))
                assert prior["imageSha256"] == report["imageSha256"]
                stats["previousEligible"] += int(prior["eligible"])
                stats["currentEligible"] += int(report["eligible"])
                if prior["eligible"] != report["eligible"]:
                    changes = gained if report["eligible"] else lost
                    changes.append(dict(source=source, entry=name))
            p = invoke(previous, "run-many", old, "--case", name)
            q = invoke(current, "run-many", new, "--case", name)
            if p.returncode or q.returncode:
                assert failure(p) == failure(q), (source, name)
                rejected[failure(p)[1]] += 1
            else:
                assert (p.stdout, p.stderr) == (q.stdout, q.stderr), (source, name)
                stats["ordinaryResults"] += 1
            if not report["eligible"]:
                stats["ineligible"] += 1
                blockers.update(f["reason"] for f in report["findings"])
            elif q.returncode:
                assert failure(q)[1] == "E_ENTRY", (source, name, q.stderr)
                stats["needsArguments"] += 1
            else:
                guarded = json.loads(run(current, "run-many", new, "--region", "--case", name))
                assert guarded.pop("region")["guardedCalls"] == 1 and guarded == json.loads(q.stdout)
                stats["threeWayResults"] += 1
    assert stats["threeWayResults"] and stats["ineligible"] and stats["identicalImages"]
    result = dict(previous=digest(previous), current=digest(current), counts=stats,
                  excluded=excluded, ordinaryErrors=rejected, blockers=blockers)
    if compare_plans:
        result.update(gained=gained, lost=lost)
    return result


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", type=Path, required=True)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--compare-plans", action="store_true",
                        help="Also inspect eligibility if both runners support inspect-region")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="판본 비교 ") as tmp:
        result = compare(Path(tmp), args.baseline.resolve(strict=True), args.exe.resolve(strict=True),
                         args.compare_plans)
        print(json.dumps(result, ensure_ascii=False, indent=2))
