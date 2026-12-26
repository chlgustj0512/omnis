"""Execution costs must remain observable without changing language results."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
from random import Random
import struct
from tempfile import TemporaryDirectory

from check_binary_stream import APPS, ENTRIES, build, check_case, chunk, fmt, pcm, riff
from check_refactor import digest
from source_fixture import append_driver
from test_channels import fn
from test_fold_file import call, command, GENERIC, SIMPLE


OPERATORS = [
    ("1+2*3^2", "integer", "19"),
    ("(1/3)+(1/6)", "rational", "1/2"),
    ("19-3*4+(-17)%5", "integer", "5"),
    ("18446744073709551615+1", "integer", str(2**64)),
    ("(18446744073709551615+1)*7-1", "integer", str(2**64 * 7 - 1)),
    ('(1 != 2) 그리고 (2<3)', "boolean", "참"),
    ("(3<=3) and (4>=3)", "boolean", "참"),
    ('(3=3) 또는 (3>4)', "boolean", "참"),
    ("거짓 or 참", "boolean", "참"),
    ("참 또는 (거짓 and 거짓)", "boolean", "참"),
    ("거짓 그리고 (1/0 > 0)", "boolean", "거짓"),
    ("true or (1/0 = 0)", "boolean", "참"),
    ('"정수" = "integer"', "boolean", "거짓"),
    ("(1/3)<(2/5)", "boolean", "참"),
    ("(1/3)>=(2/5)", "boolean", "거짓"),
    ("(-2/3)<=(-4/6)", "boolean", "참"),
    ("(18446744073709551616/2)=9223372036854775808", "boolean", "참"),
    ("(7/3)!=2", "boolean", "참"),
    ("unsigned<8>.of(255)>unsigned<8>.of(0)", "boolean", "참"),
    ("논리.모름 != 참", "논리", "모름"),
    ("논리.모름 and 거짓", "논리", "거짓"),
    ("논리.모름 또는 참", "논리", "참"),
    ("목록.길이([11, 22, 33])", "integer", "3"),
]


def operators(exe, work):
    source = work / "operators.omni"
    cases = [*OPERATORS, ("1/0", "rational", "E_ZERO_DIVIDE")]
    lines = [fn(k, f"entry{k}", [], kind, ["return " + expr])
             for k, (expr, kind, _) in enumerate(cases, 1)]
    source.write_bytes("".join(lines).encode())
    saved, image = source.with_suffix(".ons"), source.with_suffix(".obc")
    call(exe, "pack", saved, source)
    call(exe, "build", saved, image)
    for k, (_, _, expected) in enumerate(cases, 1):
        for path in [source, saved, image]:
            args = ["run" if path == image else "go", path, f"entry{k}"]
            if expected.startswith("E_"):
                p = call(exe, *args, code=2)
                assert expected.encode() in p.stderr and not p.stdout
            else:
                assert call(exe, *args).stdout.decode().strip() == expected, args
    # Mixed conjunction/disjunction still needs grouping in Omnis.
    source.write_bytes(fn(1, "main", [], "boolean", ["return true 또는 false and 참"]).encode())
    assert b"E_SYNTAX" in call(exe, "go", source, code=2).stderr


def arithmetic(exe, home, previous=None):
    """Exercise signs, exact fractions, word overflow and mixed logical operators."""
    rng = Random(1217)
    for group in range(3):
        cases = []
        for i in range(100):
            a = rng.randrange(-2**65, 2**65)
            b = rng.randrange(1, 2**32)
            c = rng.randrange(-10**16, 10**16)
            cases.append([
                (f"(({a})+{b})*({c})", "integer", str((a+b)*c)),
                (f"(({a})/{b})+(({c})/7)", "rational", str(Fraction(a, b) + Fraction(c, 7))),
                (f"(({a})<({c})) 그리고 (({c})!={b})", "boolean", "참" if a < c and c != b else "거짓"),
                (f"(({a})>=({c})) or (({c})<={b})", "boolean", "참" if a >= c or c <= b else "거짓"),
                (f"(({a})-({c}))%{b}", "integer", str((1 if a >= c else -1) * (abs(a-c) % b))),
            ][i % 5])
        src = home / f"exact{group}.omni"
        lines = [fn(k+1, f"e{k}", [], kind, ["return " + expr])
                 for k, (expr, kind, _) in enumerate(cases)]
        src.write_bytes("".join(lines).encode())
        args = [arg for k in range(len(cases)) for arg in ("--case", f"e{k}")]
        hashes = set()
        for count, runner in enumerate([exe, previous] if previous else [exe]):
            image = home / f"exact{group}-{count}.obc"
            call(runner, "build", src, image)
            hashes.add(digest(image))
            p = call(runner, "run-many", image, "--expect", digest(image), *args)
            for item, (expr, _, answer) in zip(json.loads(p.stdout)["results"], cases, strict=True):
                assert item["value"] == answer, (expr, item, answer)
        assert len(hashes) == 1
    return 300


def checked_usage(p, original, image):
    row = json.loads(p.stdout)
    usage = row.pop("usage")
    assert row == json.loads(original), row
    assert usage["ticksPerSecond"] > 0
    for key in ("readTicks", "startTicks", "stepTicks", "maxChunkTicks", "collections",
                "collectionTicks", "maxCollectionTicks", "gcPeakBytes", "reclaimedBytes"):
        assert type(usage[key]) is int and usage[key] >= 0, (key, usage)
    if row["phase"] == "step":
        assert usage["finishTicks"] is None
    else:
        assert usage["finishTicks"] >= 0
    assert usage["maxCollectionTicks"] <= usage["collectionTicks"]
    assert usage["collectionTicks"] <= (usage["startTicks"] + usage["stepTicks"] +
                                        (usage["finishTicks"] or 0))
    assert usage["gcPeakBytes"] > 0
    if not usage["collections"]:
        assert usage["collectionTicks"] == usage["reclaimedBytes"] == 0
    if image.suffix == ".obc":
        assert usage["instructions"] > 0
    else:
        assert usage["instructions"] is None
    total = usage["readTicks"] + usage["stepTicks"]
    if row["chunks"]:
        assert 1 <= usage["maxChunk"] <= row["chunks"]
        assert usage["maxChunkTicks"] <= total <= usage["maxChunkTicks"] * row["chunks"]
    else:
        assert usage["maxChunk"] is None and total == usage["maxChunkTicks"] == 0
    return usage


def observations(exe, home):
    data = home / "bytes.bin"
    assert b"fold-file" in call(exe, "--help").stdout
    kinds = {
        "success": SIMPLE,
        "early": SIMPLE.replace("ok(prev+file.chunk_length(part))", 'err("bad chunk")'),
        "final": SIMPLE.replace('ok("done")', 'err("bad end")'),
    }
    for name, text in kinds.items():
        src, pkg, obc = [home / (name + suffix) for suffix in (".omni", ".ons", ".obc")]
        src.write_bytes(text.encode())
        call(exe, "pack", pkg, src)
        call(exe, "build", pkg, obc)
        for path in (src, pkg, obc):
            counts = []
            for length in (0, 512, 1025):
                data.write_bytes(bytes(length))
                args = command(exe, path, GENERIC, data)
                failed = name == "final" or (name == "early" and length > 0)
                plain = call(*args, "--require-ok", code=int(failed))
                original = json.loads(plain.stdout)
                assert "usage" not in original and not plain.stderr
                assert original["root"]["tag"] == ("err" if failed else "ok")
                assert original["phase"] == ("step" if name == "early" and length else "finish")
                shown = call(*args, "--usage", "--require-ok", code=int(failed))
                assert not shown.stderr
                counts.append(checked_usage(shown, plain.stdout, path)["instructions"])
            if path == obc and name == "success":
                # 0, 1 and 3 callbacks. Each executes the same bytecode.
                assert counts[0] < counts[1] and counts[2] == counts[0] + 3 * (counts[1] - counts[0])
    for flags in (["--usage", "--usage"], ["--require-ok", "--require-ok"], ["--unknown"]):
        p = call(*args, *flags, code=2)
        assert b"E_ARGUMENT" in p.stderr and not p.stdout
    p = call(exe, "--run-memory", "1", *args[1:], "--usage", code=3)
    assert b"E_RESOURCE" in p.stderr and not p.stdout
    assert data.read_bytes() == bytes(1025)


def stereo(seconds=1):
    # One frame = a left and a right 16-bit sample.
    return riff(fmt(16, 2), pcm(struct.pack("<4h", -32768, 32767, 32, 0) * (24000 * seconds)))


def stream(exe, home):
    image = build(exe, APPS / "녹음.omni", home / "audio.obc")
    data = home / "stereo.wav"
    raw = stereo()
    expected = dict(통로=2, 초당=48000, 비트=16, 프레임수=48000, 시간초=Fraction(1), 최대진폭=Fraction(1))
    flags = ["--memory-stats", "--run-memory", "1MiB"]
    out, stats = check_case(exe, image, data, raw, expected, flags=flags)
    args = command(exe, image, ENTRIES, data)
    p = call(exe, *flags, *args[1:], "--require-ok", "--usage")
    usage = checked_usage(p, out, image)
    measured = json.loads(p.stderr)
    original = json.loads(stats)
    assert measured["runPeakBytes"] == original["runPeakBytes"] >= usage["gcPeakBytes"]
    assert usage["collections"] > 0 and usage["reclaimedBytes"] > 0
    assert json.loads(out)["chunks"] == 376
    return usage


def wave_edges(exe, home):
    """Exercise odd 8-bit data and a frame divided between two chunks."""
    data = home / "piece.wav"
    image = home / "audio.obc"
    for bits in (8, 16):
        for channels in (1, 2):
            for padding in (0, 458, 460, 461):
                # Data starts at 52 + the padded length, including offset 510.
                header = [chunk(b"JUNK", bytes(padding)), fmt(bits, channels, 44100)]
                frames = 515
                samples = [(k * 13) % 37 - 16 for k in range(frames * channels)]
                samples[0] = -65
                samples[-1] = 101
                if bits == 8:
                    content = bytes(n + 128 for n in samples)
                else:
                    content = struct.pack("<" + "h" * len(samples), *samples)
                raw = riff(*header, pcm(content), chunk(b"LIST", b"abc"))
                expected = dict(통로=channels, 초당=44100, 비트=bits, 프레임수=frames,
                                시간초=Fraction(frames, 44100), 최대진폭=Fraction(101, 2**(bits - 1)))
                check_case(exe, image, data, raw, expected)
                # Cut one byte out of the final sample. Leave the declared length intact.
                cut = riff(*header, pcm(content))[:-(1 + len(content) % 2)]
                check_case(exe, image, data, cut, ("E_WAV_SHORT", len(cut), "finish"))

    # WAV normally aligns two-byte samples to even positions. Supply a one-byte
    # lead-in to the helper directly so that a valid sample straddles 511/512.
    extra = """
