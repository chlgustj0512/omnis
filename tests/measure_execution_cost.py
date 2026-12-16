"""Paired observations, never a machine-specific speed requirement."""
import argparse
from fractions import Fraction
from itertools import permutations
import json
import struct
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from check_binary_stream import APPS, ENTRIES, LIB, LOCK, audio, build, check_case
from check_execution_cost import arithmetic, checked_usage, stereo
from check_refactor import digest
from test_channels import fn
from test_fold_file import call, command

FLAGS = ["--memory-stats", "--run-memory", "1MiB"]
ROUNDS = 6


def elapsed(*args):
    begin = perf_counter_ns()
    result = call(*args)
    return result, perf_counter_ns() - begin


def integer_loop(exe, previous, home):
    src = home / "loop.omni"
    source = fn(1, "main", [], "integer", [
        "var x type:integer value:1",
        "loop mode:times count:50000\n@-1 set target:x value:(x*31+7)%65521",
        "return x"])
    src.write_bytes(source.encode())
    expected = 1
    for _ in range(50000):
        expected = (expected * 31 + 7) % 65521
    path, other = home / "int.obc", home / "int-prev.obc"
    call(exe, "build", src, path)
    call(previous, "build", src, other)
    assert digest(path) == digest(other)
    flags = ["run-many", path, "--expect", digest(path), "--usage", "--case", "main"]
    result = {"image": digest(path), "answer": expected}
    variants = {"before": previous, "current": exe}
    for key in variants:
        result[key] = {"callbackNs": [], "processNs": []}
    first = None
    for i in range(ROUNDS + 1):
        for name in (list(variants) if i % 2 else reversed(variants)):
            p, wall = elapsed(variants[name], *flags)
            row = json.loads(p.stdout)
            assert row["results"][0]["value"] == str(expected)
            sample, = row["usage"]["samples"]
            duration = sample.pop("ticks") * 10**9 // row["usage"]["ticksPerSecond"]
            if first is None:
                first = sample
            assert first == sample
            if i:
                result[name]["callbackNs"].append(duration)
                result[name]["processNs"].append(wall)
    result["shared"] = first
    return result


def media(exe, previous, home, name, src, raw, expected, revised=None):
    # Build identical input with both compilers. Run the exact same bytes.
    image = build(exe, src, home / f"{name}.obc")
    old = build(previous, src, home / f"{name}-prev.obc")
    assert image.read_bytes() == old.read_bytes()
    data = home / "input.bin"
    reference, _ = check_case(exe, image, data, raw, expected, flags=FLAGS)
    variants = {"before": (previous, image), "current": (exe, image)}
    if revised:
        updated = build(exe, revised, home / "updated.obc")
        assert build(previous, revised, home / "updated-prev.obc").read_bytes() == updated.read_bytes()
        variants["both"] = (exe, updated)
        for content, oracle in audio():
            a = check_case(previous, old, data, content, oracle)
            assert a == check_case(exe, image, data, content, oracle)
            assert a == check_case(exe, updated, data, content, oracle)
        data.write_bytes(raw)
    report = {"bytes": len(raw), "input": digest(data), "chunks": json.loads(reference)["chunks"]}
    for key, (_, img) in variants.items():
        report[key] = {"image": digest(img), "imageBytes": img.stat().st_size, "processNs": []}

    # One untimed warmup per variant. Cycle through every order for three
    # variants, alternating for two. All runs must return the same JSON.
    orders = list(permutations(variants))
    assert ROUNDS % len(orders) == 0
    for i in range(-1, ROUNDS):
        for key in orders[i % len(orders)]:
            runner, target = variants[key]
            args = command(runner, target, ENTRIES, data)
            p, wall = elapsed(runner, *FLAGS, *args[1:], "--require-ok")
            assert p.stdout == reference
            row = report[key]
            stats = json.loads(p.stderr)
            assert stats["runsStarted"] == 1 and stats["split"]
            if i >= 0:
                row["processNs"].append(wall)
            for field in ("buildPeakBytes", "runPeakBytes"):
                assert row.setdefault(field, stats[field]) == stats[field]
    assert report["before"]["runPeakBytes"] == report["current"]["runPeakBytes"]
    # Instrumentation is separate from the timed process comparison.
    for key in variants:
        runner, target = variants[key]
        if runner == previous:
            continue
        observations = report[key]["usage"] = []
        for _ in range(3):
            args = command(exe, target, ENTRIES, data)
            p = call(exe, *FLAGS, *args[1:], "--usage", "--require-ok")
            usage = checked_usage(p, reference, target)
            assert json.loads(p.stderr)["runPeakBytes"] == report[key]["runPeakBytes"]
            observations.append(usage)
        for field in ("instructions", "collections", "reclaimedBytes", "gcPeakBytes"):
            assert len({o[field] for o in observations}) == 1
    assert digest(data) == report["input"]
    return report


