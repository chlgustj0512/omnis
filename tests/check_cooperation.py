"""Voluntary yield is outside VM callbacks, progress means committed chunks."""
import argparse
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from check_pacing import ORDER, check_times
from check_paced_regions import (ACCUMULATE, GAIN, RATE, WAVES, check_gain, check_trace,
                                 pcm, replay)
from test_fold_file import GENERIC, SAVED, SIMPLE, call, command


def cooperation(doc, interval, boundaries):
    if not interval:
        assert "cooperation" not in doc
        return
    summary = doc["cooperation"]
    assert summary["every"] == interval
    assert summary["requests"] == boundaries//interval
    assert 0 <= summary["switches"] <= summary["requests"]
    assert summary["ticks"] >= 0
    if not summary["requests"]:
        assert not summary["ticks"]


def priority(doc):
    status = doc["threadPriority"]
    assert status["before"] == status["after"]
    assert status["during"] == min(-1, status["before"])


def origin(doc):
    text = doc["progress"]["originTicks"]
    assert isinstance(text, str) and text.isascii() and text.isdecimal()
    return int(text)


def fold_progress(doc, interval):
    count = doc["chunks"]
    progress = doc["progress"]
    origin(doc)
    stamps = progress["commitTicks"]
    assert len(stamps) == count - int(doc["phase"] == "step")
    assert all(0 <= t <= progress["elapsedTicks"] for t in stamps)
    assert stamps == sorted(stamps)
    cooperation(doc, interval, max(0, count-1))
    busy = doc["usage"]["readTicks"]+doc["usage"]["stepTicks"]
    assert busy+doc.get("cooperation", {}).get("ticks", 0) <= progress["elapsedTicks"]
    return stamps


def progress_window(first, last, stamps):
    """Exact counter interval [first,last), plus a one-tick uncertainty at each edge."""
    assert first < last and stamps == sorted(stamps)
    completed = [t for t in stamps if first <= t < last]
    least = sum(first+1 < t < last-1 for t in stamps)
    most = sum(first-1 <= t <= last+1 for t in stamps)
    marks = [first, *completed, last]
    return dict(completed=len(completed), lower=least, upper=most,
                maxGapTicks=max(b-a for a, b in zip(marks, marks[1:])))


def fold(exe, home, data):
    source, saved, image = home/"검산.omni", home/"검산.ons", home/"검산.obc"
    source.write_bytes(ORDER.encode())
    call(exe, "pack", saved, source)
    call(exe, "build", saved, image)
    raw = b"".join(bytes([i])*512 for i in range(31))+b"\x1f"
    for program in (source, saved, image):
        args = command(exe, program, GENERIC, data)
        for sample in (b"", raw[:3], raw):
            data.write_bytes(sample)
            original = call(*args).stdout
            assert call(*args, "--yield-every", "1").stdout == original
            assert call(*args, "--lower-priority").stdout == original
            for interval in (0, 1, 4, 31, 2**32-1):
                extra = ["--yield-every", str(interval)] if interval else []
                result = json.loads(call(*args, "--trace-progress", "--lower-priority", *extra).stdout)
                priority(result)
                fold_progress(result, interval)
                assert result["root"]["payload"]["value"] == str(result["chunks"])
                assert {k: v for k, v in result.items() if k not in ("usage", "cooperation", "progress", "threadPriority")} == json.loads(original)
        # A failed callback doesn't commit its input or request another yield.
        data.write_bytes(raw[:5*512]+raw[6*512:])
        p = call(*args, "--yield-every", "1", "--lower-priority", "--trace-progress", "--require-ok", code=1)
        failed = json.loads(p.stdout)
        priority(failed)
        assert not p.stderr and failed["phase"] == "step" and failed["chunks"] == 6
        assert failed["root"]["payload"]["value"] == "order" and len(fold_progress(failed, 1)) == 5
        data.write_bytes(raw)
        assert call(*args).stdout == original

    args = command(exe, source, GENERIC, data)
    source.write_bytes(SAVED.encode())
    data.write_bytes(b"p"+bytes(512*90))
    baseline = json.loads(call(*args, "--usage", "--gc-growth-bytes", "4096").stdout)
    result = json.loads(call(*args, "--gc-growth-bytes", "4096", "--yield-every", "4", "--trace-progress",
                             "--pace-bytes", str(10**8)).stdout)
    assert result["root"] == baseline["root"] and result["root"]["payload"]["value"] == "112"
    assert result["usage"]["collections"] > 0
    check_times(result, data.stat().st_size, 10**8, 4096)
    fold_progress(result, 4)
    # Interrupt a 512-second gap immediately on an error, including with a producer.
    source.write_bytes(SIMPLE.replace("ok(prev+file.chunk_length(part))", 'err("stop")').encode())
    urgent = [*args, "--lower-priority", "--pace-bytes", "1", "--yield-every", "1", "--trace-progress", "--require-ok"]
    p = subprocess.run(urgent, capture_output=True, timeout=10)
    failed = json.loads(p.stdout)
    assert p.returncode == 1 and failed["phase"] == "step" and fold_progress(failed, 1) == []
    source.write_bytes(SIMPLE.replace("prev+file.chunk_length(part)", "prev%0").encode())
    p = subprocess.run(urgent, capture_output=True, timeout=10)
    assert p.returncode and not p.stdout and b"E_ZERO_DIVIDE" in p.stderr

    # The opt-in timeline lives in preparation. An ordinary yield allocates no timeline.
    source.write_bytes(SIMPLE.encode())
    data.write_bytes(bytes(512*256))
    base = [exe, "--memory-stats", "--build-memory", "16MiB", *args[1:]]
    ordinary = call(*base, "--usage")
    schedule = call(*base, "--usage", "--yield-every", "4")
    assert "progress" not in json.loads(schedule.stdout)
    assert json.loads(ordinary.stderr)["runPeakBytes"] == json.loads(schedule.stderr)["runPeakBytes"]
    limit = str(json.loads(ordinary.stderr)["buildPeakBytes"])
    p = call(exe, "--memory-stats", "--build-memory", limit, *args[1:], "--trace-progress", code=3)
    assert not p.stdout and b"E_RESOURCE" in p.stderr and json.loads(p.stderr.splitlines()[-1])["runsStarted"] == 0
    return args


