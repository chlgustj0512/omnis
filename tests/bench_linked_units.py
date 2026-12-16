"""Measure exactly the linked build, then check the artifact and its result separately."""
import argparse
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from check_linked_units import FULL, helper, libraries, main, pressure, pressure_inputs
from check_refactor import digest, run
from probe_package_scale import assemble
from windows_memory import measure


def fixture(exe, work, label):
    src = work / "app.omni"
    if label == "metadata":
        source, flags = pressure_inputs(exe, work)
        return source, flags, "9"
    if label == "4097":
        flags = assemble(exe, work)
        text = main("Alpha::f1() + Bravo::f1()", setup=["const a value:0", "const b value:0"])
        expected = 682
    else:
        count = 2 if label == "pair" else 12
        flags = libraries(exe, work, [helper(i + 1) for i in range(count)])
        terms = [f"{i+1}*{k}::read(r:{k}::make(a:2))" for i, k in enumerate("ABCDEFGHIJKL"[:count])]
        text = main("+".join(terms), setup=["const xs value:[true]"])
        expected = sum(i * (4 + 3 * i) for i in range(1, count + 1))
    src.write_bytes(text.encode())
    return src, flags, str(expected)


def sample(exe, previous, work, label, repeats):
    src, flags, expected = fixture(exe, work, label)
    order = [("reuse", exe, []), ("full", exe, FULL)]
    if previous:
        order.append(("previous", previous, []))
    runs = {mode: [] for mode, _, _ in order}
    reference = None
    for round_no in range(repeats + 1):
        # A fresh process and new file every time. Alternate the order and
        # rotate the first position when measuring three configurations.
        offset = round_no % len(order)
        sequence = order[offset:] + order[:offset]
        if len(order) == 3 and round_no % 2:
            sequence = sequence[::-1]
        for mode, tool, opts in sequence:
            dest = work / f"{mode}-{round_no}.obc"
            args = ["--memory-stats", "build", src, dest, *flags, *opts, "--stats"]
            status, stdout, stderr, metrics = measure(work, tool, args)
            assert status == 0, (mode, stderr.decode())
            memory = json.loads(stderr)
            stats = json.loads(stdout)
            assert memory["runsStarted"] == 0
            if reference is None:
                reference = dest.read_bytes()
            assert dest.read_bytes() == reference, (round_no, mode)
            assert run(tool, "run", dest) == expected
            if not round_no:
                continue
            row = dict(**metrics, buildPeakBytes=memory["buildPeakBytes"],
                       checkPasses=stats["checkPasses"], statementChecks=stats["statementChecks"],
                       functionChecks=stats["functionChecks"])
            if tool == exe:
                for key in ("bodyChecks", "reusedBodies", "reusedRows", "reusedUnits", "discardedUnits"):
                    row[key] = stats[key]
                assert row["bodyChecks"] + row["reusedBodies"] == row["functionChecks"]
                assert row["reusedUnits"] == (flags.count("--library") if mode == "reuse" else 0)
            runs[mode].append(row)
    summary = {mode: {key: median(row[key] for row in items) for key in items[0]}
               for mode, items in runs.items()}
    return dict(fixture=label, expected=expected, sha256=digest(dest), bytes=len(reference),
                medians=summary, observations=runs)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--repeat", type=int, default=6)
    args = cli.parse_args()
    if args.repeat < 1:
        cli.error("--repeat must be positive")
    current = args.exe.resolve(strict=True)
    old = args.previous.resolve(strict=True) if args.previous else None
    print(json.dumps(dict(current=digest(current), previous=digest(old) if old else None,
                          repeat=args.repeat)), flush=True)
    for label in ("pair", "dozen", "metadata", "4097"):
        with TemporaryDirectory() as tmp:
            print(json.dumps(sample(current, old, Path(tmp), label, args.repeat)), flush=True)
    with TemporaryDirectory() as tmp:
        print(json.dumps({"pressure": pressure(current, Path(tmp) / "pressure")}), flush=True)
