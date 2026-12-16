"""Local Windows observations. Only this process and its children use affinity."""
import argparse
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
from time import perf_counter_ns, sleep

from check_binary_stream import ENTRIES, LIB, LOCK, build
from check_pacing import EARLY, RATE, STEREO, check_stereo, check_times, expected, pcm
from check_refactor import digest
from test_fold_file import call, command


BLOCKS = 375
REPEATS = 20
K = ctypes.WinDLL("kernel32", use_last_error=True)
HANDLE = wintypes.HANDLE
MASK = ctypes.c_size_t
K.GetCurrentProcess.restype = HANDLE
K.GetProcessAffinityMask.argtypes = (HANDLE, ctypes.POINTER(MASK), ctypes.POINTER(MASK))
K.SetProcessAffinityMask.argtypes = (HANDLE, MASK)
K.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
K.OpenProcess.restype = HANDLE
K.CloseHandle.argtypes = (HANDLE,)
K.GetProcessTimes.argtypes = (HANDLE,) + (ctypes.POINTER(ctypes.c_uint64),)*4


def checked(value):
    if not value:
        raise ctypes.WinError(ctypes.get_last_error())
    return value


def affinity(handle):
    result, system = MASK(), MASK()
    checked(K.GetProcessAffinityMask(handle, ctypes.byref(result), ctypes.byref(system)))
    return checked(result.value)


@contextmanager
def use_cpu(selected):
    handle = K.GetCurrentProcess()
    old = affinity(handle)
    # Children inherit the parent's mask. Never select a processor outside it.
    assert selected and selected & old == selected
    if selected != old:
        checked(K.SetProcessAffinityMask(handle, selected))
    try:
        yield
    finally:
        if selected != old:
            checked(K.SetProcessAffinityMask(handle, old))


@contextmanager
def child(args, mask, *, creationflags=0):
    with use_cpu(mask):
        proc = subprocess.Popen(list(map(str, args)), stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                creationflags=creationflags)
    with proc:
        try:
            handle = checked(K.OpenProcess(0x1000, False, proc.pid))  # query only
            try:
                assert affinity(handle) == mask
                yield proc, handle
            finally:
                checked(K.CloseHandle(handle))
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.communicate()


def cpu_time(handle):
    fields = [ctypes.c_uint64() for _ in range(4)]
    checked(K.GetProcessTimes(handle, *(ctypes.byref(n) for n in fields)))
    return fields[2].value + fields[3].value


def finish(proc):
    out, err = proc.communicate(timeout=60)
    assert proc.returncode == 0, (proc.returncode, err)
    return out, err


def observe(args, background, mask, background_mask, repeated, *, read_main=finish):
    if not background:
        with child(args, mask) as (main, _):
            out, err = read_main(main)
            return out, err, None
    with child(background, background_mask) as (other, counter):
        # Check actual CPU work on both sides of the measurement. An idle
        # process with the same affinity would not be a competing workload.
        limit = perf_counter_ns() + 5_000_000_000
        while not cpu_time(counter):
            assert other.poll() is None and perf_counter_ns() < limit
            sleep(.01)
        before = cpu_time(counter)
        with child(args, mask) as (main, _):
            out, err = read_main(main)
        overlap = cpu_time(counter) - before
        assert overlap > 0 and other.poll() is None, "background workload ended early"
        extra, note = finish(other)
        result = json.loads(extra)
        assert not note and result["usage"]["collections"] > 0
        check_stereo(result, repeated)
        return out, err, dict(cpu100ns=overlap, collectionsTotal=result["usage"]["collections"])


def summary(result):
    pace, usage = result["pace"], result["usage"]
    rows = pace["samples"]
    freq = usage["ticksPerSecond"]
    assert len(rows) == BLOCKS and all(r["index"] == i for i, r in enumerate(rows))
    late = [r for r in rows if r["done"] > r["deadline"]]
    wake = sum(r["wake"] > r["deadline"] for r in late)
    supply = sum(r["ready"] > r["deadline"] for r in late)
    queued = sum(r["ready"] <= r["deadline"] < r["start"] for r in late)
    duration = sorted(r["done"]-r["release"] for r in rows)
    service = [r["done"]-r["start"] for r in rows]
    assert sum(r["collections"] for r in rows) == usage["collections"] > 0
    assert sum(r["collectionTicks"] for r in rows) == usage["collectionTicks"]
    return dict(ticksPerSecond=freq, highResolution=pace["highResolution"], blocked=pace["blocked"],
                missed=len(late), maxLateTicks=pace["maxLateTicks"],
                lateAtWake=wake, lateBeforeReady=supply, lateBeforeStart=queued, lateDuringWork=len(late)-supply-queued,
                lateWithCollection=sum(r["collections"] > 0 for r in late),
                blocksWithCollection=sum(r["collections"] > 0 for r in rows),
                collections=usage["collections"], maxCollectionTicks=usage["maxCollectionTicks"],
                collectionTicks=usage["collectionTicks"], instructions=usage["instructions"],
                peakBytes=usage["gcPeakBytes"], totalServiceTicks=sum(service),
                maxServiceTicks=max(service), p99ResponseTicks=duration[ceil(.99*BLOCKS)-1],
                worst=max(rows, key=lambda r: r["done"]-r["release"]))