def blocks(exe, fault, home, data):
    image = home/"gain.obc"
    call(exe, "build", WAVES, image)
    args = [exe, "run-blocks", image, GAIN, "--read-file", data, "--arg", "-2"]
    for raw in (b"", pcm(1), pcm(17)):
        data.write_bytes(raw)
        original, _, _ = replay(exe, image, GAIN, data, "--arg", "-2")
        assert all(k not in original for k in ("progress", "cooperation", "threadPriority"))
        for interval in (1, 4, 2**32-1):
            result = json.loads(call(*args, "--trace-progress", "--yield-every", str(interval), "--lower-priority").stdout)
            priority(result)
            rows = check_trace(result, raw, image)
            check_gain(result, raw, -2)
            origin(result)
            cooperation(result, interval, max(0, len(rows)-1))
            assert result["instructions"] == original["instructions"]
            assert [r["hexLE"] for r in rows] == [r["hexLE"] for r in original["samples"]]
    result, rows, _ = replay(exe, image, GAIN, data, "--arg", "-2", "--yield-every", "1",
                             "--trace-progress", rate=RATE)
    check_gain(result, raw, -2)
    origin(result)
    cooperation(result, 1, len(rows)-1)
    if fault:
        # Force losses. Both dropped arrivals and the final committed block
        # must be excluded from the count of hand-off opportunities.
        source, move = home/"이동.omni", home/"이동.obc"
        source.write_bytes(ACCUMULATE.encode())
        call(exe, "build", source, move)
        data.write_bytes(b"".join(struct.pack("<i", k)+bytes(508) for k in range(1, 10)))
        rate = 512*result["ticksPerSecond"]//100
        doc, kept, _ = replay(fault, move, "이동합계", data, "--state", "-10", "--arg", "1",
                              "--yield-every", "2", "--trace-progress", rate=rate, capacity=2)
        assert doc["lost"] == 3 and [r["index"] for r in kept] == [0, 1, 2, 6, 7, 8]
        assert [int(r["value"]) for r in kept] == [-8, -5, -1, -2, 7, 17]
        assert [r["index"] for r in kept if r["reset"]] == [6]
        cooperation(doc, 2, 5)
    return args


def main(exe, fault):
    assert progress_window(10, 20, [8, 9, 10, 11, 12, 18, 19, 20, 21, 22]) == dict(
        completed=5, lower=2, upper=8, maxGapTicks=6)
    assert progress_window(10, 20, [1, 50]) == dict(completed=0, lower=0, upper=0, maxGapTicks=10)
    help_text = call(exe, "--help").stdout
    assert help_text.count(b"--lower-priority") >= 2
    assert help_text.count(b"--yield-every") >= 2 and help_text.count(b"--trace-progress") >= 2
    with TemporaryDirectory() as folder:
        home = Path(folder)
        data = home/"sound.pcm"
        for args in (fold(exe, home, data), blocks(exe, fault, home, data)):
            options = [["--yield-every", v] for v in ("0", "-1", "1.0", "4294967296", "")]
            options.extend([["--yield-every"], ["--yield-every", "1"]*2, ["--trace-progress"]*2, ["--lower-priority"]*2])
            for option in options:
                p = call(*args, *option, code=2)
                assert not p.stdout and b"E_ARGUMENT" in p.stderr
    print("실행 양보 · 우선순위 복원, 순서와 결과, 조각 경계, 실패·중단, 유실 뒤 재시작, 진행 기록과 준비 예산 확인")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--fault-exe", type=Path)
    cli = parser.parse_args()
    main(cli.exe.resolve(strict=True), cli.fault_exe.resolve(strict=True) if cli.fault_exe else None)
