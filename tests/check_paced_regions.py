"""Independent ideal-arrival replay, exact output and region checks."""
import argparse
from collections import deque
from hashlib import sha256
from itertools import product
import json
import os
from pathlib import Path
from random import Random
import struct
import subprocess
from tempfile import TemporaryDirectory

from check_refactor import digest
from check_regions import MOVE, PEAK, SOURCE
from check_pacing import RATE, pcm
from test_fold_file import call

WAVES = SOURCE.with_name("결과목록.omni")
GAIN = "파형조절"


def check_trace(result, raw, image, rate=0, capacity=0, state=False):
    assert result["format"] == "omnis-blocks/1"
    assert result["imageSha256"] == digest(image)
    assert result["inputSha256"] == sha256(raw).hexdigest()
    assert result["fileBytes"] == len(raw) and result["bytesPerSecond"] == rate
    assert result["slots"] == capacity and result["stateful"] is state
    assert result["blockBytes"] == 512 and result["collections"] == 0
    assert result["region"]["eligible"] and result["region"]["frameBytes"] > 0
    freq, rows = result["ticksPerSecond"], result["samples"]
    assert freq > 0 and len(rows) == result["blocks"] == (len(raw)+511)//512
    width = abs(result["inputBits"])//8
    assert width in (1, 2, 4, 8)
    active = []
    for i, row in enumerate(rows):
        assert row["index"] == i and row["items"] == min(len(raw)-512*i, 512)//width
        if rate:
            assert row["release"] == i*512*freq//rate
            assert row["deadline"] == (i+1)*512*freq//rate > row["release"]
        else:
            assert "release" not in row and "deadline" not in row and not row["lost"]
        if row["lost"]:
            assert set(row) == {"index", "items", "release", "deadline", "lost"}
        else:
            active.append(row)
    # Replay independently in release order: a take *earlier* than the next
    # arrival frees space, a take at the same instant does not.
    waiting = deque()
    lost = []
    for row in rows:
        while waiting and (not rate or waiting[0]["taken"] < row["release"]):
            waiting.popleft()
        if rate and len(waiting) == capacity:
            assert row["lost"]
            lost.append(row["index"])
        else:
            assert not row["lost"]
            waiting.append(row)
    previous = late = resets = 0
    ends = [0]*result.get("workers", 1)
    for row in active:
        lane = row["index"] % len(ends)
        assert ends[lane] <= row["taken"] <= row["start"] <= row["returned"] <= row["done"]
        if rate:
            assert row["taken"] >= row["release"]
            late += row["done"] > row["deadline"]
        assert row["reset"] is (state and previous != row["index"])
        assert row["instructions"] > 0
        assert ("hexLE" in row) == result["listResult"] == ("value" not in row)
        resets += row["reset"]
        previous, ends[lane] = row["index"]+1, row["done"]
    assert result["stateResets"] == resets and result["late"] == late
    assert result["processed"] == result["region"]["guardedCalls"] == len(active)
    assert result["instructions"] == sum(r["instructions"] for r in active)
    assert result["lost"] == len(lost) and result["complete"] is (not lost)
    return active


def replay(exe, image, entry, file, *params, rate=0, capacity=0):
    args = [exe, "--memory-stats", "run-blocks", image, entry, "--read-file", file,
            "--expect", digest(image), *params]
    if rate:
        args.extend(["--pace-bytes", str(rate)])
        if capacity:
            args.extend(["--slots", str(capacity)])
        else:
            capacity = 2
    p = subprocess.run(args, capture_output=True, timeout=15)
    assert p.returncode in (0, 1), (p.returncode, p.stderr)
    result, stats = json.loads(p.stdout), json.loads(p.stderr)
    assert ("workers" in result) == ("--workers" in params)
    assert result["region"]["entry"] == entry
    assert p.returncode == int(result["lost"] > 0)
    assert stats["runsStarted"] == 1
    rows = check_trace(result, file.read_bytes(), image, rate, capacity, "--state" in params)
    return result, rows, stats


def adjusted(data, gain):
    return b"".join(struct.pack("<h", min(32767, max(-32768, x*gain))) for x, in struct.iter_unpack("<h", data))


def check_gain(result, raw, gain):
    assert result["inputBits"] == result["outputBits"] == -16 and result["listResult"]
    for row in result["samples"]:
        if not row["lost"]:
            index = row["index"]*512
            assert row["hexLE"] == adjusted(raw[index:index+512], gain).hex()


