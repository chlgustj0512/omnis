"""Balanced local timings. No audio device, network, frame scheduler or rendering."""
import argparse
from itertools import permutations
import json
from math import ceil
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from check_refactor import ROOT, Suite, digest, run
from check_usage import SOURCE, INLINE, TYPED, AUDIO, WORLD, command, expected
from refactor import COUNTERS


def study(t):
    original = t.home/"측정.ons"
    run(t.exe, "pack", original, SOURCE)
    cases = ["--case", *AUDIO, "--case", *WORLD]
    programs = {"original": original}
    for key, change in (("inline", INLINE), ("value", TYPED)):
        dest, report = t.edit(key, original, *change, *cases, "--usage")
        expected(report["results"])
        programs[key] = dest/original.name
    images = {}
    for name, program in programs.items():
        path = program.with_suffix(".obc")
        run(t.exe, "build", program, path)
        images[name] = path
    order = list(permutations(programs))*2
    inputs = [AUDIO, WORLD]
    repeat = 10
    args = command(inputs*(repeat+1))
    frequency, reference = None, None
    data = {name: {case[0]: [] for case in inputs} for name in programs}
    for trial in order:
        for name in trial:
            path = images[name]
            output = json.loads(run(t.exe, "run-many", path, "--expect", digest(path), "--usage", *args))
            assert output["imageSha256"] == digest(path)
            if reference is None:
                reference = output["results"][:2]
                expected(reference)
                frequency = output["usage"]["ticksPerSecond"]
            assert output["results"] == reference*(repeat+1)
            assert frequency == output["usage"]["ticksPerSecond"]
            rows = output["usage"]["samples"]
            assert len(rows) == 2*(repeat+1)
            for i, case in enumerate(inputs):
                data[name][case[0]].extend(rows[2+i::2])
    # Illustrative whole-period ceilings, not a target for a single operation.
    periods = {"소리블록": (64, 48000), "위치합": (1, 60)}
    for name, group in data.items():
        for fn, samples in group.items():
            ticks = [s["ticks"] for s in samples]
            assert len(ticks) == repeat*len(order)
            a, b = periods[fn]
            summary = {k: max(s[k] for s in samples) for k in COUNTERS}
            assert all(s[k] == summary[k] for k in COUNTERS for s in samples)
            group[fn] = dict(**summary, medianUs=median(ticks)*1e6/frequency,
                             p99Us=sorted(ticks)[ceil(len(ticks)*0.99)-1]*1e6/frequency,
                             maxUs=max(ticks)*1e6/frequency,
                             overPeriod=sum(x*b > a*frequency for x in ticks), ticks=ticks)
    return dict(format="omnis-period-review/1", runnerSha256=digest(t.exe), sourceSha256=digest(SOURCE),
                imageBytes={k: p.stat().st_size for k, p in images.items()}, order=order,
                ticksPerSecond=frequency, excludedFirstPairsPerProcess=1, retainedPairsPerProcess=repeat,
                periodFractions=periods, samples=data)


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    p = argparse.ArgumentParser()
    p.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    p.add_argument("--out", type=Path, required=True)
    opts = p.parse_args()
    with TemporaryDirectory(prefix="주기 측정 ") as tmp:
        result = study(Suite(Path(tmp), opts.exe.absolute()))
    with opts.out.open("x", encoding="utf8", newline="\n") as f:
        print(json.dumps(result, ensure_ascii=False, indent=2), file=f)
    for name, group in result["samples"].items():
        for fn, row in group.items():
            print(name, fn, {k: v for k, v in row.items() if k != "ticks"})
