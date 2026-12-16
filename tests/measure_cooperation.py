"""Concurrent progress on one logical CPU. Run independently of build load."""
import argparse
from collections import Counter
from ctypes import wintypes
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter_ns, sleep

from check_cooperation import fold_progress, origin, priority, progress_window
from check_paced_regions import GAIN, WAVES, check_gain, check_trace
from check_refactor import digest
from measure_paced_regions import FACTOR, finish_blocks, prior_cases, summarize
from measure_pacing import (BLOCKS, ENTRIES, K, RATE, REPEATS, STEREO, affinity, build, call, child,
                            check_stereo, checked, command, cpu_time, finish, workload)

K.GetPriorityClass.argtypes = (wintypes.HANDLE,)
K.GetPriorityClass.restype = wintypes.DWORD

MODES = {"default": [], "yield1": ["--yield-every", "1"], "yield4": ["--yield-every", "4"],
         "yield16": ["--yield-every", "16"], "thread": ["--lower-priority"], "process": []}
CAPACITIES = (2, BLOCKS)


def design(paired=False):
    # Six positions and six rounds. For each capacity, each option occurs
    # once in every position and follows every other option exactly once.
    rows = []
    names = tuple(MODES)
    for i in range(6):
        for slots in (CAPACITIES if i % 2 == 0 else reversed(CAPACITIES)):
            order = [names[(j+i) % 6] for j in (0, 1, 5, 2, 4, 3)]
            if slots != 2:
                order.reverse()
            rows.append((i+1, slots, order))
    for slots in CAPACITIES:
        orders = [o for _, s, o in rows if s == slots]
        assert all(set(col) == set(names) for col in zip(*orders))
        pairs = Counter((a, b) for o in orders for a, b in zip(o, o[1:]))
        assert pairs == Counter((a, b) for a in names for b in names if a != b)
    if not paired:
        return rows
    # In a replication, run the two capacities back to back under one policy,
    # reversing their order each round. Keep the order balance within each size.
    interleaved = []
    for i, size, order in rows:
        # Both groups have opposite orders. Use the two-slot sequence once.
        if size != 2:
            continue
        for name in order:
            for slots in (CAPACITIES if i % 2 else reversed(CAPACITIES)):
                interleaved.append((i, slots, [name]))
    assert len(interleaved) == 72
    return interleaved


def pair(args, background, mask, mode):
    below = subprocess.BELOW_NORMAL_PRIORITY_CLASS
    normal = subprocess.NORMAL_PRIORITY_CLASS
    flags = below if mode == "process" else 0
    with child([*background, *MODES[mode]], mask, creationflags=flags) as (other, counter):
        group = checked(K.GetPriorityClass(counter))
        assert group == (flags or normal)
        limit = perf_counter_ns()+10_000_000_000
        while cpu_time(counter) < 500_000:
            assert other.poll() is None and perf_counter_ns() < limit
            sleep(.005)
        with child(args, mask) as (main, handle):
            assert checked(K.GetPriorityClass(handle)) == normal
            front, note = finish_blocks(main)
        assert not note
        # The background report is large enough to fill a pipe. Verify actual
        # overlapping work using its commit timestamps, not process liveness.
        back, note = finish(other)
        assert not note
    return front, back, group


def metrics(front, back, mode, slots, raw, image, values, costs, expected, background_cost):
    foreground = json.loads(front)
    active = check_trace(foreground, raw, image, RATE, slots)
    check_gain(foreground, raw, FACTOR)
    assert len(foreground["samples"]) == BLOCKS
    assert "threadPriority" not in foreground and "cooperation" not in foreground
    for row in active:
        i = row["index"]
        assert bytes.fromhex(row["hexLE"]) == values[i] and row["instructions"] == costs[i]
    if slots == BLOCKS:
        assert len(active) == BLOCKS
    bg = json.loads(back)
    check_stereo(bg, expected)
    assert bg["chunks"] == BLOCKS*REPEATS and bg["bytesRead"] == RATE*REPEATS
    assert bg["usage"]["instructions"] == background_cost
    interval = int(mode[5:]) if mode.startswith("yield") else 0
    commits = fold_progress(bg, interval)
    if mode == "thread":
        priority(bg)
        assert bg["threadPriority"]["before"] == 0 and bg["threadPriority"]["during"] == -1
    else:
        assert "threadPriority" not in bg
    freq = foreground["ticksPerSecond"]
    assert freq == bg["usage"]["ticksPerSecond"] == foreground["samples"][-1]["deadline"]
    start = origin(foreground)-origin(bg)
    end = start+freq
    # Count even zero progress. Reject a run only if the background workload
    # did not span the full scheduled window in the same clock domain.
    assert commits[0]+1 < start and commits[-1]-1 > end, (commits[0], start, end, commits[-1])
    window = progress_window(start, end, commits)
    return dict(lost=foreground["lost"], late=foreground["late"],
                onTime=BLOCKS-foreground["lost"]-foreground["late"],
                lateAtTake=sum(r["taken"] > r["deadline"] for r in active),
                maxResponseTicks=max(r["done"]-r["release"] for r in active),
                longestMissingOrLate=summarize(foreground)["longestMissingOrLate"],
                foregroundInstructions=foreground["instructions"],
                ticksPerSecond=freq, highResolution=foreground["highResolution"],
                window=window, backgroundTicks=bg["progress"]["elapsedTicks"],
                collections=bg["usage"]["collections"], cooperation=bg.get("cooperation"),
                priority=bg.get("threadPriority"))


