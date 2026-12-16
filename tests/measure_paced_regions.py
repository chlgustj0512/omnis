"""Compare a timed fixed-width kernel against the same OBC and an independent oracle."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from check_paced_regions import WAVES, GAIN, adjusted, check_gain, check_trace, replay
from check_refactor import digest
from measure_pacing import (BLOCKS, ENTRIES, K, RATE, REPEATS, STEREO, affinity, build,
                            call, command, observe, workload)

FACTOR = -2


def finish_blocks(proc):
    out, err = proc.communicate(timeout=30)
    assert proc.returncode in (0, 1), (proc.returncode, err)
    assert proc.returncode == int(json.loads(out)["lost"] > 0)
    return out, err


def prior_cases(previous, image, raw):
    # Use the previous version's existing guarded API. No start-up time or
    # throughput comparison: the argv size limit requires several launches.
    chunks = [raw[i:i+512] for i in range(0, len(raw), 512)]
    values, costs = [], []
    for start in range(0, len(chunks), 12):
        args = [previous, "run-many", image, "--usage", "--region"]
        for chunk in chunks[start:start+12]:
            data = json.dumps(struct.unpack("<256h", chunk), separators=(",", ":"))
            args.extend(["--case", GAIN, "--arg", data, "--arg", str(FACTOR)])
        record = json.loads(call(*args).stdout)
        values.extend(struct.pack("<256h", *json.loads(row["value"])) for row in record["results"])
        costs.extend(row["instructions"] for row in record["usage"]["samples"])
    assert len(values) == len(costs) == BLOCKS
    assert b"".join(values) == adjusted(raw, FACTOR)
    return values, costs


def summarize(result):
    rows = result["samples"]
    active = [r for r in rows if not r["lost"]]
    late = [r for r in active if r["done"] > r["deadline"]]
    missed = [r["lost"] or r["done"] > r["deadline"] for r in rows]
    length = longest = episodes = 0
    for miss in missed:
        if miss:
            episodes += length == 0
            length += 1
            longest = max(longest, length)
        else:
            length = 0
    assert sum(missed) == result["late"]+result["lost"]
    return dict(ticksPerSecond=result["ticksPerSecond"], highResolution=result["highResolution"],
                lost=result["lost"], late=len(late), onTime=len(rows)-sum(missed),
                lateAtTake=sum(r["taken"] > r["deadline"] for r in late),
                lateAtStart=sum(r["start"] > r["deadline"] for r in late),
                missingOrLateRuns=episodes, trailingMissingOrLate=length, longestMissingOrLate=longest,
                maxResponseTicks=max(r["done"]-r["release"] for r in active),
                maxComputeTicks=max(r["returned"]-r["start"] for r in active),
                instructions=result["instructions"], collections=result["collections"])


def measure(exe, previous, home, traces):
    raw, data, load, _, repeated = workload(home)
    other = build(exe, STEREO, home/"audio.obc")
    background = [*command(exe, other, ENTRIES, load), "--usage", "--require-ok"]
    image, prior = home/"gain.obc", home/"old.obc"
    for compiler, target in ((exe, image), (previous, prior)):
        call(compiler, "build", WAVES, target, "--require-region", GAIN)
    assert image.read_bytes() == prior.read_bytes()
    values, costs = prior_cases(previous, prior, raw)
    plain, rows, _ = replay(exe, image, GAIN, data, "--arg", str(FACTOR))
    check_gain(plain, raw, FACTOR)
    assert [bytes.fromhex(r["hexLE"]) for r in rows] == values
    assert [r["instructions"] for r in rows] == costs

    allowed = affinity(K.GetCurrentProcess())
    first, last = allowed & -allowed, 1 << (allowed.bit_length()-1)
    conditions = ["normal", "alone", "shared"]
    if first != last:
        conditions.append("separate")
    results = dict(format="omnis-paced-regions/1", previous=digest(previous), current=digest(exe),
                   source=digest(WAVES), image=digest(image), inputSha256=digest(data), entry=GAIN,
                   factor=FACTOR, unpacedInstructions=sum(costs), outputSha256=sha256(b"".join(values)).hexdigest(),
                   backgroundImage=digest(other), backgroundRepeats=REPEATS,
                   rate=RATE, blocks=BLOCKS, logicalProcessors=allowed.bit_count(),
                   conditions=conditions, trials=[])
    base = [exe, "--memory-stats", "run-blocks", image, GAIN, "--expect", digest(image),
            "--read-file", data, "--arg", str(FACTOR), "--pace-bytes", str(RATE)]
    for pair in range(4):
        for mode in (conditions if pair in (0, 3) else reversed(conditions)):
            for slots in ((2, 8) if pair % 2 == 0 else (8, 2)):
                mask = allowed if mode == "normal" else first
                load_mask = last if mode == "separate" else first
                load_args = background if mode in ("shared", "separate") else None
                out, err, overlap = observe([*base, "--slots", str(slots)], load_args, mask, load_mask,
                                            repeated, read_main=finish_blocks)
                doc, memory = json.loads(out), json.loads(err)
                active = check_trace(doc, raw, image, RATE, slots)
                check_gain(doc, raw, FACTOR)
                assert memory["runsStarted"] == 1 and memory["split"] is False
                for row in active:
                    i = row["index"]
                    assert bytes.fromhex(row["hexLE"]) == values[i] and row["instructions"] == costs[i]
                name = f"{mode}-{pair+1}-{slots}"
                if traces:
                    (traces/(name+".json")).write_bytes(out)
                stats = summarize(doc)
                results["trials"].append(dict(name=name, mode=mode, pair=pair+1, slots=slots,
                                              traceSha256=sha256(out).hexdigest(), background=overlap,
                                              buildBytes=memory["buildPeakBytes"], runBytes=memory["runPeakBytes"],
                                              **stats))
                print(name, "lost", stats["lost"], "late", stats["late"], flush=True)
    assert len(results["trials"]) == len(conditions)*8 and affinity(K.GetCurrentProcess()) == allowed
    return results


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--previous", type=Path, required=True)
    cli.add_argument("--out", type=Path, required=True)
    cli.add_argument("--traces", type=Path)
    options = cli.parse_args()
    if options.out.exists():
        cli.error("새 보고서 경로를 지정하세요.")
    if options.traces:
        options.traces.mkdir()
    with TemporaryDirectory() as folder:
        report = measure(options.exe.resolve(strict=True), options.previous.resolve(strict=True),
                         Path(folder), options.traces)
    with options.out.open("xb") as f:
        f.write((json.dumps(report, ensure_ascii=False, indent=2)+"\n").encode())