1 함수 분할
1-1 입력 이전 종류:진행
1-2 입력 조각 종류:파일.바이트조각
1-3 출력 결과<진행,바이트::문제>
1-4 조건 값:이전.바이트수=0
1-4-1 참일때
1-4-1-1 상수 정보 값:묶음.복사(이전.정보,단계:"자료",너비:2,간격:2,남은:514)
1-4-1-2 반환 표본구간(현재:묶음.복사(이전,정보:정보,바이트수:1),조각:조각,기준:0)
1-4-2 거짓일때
1-4-2-1 반환 표본구간(현재:이전,조각:조각,기준:이전.바이트수)
2 함수 비교
2-1 입력 최종 종류:진행
2-2 출력 결과<정수,바이트::문제>
2-3 반환 성공(최종.프레임수*65536+최종.최댓값)
"""
    app = home / "cross.omni"
    app.write_bytes(append_driver((APPS / "녹음.omni").read_text(encoding="utf8"), extra).encode())
    cross = build(exe, app, home / "cross.obc")
    data.write_bytes(b"x" + bytes(510) + struct.pack("<hh", -32513, 9))
    probe = command(exe, cross, ["시작", "분할", "비교"], data)
    answer = json.loads(call(*probe, "--require-ok").stdout)
    assert int(answer["root"]["payload"]["value"]) == 257 * 65536 + 32513


def main(exe):
    with TemporaryDirectory() as folder:
        home = Path(folder)
        operators(exe, home)
        count = arithmetic(exe, home)
        observations(exe, home)
        usage = stream(exe, home)
        wave_edges(exe, home)
        print(f"실행 비용 · 생성 식 {count}건, 혼용 식과 오류, 누적 측정 27건, 음향 경계 33건, 음향 376조각, "
              f"명령 {usage['instructions']}회, 회수 {usage['collections']}회")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    main(parser.parse_args().exe.resolve(strict=True))