def prepare(exe, previous, home):
    raw, data, load, _, expected = workload(home)
    image, old = home/"gain.obc", home/"prior.obc"
    for compiler, path in ((exe, image), (previous, old)):
        call(compiler, "build", WAVES, path, "--require-region", GAIN)
    assert image.read_bytes() == old.read_bytes()
    values, costs = prior_cases(previous, old, raw)
    background = build(exe, STEREO, home/"stats.obc")
    prior = build(previous, STEREO, home/"prior-stats.obc")
    assert background.read_bytes() == prior.read_bytes()
    before = json.loads(call(*command(previous, prior, ENTRIES, load), "--require-ok", "--usage").stdout)
    check_stereo(before, expected)
    background_cost = before["usage"]["instructions"]
    control = [*command(exe, background, ENTRIES, load), "--require-ok", "--trace-progress"]
    args = [exe, "run-blocks", image, GAIN, "--trace-progress", "--expect", digest(image),
            "--read-file", data, "--arg", str(FACTOR), "--pace-bytes", str(RATE)]
    info = dict(format="omnis-cooperation/1", current=digest(exe), previous=digest(previous),
                source=digest(WAVES), image=digest(image), inputSha256=digest(data),
                backgroundImage=digest(background), backgroundInputSha256=digest(load),
                blocks=BLOCKS, rate=RATE, factor=FACTOR, foregroundInstructions=sum(costs),
                backgroundBlocks=BLOCKS*REPEATS, backgroundInstructions=background_cost,
                trials=[])
    return info, args, control, (raw, image, values, costs, expected, background_cost)


def measure(exe, previous, home, traces, paired=False):
    report, base, background, checks = prepare(exe, previous, home)
    allowed = affinity(K.GetCurrentProcess())
    mask = allowed & -allowed
    report["availableLogicalProcessors"] = allowed.bit_count()
    if paired:
        report["capacityOrder"] = "paired"
    for round_id, slots, order in design(paired):
        for mode in order:
            name = f"{round_id}-{slots}-{mode}"
            front, back, group = pair([*base, "--slots", str(slots)], background, mask, mode)
            record = metrics(front, back, mode, slots, *checks)
            if traces:
                for key, data in (("foreground", front), ("background", back)):
                    with (traces/(name+"-"+key+".json")).open("xb") as f:
                        f.write(data)
            report["trials"].append(dict(name=name, round=round_id, slots=slots, mode=mode,
                                         backgroundClass=group, foregroundSha256=sha256(front).hexdigest(),
                                         backgroundSha256=sha256(back).hexdigest(), **record))
            print(name, "on time", record["onTime"], "lost", record["lost"],
                  "background", record["window"]["completed"], flush=True)
    assert len(report["trials"]) == 72 and affinity(K.GetCurrentProcess()) == allowed
    return report


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", required=True, type=Path)
    cli.add_argument("--previous", required=True, type=Path)
    cli.add_argument("--out", required=True, type=Path)
    cli.add_argument("--traces", type=Path)
    cli.add_argument("--paired", action="store_true", help="같은 방식의 두 보관함 크기를 바로 이어서 비교")
    options = cli.parse_args()
    if options.out.exists():
        cli.error("새 보고서 경로를 지정하세요.")
    if options.traces:
        options.traces.mkdir()
    with TemporaryDirectory() as folder:
        report = measure(options.exe.resolve(strict=True), options.previous.resolve(strict=True),
                         Path(folder), options.traces, options.paired)
    with options.out.open("xb") as f:
        f.write((json.dumps(report, ensure_ascii=False, indent=2)+"\n").encode())