def loudness(exe, wave, file):
    for raw in (b"", struct.pack("<hhh", -32768, 32767, -1), pcm(4)+bytes(512)+b"\x00\x80", pcm(32)):
        file.write_bytes(raw)
        for rate, cap in [(0, 0), (RATE, 0), (2**32-1, 1)]:
            result, active, _ = replay(exe, wave, GAIN, file, "--arg", "-2", rate=rate, capacity=cap)
            check_gain(result, raw, -2)
            if raw:
                assert active[0]["index"] == 0
        _, active, _ = replay(exe, wave, "유효표본", file)
        for row in active:
            start = row["index"]*512
            values = struct.iter_unpack("<h", raw[start:start+512])
            assert bytes.fromhex(row["hexLE"]) == b"".join(struct.pack("<h", v) for v, in values if v)
    assert file.read_bytes() == raw


def parallel(exe, fault, home, image, wave, file):
    raw = pcm(16)+bytes(512)+struct.pack("<hhh", -32768, 32767, 1)
    file.write_bytes(raw)
    peaks = [max(abs(v) for v, in struct.iter_unpack("<h", raw[i:i+512]))
             for i in range(0, len(raw), 512)]
    limits = []
    for n in (1, 2, 4, 16):
        flags = ["--workers", str(n)]
        doc, rows, memory = replay(exe, image, PEAK, file, *flags)
        assert doc["workers"] == n and [int(r["value"]) for r in rows] == peaks
        limits.append(memory["runPeakBytes"])
        doc, _, _ = replay(exe, wave, GAIN, file, "--arg", "-2", *flags)
        check_gain(doc, raw, -2)
        _, rows, _ = replay(exe, wave, "유효표본", file, *flags)
        for row in rows:
            start = row["index"]*512
            values = struct.iter_unpack("<h", raw[start:start+512])
            assert bytes.fromhex(row["hexLE"]) == b"".join(struct.pack("<h", v) for v, in values if v)
    assert all(a < b for a, b in zip(limits, limits[1:]))
    args = ["run-blocks", image, PEAK, "--read-file", file, "--workers", "2"]
    call(exe, "--run-memory", str(limits[1]), *args)
    p = call(exe, "--run-memory", str(limits[1]-1), *args, code=3)
    assert not p.stdout and b"--run-memory" in p.stderr
    assert file.read_bytes() == raw
    if fault:
        file.write_bytes(raw+b"\x00\x00")  # Whole 16-bit and 32-bit inputs reach the injected guard.
        for obc, entry, extra in [(image, PEAK, []), (image, MOVE, ["--arg", "1"]), (wave, GAIN, ["--arg", "1"])]:
            p = call(fault, "run-blocks", obc, entry, "--read-file", file, "--workers", "2", *extra, code=2)
            assert b"E_REGION_GUARD" in p.stderr and not p.stdout
    for size, workers in [(0, 1), (2, 1), (514, 2)]:
        file.write_bytes(raw[:size])
        doc, rows, _ = replay(exe, image, PEAK, file, "--workers", "16")
        assert doc["workers"] == workers and len(rows) == (size+511)//512

    # A slow step-limit failure and a fast negative count must be reported
    # in input order. Neither order may publish even the valid first row.
    source, broken = home/"limits.omni", home/"limits.obc"
    source.write_bytes(b"""1 function delta
1-1 input xs type:list<signed<32>>
1-2 output signed<32>
1-3 var y type:signed<32> value:0
1-4 loop mode:each items:xs name:x
1-4-1 loop mode:times count:integer.widen(x)
1-4-1-1 set target:y value:x
1-5 return y
""")
    call(exe, "build", source, broken)
    args = ["run-blocks", broken, "delta", "--read-file", file]
    for a, b, status, expected in [(2**31-1, -1, 3, b":7 [1-4-1-1] E_RESOURCE"),
                                    (-1, 2**31-1, 2, b":6 [1-4-1] E_DOMAIN")]:
        file.write_bytes(b"".join(struct.pack("<i", v)+bytes(508) for v in (0, a, b)))
        serial = call(exe, *args, code=status)
        concurrent = call(exe, *args, "--workers", "2", code=status)
        assert not serial.stdout and not concurrent.stdout
        assert expected in serial.stderr and concurrent.stderr == serial.stderr


