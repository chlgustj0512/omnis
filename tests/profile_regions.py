"""Replay the same batches on one image. No device, network or timing SLA."""
import argparse
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from check_regions import PEAK, MOVE, SOURCE, run, digest, measure, command


def inputs(name):
    cases, expected = [], []
    for i in range(32):
        if name == PEAK:
            wave = [((i*53+j*7021) % 65536)-32768 for j in range(64)]
            expected.append(max(map(abs, wave)))
            args = [wave]
        else:
            x = 2**31-3 if i%2 else -2**31+2
            dx = [(j*17+i)%47-23 for j in range(64)]
            args = [x, dx]
            for change in dx:
                x = max(-2**31, min(x+change, 2**31-1))
            expected.append(x)
        cases.append([name, *(json.dumps(a, separators=(",", ":")) for a in args)])
    return command(cases), expected


def compare_blocks(w, exe, image, name, make_inputs=inputs):
    args, expected = make_inputs(name)
    sha = digest(image)
    base = ["--memory-stats", "run-many", image, "--expect", sha, "--usage"]
    counters, reference, trials = {}, None, []
    for pair in range(10):
        both = {}
        for mode in (("plain", "region") if pair%2 == 0 else ("region", "plain")):
            prefix = ["--region"] if mode == "region" else []
            code, out, err, process = measure(w, exe, base+prefix+args)
            assert code == 0, err
            doc, memory = json.loads(out), json.loads(err)
            assert doc["imageSha256"] == sha
            assert [json.loads(r["value"]) for r in doc["results"]] == expected
            report = doc.pop("region", None)
            if prefix:
                assert report["guardedCalls"] == len(expected)
                if isinstance(expected[0], list):
                    assert report["outputItems"] == sum(map(len, expected))
            else:
                assert report is None
            usage = doc.pop("usage")
            rows = usage["samples"]
            assert len(rows) == memory["runsStarted"] == len(expected)
            key = doc, [r["instructions"] for r in rows]
            if reference is None:
                reference = key
            assert key == reference
            if prefix:
                assert all(r["allocations"] == r["allocatedBytes"] == 0 for r in rows)
            else:
                assert all(r["allocations"] > 0 and r["allocatedBytes"] > 0 for r in rows)
            counts = dict(memory=memory, region=report,
                          allocations=sum(r["allocations"] for r in rows),
                          allocatedBytes=sum(r["allocatedBytes"] for r in rows),
                          instructions=sum(key[1]), collections=sum(r["collections"] for r in rows),
                          sampleGcPeakBytes=max(r["gcPeakBytes"] for r in rows))
            assert counters.setdefault(mode, counts) == counts
            both[mode] = dict(process=process, ticksPerSecond=usage["ticksPerSecond"],
                              ticks=sum(r["ticks"] for r in rows))
        trials.append(both)
    summary = {}
    for mode in counters:
        items = [pair[mode] for pair in trials]
        summary[mode] = dict(batchMedianUs=round(median(x["ticks"]*1e6/x["ticksPerSecond"] for x in items), 3),
                             processMedianMs=round(median(x["process"]["ms"] for x in items), 3))
    return dict(entry=name, samples=len(expected), itemsPerSample=64,
                counters=counters, summary=summary, pairs=trials)


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    exe = parser.parse_args().exe.resolve(strict=True)
    with TemporaryDirectory(prefix="구간 비용 ") as folder:
        w = Path(folder)
        image = w/"예제.obc"
        run(exe, "build", SOURCE, image, "--require-region", PEAK, "--require-region", MOVE)
        print(json.dumps(dict(format="omnis-region-study/1", runner=digest(exe),
                              source=digest(SOURCE), image=digest(image),
                              studies=[compare_blocks(w, exe, image, name) for name in (PEAK, MOVE)]),
                         ensure_ascii=False, indent=2))