def reference(exe, image, data, values):
    args = command(exe, image, ENTRIES, data)
    output = json.loads(call(*args, "--require-ok", "--usage").stdout)
    check_stereo(output, values)
    usage = output.pop("usage")
    return output, usage


def workload(home):
    raw = pcm(BLOCKS)
    data = home/"stereo.pcm"
    assert len(raw) == RATE
    data.write_bytes(raw)
    load = home/"background.pcm"
    load.write_bytes(raw*REPEATS)
    values = expected(raw)
    jump = sum((x-y)**2 for x, y in zip(struct.unpack("<hh", raw[:4]), struct.unpack("<hh", raw[-4:])))
    repeated = dict(values, 프레임수=values["프레임수"]*REPEATS,
                    변화제곱합=values["변화제곱합"]*REPEATS + jump*(REPEATS-1))
    return raw, data, load, values, repeated


def measure(exe, previous, home, traces):
    raw, data, load, values, repeated = workload(home)
    image = build(exe, STEREO, home/"audio.obc")
    prior = build(previous, STEREO, home/"before.obc")
    assert image.read_bytes() == prior.read_bytes()
    baseline, old = reference(previous, prior, data, values)
    current, new = reference(exe, image, data, values)
    assert baseline == current
    assert old["instructions"] == new["instructions"] and old["collections"] == new["collections"]
    info = dict(format="omnis-paced-input/1", previous=digest(previous), current=digest(exe),
                source=digest(STEREO), image=digest(image), pcm=digest(data), library=digest(LIB), lock=digest(LOCK),
                rate=RATE, blocks=BLOCKS, logicalProcessors=affinity(K.GetCurrentProcess()).bit_count(),
                backgroundRepeats=REPEATS, expected=baseline, unpacedBefore=old, unpacedCurrent=new,
                trials=[])
    background = [*command(exe, image, ENTRIES, load), "--usage", "--require-ok"]
    main = command(exe, image, ENTRIES, data)
    base = [exe, "--memory-stats", *main[1:], "--require-ok", "--pace-bytes", str(RATE)]
    allowed = affinity(K.GetCurrentProcess())
    first, last = allowed & -allowed, 1 << (allowed.bit_length()-1)
    conditions = ["normal", "single", "shared"]
    if first != last:
        conditions.append("separate")
    info["conditions"] = conditions
    for pair in range(4):
        for mode in (conditions if pair in (0, 3) else reversed(conditions)):
            for growth in ([None, EARLY] if pair % 2 == 0 else [EARLY, None]):
                args = [*base, "--gc-growth-bytes", str(growth)] if growth else base
                mask = allowed if mode == "normal" else first
                load_mask = last if mode == "separate" else first
                other = background if mode in ("shared", "separate") else None
                out, err, overlap = observe(args, other, mask, load_mask, repeated)
                result, memory = json.loads(out), json.loads(err)
                check_times(result, len(raw), RATE, growth)
                assert {k: v for k, v in result.items() if k not in ("pace", "usage")} == baseline
                record = summary(result)
                assert memory["runsStarted"] == 1 and memory["split"] is False
                assert record["instructions"] == old["instructions"]
                name = f"{mode}-{pair+1}-{'early' if growth else 'default'}"
                if traces:
                    (traces/(name+".json")).write_bytes(out)
                info["trials"].append(dict(name=name, mode=mode, pair=pair+1, growth=growth,
                                           traceSha256=sha256(out).hexdigest(), background=overlap,
                                           buildBytes=memory["buildPeakBytes"], runBytes=memory["runPeakBytes"], **record))
                print(name, "missed", record["missed"], "blocked", record["blocked"], flush=True)
    assert len(info["trials"]) == len(conditions)*8 and all(t["buildBytes"] > 0 for t in info["trials"])
    assert affinity(K.GetCurrentProcess()) == allowed
    return info


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--previous", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--traces", type=Path)
    args = parser.parse_args()
    if args.out.exists():
        parser.error("새 보고서 경로를 지정하세요.")
    if args.traces:
        args.traces.mkdir()
    with TemporaryDirectory() as folder:
        results = measure(args.exe.resolve(strict=True), args.previous.resolve(strict=True),
                          Path(folder), args.traces)
    with args.out.open("xb") as out:
        out.write((json.dumps(results, ensure_ascii=False, indent=2)+"\n").encode())