def scalar(exe, image, file):
    raw = pcm(12)+struct.pack("<hh", -32768, 32767)
    file.write_bytes(raw)
    cases = []
    for i in range(0, len(raw), 512):
        values = [v for v, in struct.iter_unpack("<h", raw[i:i+512])]
        cases.extend(["--case", PEAK, "--arg", json.dumps(values)])
    batch = json.loads(call(exe, "run-many", image, "--usage", "--region", *cases).stdout)
    _, active, memory = replay(exe, image, PEAK, file)
    assert [r["value"] for r in active] == [r["value"] for r in batch["results"]]
    assert [r["instructions"] for r in active] == [r["instructions"] for r in batch["usage"]["samples"]]
    for row in active:
        start = row["index"]*512
        assert int(row["value"]) == max(abs(v) for v, in struct.iter_unpack("<h", raw[start:start+512]))
    # The queue and region are charged to execution even when paid for before entry.
    limit = memory["runPeakBytes"]
    args = ["run-blocks", image, PEAK, "--read-file", file]
    call(exe, "--run-memory", str(limit), *args)
    p = call(exe, "--run-memory", str(limit-1), *args, code=3)
    assert not p.stdout and b"--run-memory" in p.stderr
    p = call(exe, "--memory-stats", "--build-memory", "1KiB", *args, code=3)
    assert not p.stdout and b"--build-memory" in p.stderr and json.loads(p.stderr.splitlines()[-1])["runsStarted"] == 0
    file.write_bytes(bytes(512))
    _, _, small = replay(exe, image, PEAK, file)
    assert small["runPeakBytes"] == limit and small["buildPeakBytes"] < memory["buildPeakBytes"]
    changes = [2**31-1, 10, -7, -2**31]*98+[28]
    file.write_bytes(struct.pack(f"<{len(changes)}i", *changes))
    for flag in ("--arg", "--state"):
        result, active, _ = replay(exe, image, MOVE, file, flag, "100")
        assert result["inputBits"] == result["outputBits"] == -32
        value = 100
        for row in active:
            if flag == "--arg":
                value = 100
            start = row["index"]*128
            for v in changes[start:start+128]:
                value = min(2**31-1, max(-2**31, value+v))
            assert int(row["value"]) == value


