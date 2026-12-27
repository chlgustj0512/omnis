"""Periodic input uses the real file reducer. No host-specific latency gate."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory

from check_binary_stream import APPS, ENTRIES, build, unpack_field
from test_fold_file import call, command, GENERIC, SAVED, SIMPLE

RATE = 48000 * 4
EARLY = 512 * 1024
STEREO = APPS / "스테레오.omni"


def pcm(blocks):
    # A different first frame per block. Remaining frames span signed 16-bit boundaries.
    raw = bytearray()
    for i in range(blocks*128):
        left = i*7919 % 65536 - 32768
        right = 32767 - i*6151 % 65536
        if i % 128 == 0:
            left = i//128
        raw.extend(struct.pack("<hh", left, right))
    return bytes(raw)


def expected(raw):
    samples = list(struct.iter_unpack("<hh", raw))
    n = len(samples)
    change = sum((x-a)**2 + (y-b)**2 for (x, y), (a, b) in zip(samples, samples[1:]))
    return dict(프레임수=n, 왼쪽평균제곱=Fraction(sum(x*x for x, _ in samples), n),
                오른쪽평균제곱=Fraction(sum(y*y for _, y in samples), n),
                모노평균제곱=Fraction(sum((x+y)**2 for x, y in samples), 4*n), 변화제곱합=change)


def check_stereo(result, values):
    assert result["phase"] == "finish" and result["root"]["tag"] == "ok"
    fields = result["root"]["payload"]["fields"]
    assert {name: unpack_field(node) for name, node in fields.items()} == values


def check_times(result, size, rate, growth=None):
    p, usage = result["pace"], result["usage"]
    assert p["fileBytes"] == size and p["bytesPerSecond"] == rate
    assert p["blockBytes"] == 512 and p["slots"] == 2 and type(p["highResolution"]) is bool
    rows, freq = p["samples"], usage["ticksPerSecond"]
    assert freq > 0 and len(rows) == result["chunks"]
    assert result["bytesRead"] == min(size, len(rows)*512)
    assert result["bytesRead"] <= p["fetchedBytes"] <= min(size, (len(rows)+2)*512)
    if result["phase"] == "finish":
        assert result["bytesRead"] == size
    assert usage.get("gcGrowthBytes") == growth
    previous = ready = 0
    late = []
    for i, row in enumerate(rows):
        assert row["index"] == i
        assert row["release"] == i*512*freq//rate
        assert row["deadline"] == (i+1)*512*freq//rate > row["release"]
        assert row["release"] <= row["wake"] <= row["read"] <= row["ready"] <= row["start"] <= row["done"]
        assert previous <= row["start"] and ready <= row["wake"]
        assert type(row["blocked"]) is bool
        assert 0 <= row["collectionTicks"] <= row["done"]-row["start"]
        assert row["collections"] or row["collectionTicks"] == 0
        if i >= p["slots"]:
            assert row["read"] >= rows[i-p["slots"]]["start"]
        previous, ready = row["done"], row["ready"]
        late.append(max(0, previous-row["deadline"]))
    assert p["maxLateTicks"] == max(late, default=0)
    assert p["missed"] == sum(delay > 0 for delay in late)
    assert p["blocked"] == sum(row["blocked"] for row in rows)
    assert sum(r["collections"] for r in rows) <= usage["collections"]
    assert sum(r["collectionTicks"] for r in rows) <= usage["collectionTicks"]
    # Input waiting is outside both the callback and the copy measurement.
    assert usage["readTicks"] + usage["stepTicks"] <= sum(r["done"]-r["start"] for r in rows)


def compare(args, data, raw, rate, growth=None):
    data.write_bytes(raw)
    baseline = call(*args)
    flags = ["--pace-bytes", str(rate)]
    if growth:
        flags.extend(["--gc-growth-bytes", str(growth)])
    p = call(*args, *flags)
    assert not p.stderr and not baseline.stderr and data.read_bytes() == raw
    result = json.loads(p.stdout)
    assert {k: v for k, v in result.items() if k not in ("pace", "usage")} == json.loads(baseline.stdout)
    check_times(result, len(raw), rate, growth)
    return result


def stereo(exe, home, data):
    image = build(exe, STEREO, home / "stereo.obc")
    args = command(exe, image, ENTRIES, data)
    for raw in [struct.pack("<hh", -32768, 32767), struct.pack("<hh", 1000, -1000)*129,
                pcm(5) + struct.pack("<hh", 0, -32768), pcm(24)]:
        result = compare(args, data, raw, RATE)
        check_stereo(result, expected(raw))
    for raw in (b"", b"\x00", pcm(1)+bytes(2), pcm(2)+bytes(3)):
        result = compare(args, data, raw, RATE)
        assert result["root"]["tag"] == "err"
        assert result["root"]["payload"]["value"] == ("E_PCM_FRAME" if raw else "E_PCM_EMPTY")
    # Inline results keep 125 blocks below the default collection threshold.
    # Exercise both schedules across a real collection on the longer input.
    def schedules(blocks):
        raw = pcm(blocks)
        values = expected(raw)
        for growth in (None, EARLY):
            result = compare(args, data, raw, 100_000_000, growth)
            check_stereo(result, values)
            collects = blocks == 1000 or growth is not None
            assert (result["usage"]["collections"] > 0) == collects
            assert any(row["collections"] for row in result["pace"]["samples"]) == collects
            if growth is None:
                normal = result["usage"]
            else:
                assert result["usage"]["instructions"] == normal["instructions"]
                assert result["usage"]["gcPeakBytes"] < normal["gcPeakBytes"]
                assert result["usage"]["collections"] > normal["collections"]
        return raw, normal

    schedules(1000)
    raw, normal = schedules(125)
    p = call(exe, "--memory-stats", "--run-memory", "1MiB", *args[1:],
             "--gc-growth-bytes", str(EARLY), "--usage")
    document = json.loads(p.stdout)
    assert "pace" not in document and document["usage"]["gcGrowthBytes"] == EARLY
    assert json.loads(p.stderr)["runLimitBytes"] == 1048576
    check_stereo(document, expected(raw))
    # The previous callback frame is no longer live at the next entry.
    # Validate all 125 chunks, not just a successful exit status.
    p = call(exe, "--run-memory", "8KiB", "--memory-stats", *args[1:], "--pace-bytes", "100000000")
    stats, document = json.loads(p.stderr), json.loads(p.stdout)
    assert stats["split"] and 0 < stats["runPeakBytes"] <= stats["runLimitBytes"] == 8192
    assert document["chunks"] == 125 and document["usage"]["instructions"] == normal["instructions"]
    check_stereo(document, expected(raw))
    check_times(document, len(raw), 100_000_000)
    q = call(exe, "--run-memory", "4KiB", *args[1:], "--pace-bytes", "100000000", code=3)
    assert b"E_RESOURCE" in q.stderr and b"--run-memory" in q.stderr and not q.stdout
    assert data.read_bytes() == raw


def retained(exe, home, data):
    # Check each saved length before counting. A short final block must
    # be observable, even when it does not change the number of blocks.
    source, image = home / "retained.omni", home / "retained.obc"
    source.write_bytes(b"""1 function start
