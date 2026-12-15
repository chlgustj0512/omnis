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


def stress_processes(t, image, answer, pairs=12):
    # Include startup, verification, input planning and output in a separate
    # process measurement. Never mix these with the VM clock or GC counters.
    from windows_memory import measure
    key = digest(image)
    base = ["run-many", image, "--expect", key, "--usage"]
    args = command([["위치합", "32000", "2"]])
    samples = []
    for i in range(pairs):
        for mode in (["value", "unboxed"] if i%2 == 0 else ["unboxed", "value"]):
            flags = ["--unbox-inputs"] if mode == "unboxed" else []
            code, stdout, stderr, sample = measure(t.home, t.exe, base+flags+args)
            assert code == 0 and not stderr
            data = json.loads(stdout)
            assert data["imageSha256"] == key and data["results"] == answer
            row, = data["usage"]["samples"]
            assert row.get("unboxedInputs", 0) == (32000 if flags else 0)
            samples.append(dict(mode=mode, **sample))
    assert digest(image) == key
    return samples


def study(t, unbox=False):
    original = t.home/"측정.ons"
    run(t.exe, "pack", original, SOURCE)
    cases = ["--case", *AUDIO, "--case", *WORLD]
    programs = {"original": original}
    changes = [("value", TYPED)] if unbox else [("inline", INLINE), ("value", TYPED)]
    for key, change in changes:
        dest, report = t.edit(key, original, *change, *cases, "--usage")
        expected(report["results"])
        programs[key] = dest/original.name
    images = {}
    for name, program in programs.items():
        path = program.with_suffix(".obc")
        run(t.exe, "build", program, path)
        images[name] = path
    if unbox:
        # Use the exact same image for both ways to pass a nominal value.
        images["unboxed"] = images["value"]
    order = list(permutations(images))*2
    inputs = [AUDIO, WORLD]
    repeat = 10
    args = command(inputs*(repeat+1))
    frequency, reference = None, None
    data = {name: {case[0]: [] for case in inputs} for name in images}
    for trial in order:
        for name in trial:
            path = images[name]
            flags = ["--unbox-inputs"] if name == "unboxed" else []
            output = json.loads(run(t.exe, "run-many", path, "--expect", digest(path), "--usage", *flags, *args))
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
            keys = list(COUNTERS) + (["unboxedInputs"] if name == "unboxed" else [])
            summary = {k: max(s[k] for s in samples) for k in keys}
            assert all(s[k] == summary[k] for k in keys for s in samples)
            group[fn] = dict(**summary, medianUs=median(ticks)*1e6/frequency,
                             p99Us=sorted(ticks)[ceil(len(ticks)*0.99)-1]*1e6/frequency,
                             maxUs=max(ticks)*1e6/frequency,
                             overPeriod=sum(x*b > a*frequency for x in ticks), ticks=ticks)
    report = dict(format="omnis-period-review/1", runnerSha256=digest(t.exe), sourceSha256=digest(SOURCE),
                  imageBytes={k: p.stat().st_size for k, p in images.items()}, order=order,
                  ticksPerSecond=frequency, excludedFirstPairsPerProcess=1, retainedPairsPerProcess=repeat,
                  periodFractions=periods, samples=data)
    if unbox:
        from check_unbox_inputs import compare
        for case, count in zip(inputs, (64, 1000)):
            x, y = (data[mode][case[0]] for mode in ("value", "unboxed"))
            assert x["instructions"] == y["instructions"] and y["unboxedInputs"] == count
        rows, a, b = compare(t.exe, images["value"], [["위치합", "32000", "2"]])
        assert int(rows[0]["value"]) == sum(i+(i-5)*2 for i in range(32000))
        assert b["samples"][0]["unboxedInputs"] == 32000
        report["stress"] = dict(count=32000, value=rows[0]["value"], standard=a, unboxed=b,
                                processes=stress_processes(t, images["value"], rows))
        report["imageSha256"] = {k: digest(p) for k, p in images.items()}
    return report


def encode_trials(value, depth=0):
    # Keep each process sample on one line and raw clock readings in groups of ten.
    if isinstance(value, dict):
        if all(not isinstance(v, (dict, list, tuple)) for v in value.values()):
            return json.dumps(value, ensure_ascii=False)
        left, right = "{", "}"
        parts = [json.dumps(k, ensure_ascii=False)+": "+encode_trials(v, depth+1) for k, v in value.items()]
    elif isinstance(value, list) and value:
        left, right = "[", "]"
        if all(type(n) is int for n in value):
            parts = [", ".join(map(str, value[i:i+10])) for i in range(0, len(value), 10)]
        else:
            parts = [encode_trials(v, depth+1) for v in value]
    else:
        return json.dumps(value, ensure_ascii=False)
    nl = "\n"+"  "*depth
    return left+nl+"  "+(","+nl+"  ").join(parts)+nl+right


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    p = argparse.ArgumentParser()
    p.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--unbox-inputs", action="store_true")
    opts = p.parse_args()
    trials = []
    for _ in range(3 if opts.unbox_inputs else 1):
        with TemporaryDirectory(prefix="주기 측정 ") as tmp:
            trials.append(study(Suite(Path(tmp), opts.exe.absolute()), opts.unbox_inputs))
    body = encode_trials(trials) if opts.unbox_inputs else json.dumps(trials[0], ensure_ascii=False, indent=2)
    assert json.loads(body) == json.loads(json.dumps(trials if opts.unbox_inputs else trials[0]))
    with opts.out.open("x", encoding="utf8", newline="\n") as f:
        print(body, file=f)
    for trial in trials:
        for name, group in trial["samples"].items():
            for fn, row in group.items():
                print(name, fn, {k: v for k, v in row.items() if k != "ticks"})