def widths(exe, home, file):
    source, image = home/"width.omni", home/"width.obc"
    program = ""
    samples = []
    for signed in (True, False):
        for width in (8, 16, 32, 64):
            t = ("부호정수" if signed else "무부호정수")+f"<{width}>"
            n = len(samples)+1
            program += f"""{n} 함수 끝{n}
{n}-1 입력 값들 종류:목록<{t}>
{n}-2 출력 {t}
{n}-3 변수 답 종류:{t} 값:0
{n}-4 반복 방식:각각 모음:값들 이름:항목
{n}-4-1 바꾸기 대상:답 값:항목
{n}-5 반환 답
"""
            samples.append((f"끝{n}", width, signed))
    source.write_bytes(program.encode())
    call(exe, "build", source, image)
    for entry, width, signed in samples:
        size = width//8
        values = [0, 1, 2**(width-1)-1, 2**(width-1), 2**width-1]
        raw = b"".join(v.to_bytes(size, "little")*(512//size) for v in values)+b"\xff"*size
        file.write_bytes(raw)
        result, rows, _ = replay(exe, image, entry, file)
        assert result["inputBits"] == result["outputBits"] == (-width if signed else width)
        assert [int(row["value"]) for row in rows] == [
            int.from_bytes(raw[i:i+size], "little", signed=signed) for i in range(0, len(raw), 512)]


def conversions(exe, home, file):
    # Include widening, narrowing, sign changes, a three-byte output cell
    # and the shortest legal final input. No implicit conversions.
    gen = Random(112398)
    source, image = home/"convert.omni", home/"convert.obc"
    kinds = list(product((True, False), (8, 16, 32, 64), (True, False), (8, 16, 24, 32, 64)))
    body = []
    for n, (signed, width, out_signed, out_width) in enumerate(kinds, 1):
        t = ("부호정수" if signed else "무부호정수")+f"<{width}>"
        out = ("부호정수" if out_signed else "무부호정수")+f"<{out_width}>"
        body.append(f"""{n} 함수 변경{n}
{n}-1 입력 원본 종류:목록<{t}>
{n}-2 출력 목록<{out}>
{n}-3 변수 사본 종류:목록<{out}> 값:[]
{n}-4 반복 방식:각각 모음:원본 이름:항목
{n}-4-1 상수 다음값 값:{out}.포화(항목)
{n}-4-2 바꾸기 대상:사본 값:목록.추가(사본,다음값)
{n}-5 반환 사본
""")
    source.write_bytes("".join(body).encode())
    call(exe, "build", source, image)
    for n, (signed, width, out_signed, out_width) in enumerate(kinds, 1):
        step = width//8
        raw = gen.randbytes(512*3+step)
        file.write_bytes(raw)
        doc, rows, _ = replay(exe, image, f"변경{n}", file)
        assert doc["outputBits"] == (-out_width if out_signed else out_width)
        lo = -(1 << (out_width-1)) if out_signed else 0
        hi = (1 << (out_width-int(out_signed)))-1
        for row in rows:
            start = row["index"]*512
            expected = bytearray()
            for i in range(start, min(start+512, len(raw)), step):
                value = int.from_bytes(raw[i:i+step], "little", signed=signed)
                expected.extend(min(hi, max(lo, value)).to_bytes(out_width//8, "little", signed=out_signed))
            assert row["hexLE"] == expected.hex()


# The special clock is only installed in region-faults.exe. Its ordinary
# one/two-argument guard faults are tested separately from this three-arg kernel.
ACCUMULATE = """1 함수 이동합계
1-1 입력 시작값 종류:부호정수<32>
1-2 입력 위치변경 종류:목록<부호정수<32>>
1-3 입력 보정값 종류:부호정수<32>
1-4 출력 부호정수<32>
1-5 변수 합계 종류:부호정수<32> 값:시작값
1-6 반복 방식:각각 모음:위치변경 이름:거리
1-6-1 바꾸기 대상:합계 값:부호정수<32>.포화더하기(합계,거리)
1-7 반환 부호정수<32>.포화더하기(합계,보정값)
"""


def interruption(exe, fault, home, image, wave, file):
    source, accum = home/"상태.omni", home/"상태.obc"
    source.write_bytes(ACCUMULATE.encode())
    call(exe, "build", source, accum)
    args = ["--state", "-10", "--arg", "1"]
    raw = b"".join(struct.pack("<i", k)+bytes(508) for k in range(1, 10))
    file.write_bytes(raw)
    normal, rows, _ = replay(exe, accum, "이동합계", file, *args)
    assert [int(r["value"]) for r in rows] == [-10+i*(i+3)//2 for i in range(1, 10)]
    if not fault:
        return
    args2 = [fault, "run-blocks", accum, "이동합계", "--read-file", file, "--arg", "-10", "--arg", "1", "--workers"]
    for flag, count in [("OMNIS_TEST_BLOCK_PAIR", "2"), ("OMNIS_TEST_PARTIAL_START", "3")]:
        p = subprocess.run([*args2, count], capture_output=True, timeout=15, env={**os.environ, flag: "1"})
        if count == "2":
            assert not p.returncode and p.stderr.splitlines() == [b"paired"], p.stderr
            assert [int(r["value"]) for r in json.loads(p.stdout)["samples"]] == list(range(-8, 1))
        else:
            assert p.returncode == 3 and not p.stdout and b"E_RESOURCE" in p.stderr and b"--workers" in p.stderr
    for entry in (GAIN, "이동경로"):
        p = call(fault, "run-blocks", wave, entry, "--read-file", file, "--arg", "2", code=2)
        assert not p.stdout and b"E_REGION_GUARD" in p.stderr
    for entry, extra in [(PEAK, []), (MOVE, ["--state", "0"])]:
        p = call(fault, "run-blocks", image, entry, "--read-file", file, *extra, code=2)
        assert not p.stdout and b"E_REGION_GUARD" in p.stderr
    # Releases at 0,100,...,500. The first dequeue is at 0, the second
    # at 500, so the arrival at 500 competes with the still-full queue.
    rate = 512*normal["ticksPerSecond"]//100
    for length in (5, 9):
        file.write_bytes(raw[:length*512])
        for cap in (1, 2, 4, 5, 9):
            doc, rows, _ = replay(fault, accum, "이동합계", file, *args, rate=rate, capacity=cap)
            indices = [i for i in range(length) if i <= cap or i > 5]
            assert [r["index"] for r in rows] == indices
            assert doc["lost"] == length-len(indices) and rows[0]["done"] == 500
            assert doc["late"] == min(4, cap+1)
            value = -10
            for r in rows:
                i = r["index"]
                if i == 6 and cap < 5:
                    value = -10
                value += i+2
                assert int(r["value"]) == value
            assert doc["stateResets"] == int(length == 9 and cap < 5)


def variable_load(exe, image, wave, file):
    # The seed fixes values and capacities, never the timing outcome.
    gen = Random(12017)
    for k in range(96):
        raw = gen.randbytes(gen.randrange(1, 10240)*4)
        file.write_bytes(raw)
        cap = gen.choice((1, 2, 3, 5, 13, 32, 2**32-1))
        rate = gen.choice((10**6, 10**7, 10**8, 10**9, 2**32-1))
        if k % 2:
            seed = gen.randrange(-2**31, 2**31)
            _, active, _ = replay(exe, image, MOVE, file, "--state", str(seed), rate=rate, capacity=cap)
            total = seed
            for row in active:
                if row["reset"]:
                    total = seed
                start = row["index"]*512
                for value, in struct.iter_unpack("<i", raw[start:start+512]):
                    total = min(2**31-1, max(-2**31, total+value))
                assert int(row["value"]) == total
        else:
            gain = gen.randrange(-2**15, 2**15)
            result, _, _ = replay(exe, wave, GAIN, file, "--arg", str(gain), rate=rate, capacity=cap)
            check_gain(result, raw, gain)


def errors(exe, home, image, wave, file):
    file.write_bytes(bytes(513))
    args = ["run-blocks", image, PEAK, "--read-file", file]
    bad = [
        (args, "E_BLOCK_SIZE"), (args+["--expect", "0"*64], "E_EXPECT"),
        (args+["--state", "3"], "E_ARGUMENT"), (args+["--read-file", file], "E_ARGUMENT"),
        (args+["--slots", "2"], "E_ARGUMENT"), (args+["--unexpected", "4"], "E_ARGUMENT"),
        (["run-blocks", image, MOVE, "--read-file", file], "E_ARGUMENT"),
        (["run-blocks", wave, GAIN, "--read-file", file, "--state", "1"], "E_BLOCK_STATE"),
        (["run-blocks", wave, GAIN, "--read-file", file, "--arg", "32768"], "E_RANGE"),
        (["run-blocks", image, PEAK, "--read-file", home/"missing"], "E_FILE_GRANT"),
    ]
    for v in ("0", "-1", "1.5", "4294967296"):
        bad.append((args+["--pace-bytes", v], "E_ARGUMENT"))
        bad.append((args+["--pace-bytes", "10000", "--slots", v], "E_ARGUMENT"))
    for v in ("0", "17", "-1", "1.5", "4294967296"):
        bad.append((args+["--workers", v], "E_ARGUMENT"))
    for flags in (["--workers", "2"], ["--slots", "1"], ["--pace-bytes", "512"],
                  ["--lower-priority"], ["--yield-every", "1"], ["--state", "0"]):
        bad.append((["run-blocks", image, MOVE, "--read-file", home/"missing", "--workers", "2", *flags], "E_ARGUMENT"))
    for command, error in bad:
        p = call(exe, *command, code=2)
        assert error.encode() in p.stderr and not p.stdout, p.stderr
    with file.open("r+b"):
        assert b"E_FILE_GRANT" in call(exe, *args, code=2).stderr
    broken = home/"broken.obc"
    broken.write_bytes(image.read_bytes()[:-1])
    p = call(exe, "run-blocks", broken, PEAK, "--read-file", file, code=2)
    assert not p.stdout and b"E_OBC" in p.stderr
    # The incompatible entry is refused before opening an input.
    q = call(exe, "run-blocks", image, "진폭", "--arg", "1", "--read-file", home/"missing", code=2)
    assert b"E_BLOCK_TYPE" in q.stderr and not q.stdout
    source, image = home/"blocked.omni", home/"blocked.obc"
    source.write_bytes(ACCUMULATE.replace("1-7 반환", "1-7 상수 새값 값:1+2\n1-8 반환").encode())
    call(exe, "build", source, image)
    p = call(exe, "run-blocks", image, "이동합계", "--read-file", home/"missing",
             "--arg", "0", "--arg", "0", code=2)
    assert b"E_REGION" in p.stderr and not p.stdout, p.stderr


def main(exe, fault):
    with TemporaryDirectory() as folder:
        home = Path(folder)
        image, wave, file = home/"base.obc", home/"waves.obc", home/"주기 입력.raw"
        call(exe, "build", SOURCE, image, "--require-region", PEAK, "--require-region", MOVE)
        call(exe, "build", WAVES, wave, "--require-region", GAIN)
        assert b"run-blocks" in call(exe, "--help").stdout
        loudness(exe, wave, file)
        scalar(exe, image, file)
        parallel(exe, fault, home, image, wave, file)
        widths(exe, home, file)
        conversions(exe, home, file)
        interruption(exe, fault, home, image, wave, file)
        variable_load(exe, image, wave, file)
        errors(exe, home, image, wave, file)
    print("주기 계산 · 부호와 폭 8종, 변환 80종, 입력 96건, 결과 목록과 상태, 누락·기한·회복, 병렬 조각·오류 순서·예약 예산 확인")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--fault-exe", type=Path)
    cli = parser.parse_args()
    main(cli.exe.resolve(strict=True), cli.fault_exe.resolve(strict=True) if cli.fault_exe else None)