def kernel(whole, every):
    # Both paths sum exactly the same aligned little-endian PCM samples.
    # Only the general reader has to represent a possible split integer.
    decl = "1 묶음 기록\n1-1 칸 합 종류:정수\n1-2 칸 수 종류:정수\n"
    direct = "상수 표본 값:전파(바이트::두바이트(조각:조각,시작:위치,큰쪽먼저:거짓,부호있음:참))"
    flexible = [
        "변수 표본 종류:정수 값:0",
        "대조 값:바이트::정수읽기(조각:조각,기준:기준,시작:위치,앞:[],너비:2,큰쪽먼저:거짓,부호있음:참)\n"
        "@-1 경우 패턴:실패(문제)\n@-1-1 반환 실패(문제.코드)\n"
        "@-2 경우 패턴:성공(읽음)\n@-2-1 대조 값:읽음.수치\n"
        '@-2-1-1 경우 패턴:없음\n@-2-1-1-1 반환 실패("short")\n'
        "@-2-1-2 경우 패턴:있음(값수)\n@-2-1-2-1 바꾸기 대상:표본 값:값수",
    ]
    copy = "바꾸기 대상:상태 값:묶음.복사(상태,합:합,수:수)"
    updates = [*(flexible if whole else [direct]), "바꾸기 대상:합 값:합+표본",
               "바꾸기 대상:수 값:수+1", "바꾸기 대상:위치 값:위치+2"]
    if every:
        updates.append(copy)
    loop = "반복 방식:동안 조건값:위치<길이"
    for n, line in enumerate(updates, 1):
        prefix = f"@-{n}"
        loop += "\n" + prefix + " " + line.replace("@", prefix)
    init = fn(2, "시작", [], "기록", ["반환 기록(합:0,수:0)"])
    body = fn(3, "누적", [("앞", "기록"), ("조각", "파일.바이트조각")], "결과<기록,글자>", [
        "변수 상태 종류:기록 값:앞", "변수 합 종류:정수 값:앞.합", "변수 수 종류:정수 값:앞.수",
        "상수 기준 값:앞.수*2", "상수 길이 값:파일.조각길이(조각)", "변수 위치 종류:정수 값:0",
        loop, *([] if every else [copy]), "반환 성공(상태)"])
    finish = fn(4, "완료", [("앞", "기록")], "결과<기록,글자>", ["반환 성공(앞)"])
    return decl + init + body + finish


def kernels(exe, home):
    samples = stereo()[44:]
    assert len(samples) == 192000
    total = sum(v for v, in struct.iter_unpack("<h", samples))
    expected = dict(합=total, 수=len(samples) // 2)
    data = home / "aligned.pcm"
    images, timings = {}, {}
    for whole in (False, True):
        for every in (False, True):
            key = ("general" if whole else "pair") + ("PerSample" if every else "PerChunk")
            src = home / (key + ".omni")
            src.write_bytes(kernel(whole, every).encode())
            img = build(exe, src, src.with_suffix(".obc"))
            output, _ = check_case(exe, img, data, samples, expected, flags=FLAGS)
            images[key] = img, output
            timings[key] = []
    for i in range(4):
        for key in list(images)[i:] + list(images)[:i]:
            img, result = images[key]
            args = command(exe, img, ENTRIES, data)
            p = call(exe, *FLAGS, *args[1:], "--require-ok", "--usage")
            timings[key].append(checked_usage(p, result, img))
    return timings


def measure(exe, previous, prior_app, home):
    values = dict(통로=2, 초당=48000, 비트=16, 프레임수=48000, 시간초=Fraction(1), 최대진폭=Fraction(1))
    heights = dict(가로=256, 세로=256, 상한=255, 최저=0, 최고=255, 평균=Fraction(255, 2))
    return {
        "format": "omnis-execution-cost/1", "rounds": ROUNDS,
        "previous": digest(previous), "current": digest(exe),
        "previousAudio": digest(prior_app), "currentAudio": digest(APPS / "녹음.omni"),
        "library": digest(LIB), "lock": digest(LOCK),
        "expressionCases": arithmetic(exe, home, previous),
        "alignedPcm": kernels(exe, home),
        "integer": integer_loop(exe, previous, home),
        "height": media(exe, previous, home, "height", APPS / "지형.omni",
                        b"P5 256 256 255 " + bytes(range(256)) * 256, heights),
        "audio": media(exe, previous, home, "audio", prior_app, stereo(), values, APPS / "녹음.omni"),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--previous", type=Path, required=True)
    parser.add_argument("--previous-audio", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        measured = measure(args.exe.resolve(strict=True), args.previous.resolve(strict=True),
                           args.previous_audio.resolve(strict=True), Path(folder))
    for group in ("integer", "height", "audio"):
        print(group, {name: median(info["processNs"]) / 10**6 for name, info in measured[group].items()
                      if isinstance(info, dict) and "processNs" in info})
    with args.out.open("xb") as out:
        out.write((json.dumps(measured, ensure_ascii=False, indent=2) + "\n").encode())