1-1 output list<integer>
1-2 return []
2 function add
2-1 input prev type:list<integer>
2-2 input part type:file.chunk
2-3 output result<list<integer>,text>
2-4 return ok(list.append(prev,file.chunk_length(part)))
3 function done
3-1 input prev type:list<integer>
3-2 output result<integer,text>
3-3 loop mode:each name:size items:prev
3-3-1 if value:size!=512
3-3-1-1 then
3-3-1-1-1 return err("length")
3-3-1-2 else
3-4 return ok(list.length(prev))
""")
    call(exe, "build", source, image)
    args = [exe, "--run-memory", "8KiB", *command(exe, image, GENERIC, data)[1:], "--pace-bytes", "100000000"]
    raw = pcm(125)
    data.write_bytes(raw[:8*512])
    short = call(*args)
    assert not short.stderr and json.loads(short.stdout)["root"]["payload"]["value"] == "8"
    data.write_bytes(raw)
    full = call(exe, "--memory-stats", *args[1:])
    usage, result = json.loads(full.stderr), json.loads(full.stdout)
    assert 0 < usage["runPeakBytes"] <= usage["runLimitBytes"] == 8192
    assert result["phase"] == "finish" and result["chunks"] == 125
    assert result["root"]["tag"] == "ok" and result["root"]["payload"]["value"] == "125"
    check_times(result, len(raw), 100_000_000)
    assert data.read_bytes() == raw
    data.write_bytes(raw[:-1])
    rejected = json.loads(call(*args).stdout)
    assert rejected["chunks"] == 125 and rejected["root"]["tag"] == "err"
    assert rejected["root"]["payload"]["value"] == "length"
    # 2,049 current integer cells alone exceed 8 KiB. A resource failure
    # during append must not publish a successful prefix.
    raw = pcm(2049)
    data.write_bytes(raw)
    failed = call(*args, code=3)
    assert not failed.stdout and b"E_RESOURCE" in failed.stderr and b"--run-memory" in failed.stderr
    assert b"[2-4]" in failed.stderr
    assert data.read_bytes() == raw


# Distinguish missing, duplicated and permuted blocks even if the length and sum agree.
ORDER = SIMPLE.replace("2-4 return ok(prev+file.chunk_length(part))", """2-4 match value:file.chunk_at(part,0)
2-4-1 case pattern:some(n)
2-4-1-1 if value:n!=prev
2-4-1-1-1 then
2-4-1-1-1-1 return err("order")
2-4-1-1-2 else
2-4-1-2 return ok(prev+1)
2-4-2 case pattern:none
2-4-2-1 return err("empty")""").replace("result<text,text>", "result<integer,text>").replace(
    'ok("done")', 'ok(prev)')


def order(exe, home, data):
    src = home / "order.omni"
    src.write_bytes(ORDER.encode())
    blocks = [bytes([i])*512 for i in range(64)]
    for k, parts in enumerate((blocks, blocks[:9]+blocks[10:], blocks[:9]+blocks[8:],
                               blocks[:9]+blocks[9:11][::-1]+blocks[11:])):
        args = command(exe, src, GENERIC, data)
        result = compare(args, data, b"".join(parts), 100_000_000, 4096)
        if k:
            assert result["chunks"] == 10 and result["phase"] == "step"
            assert result["root"]["tag"] == "err" and result["root"]["payload"]["value"] == "order"
        else:
            assert result["root"]["payload"]["value"] == "64"
    src.write_bytes(SAVED.encode())
    saved, image = home / "saved.ons", home / "saved.obc"
    call(exe, "pack", saved, src)
    call(exe, "build", saved, image)
    for program in (src, saved, image):
        result = compare(command(exe, program, GENERIC, data), data, b"".join(reversed(blocks))+b"x",
                         10_000_000, 4096)
        assert result["root"]["payload"]["value"] == "63" and result["usage"]["collections"] > 0


def refusals(exe, home, data):
    src = home/"failure.omni"
    src.write_bytes(SIMPLE.encode())
    raw = bytes(96*512)
    data.write_bytes(raw)
    args = command(exe, src, GENERIC, data)
    for option in ("--pace-bytes", "--gc-growth-bytes"):
        assert option.encode() in call(exe, "--help").stdout
        for flags in ([option], [option, "0"], [option, "-1"], [option, "10K"],
                      [option, "4294967296"], [option, "23", option, "1"]):
            p = call(*args, *flags, code=2)
            assert b"E_ARGUMENT" in p.stderr and not p.stdout
    with data.open("r+b"):
        p = call(*args, "--pace-bytes", str(RATE), code=2)
        assert b"E_FILE_GRANT" in p.stderr and not p.stdout
    # Log storage belongs to preparation and must never be paid for out of the run budget.
    plain = call(exe, "--memory-stats", "--build-memory", "8MiB", *args[1:], "--usage")
    stats = json.loads(plain.stderr)
    p = call(exe, "--memory-stats", "--build-memory", str(stats["buildPeakBytes"]),
             *args[1:], "--pace-bytes", str(RATE), code=3)
    assert b"E_RESOURCE" in p.stderr and not p.stdout
    assert json.loads(p.stderr.splitlines()[-1])["runsStarted"] == 0

    # Stop the producer while it is waiting on a very long interval (512 s),
    # or while it has run ahead. Neither path should wait for another arrival.
    src.write_bytes(SIMPLE.replace("ok(prev+file.chunk_length(part))", 'err("stop")').encode())
    for rate in (1, 100_000_000):
        q = subprocess.run([*args, "--usage", "--pace-bytes", str(rate), "--require-ok"],
                           capture_output=True, timeout=10)
        assert q.returncode == 1 and not q.stderr
        row = json.loads(q.stdout)
        check_times(row, len(raw), rate)
        assert row["chunks"] == 1 and row["phase"] == "step"
        assert row["root"]["payload"]["value"] == "stop"
    # A fatal evaluator error must join the producer too, without partial output.
    src.write_bytes(SIMPLE.replace("prev+file.chunk_length(part)", "prev%0").encode())
    for rate in (1, 100_000_000):
        q = subprocess.run([*args, "--pace-bytes", str(rate)], capture_output=True, timeout=10)
        assert q.returncode and b"E_ZERO_DIVIDE" in q.stderr and not q.stdout, q.stderr
        with data.open("r+b") as f:
            assert f.read() == raw


def main(exe):
    with TemporaryDirectory() as folder:
        home = Path(folder)
        for test in (stereo, retained, order, refusals):
            test(exe, home, home/"주기 입력.raw")
    print("주기 입력 · 스테레오 양쪽과 모노, 조각 누락·중복·순서, 보관값과 메모리 회수, 중단과 예산 확인")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    main(parser.parse_args().exe.resolve(strict=True))
