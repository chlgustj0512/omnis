"""Check a shared Omnis package with independent byte, audio and height oracles."""
import argparse
from fractions import Fraction
import io
import json
from pathlib import Path
import re
import struct
import sys
from time import perf_counter
from tempfile import TemporaryDirectory
import wave

from test_fold_file import ROOT, call, command, contracts, report, LINE, LINES

sys.path.insert(0, str(ROOT / "src/tools"))
from refactor_ops import index, move_module, serialize

APPS = ROOT / "examples/media"
LIB = ROOT / "src/stdlib/binary/바이트.ons"
LOCK = APPS / "바이트.lock"
WRITER = LIB.with_name("바이트쓰기.ons")
OUTPUT_LOCK = APPS / "정수변환.lock"
ENTRIES = ["시작", "누적", "완료"]


def read(path):
    return json.loads(path.read_bytes())


def declarations(exe, package):
    # Root order follows random IDs in a fresh pack. Retain every child path.
    lines = call(exe, "show", package, "--lang", "ko").stdout.decode().splitlines()
    groups = []
    for row in lines:
        if re.match(r"^\d+ ", row):
            groups.append([])
        if row:
            groups[-1].append(re.sub(r"^\d+", "", row))
    return sorted(groups)


def check_package(exe, home):
    fresh = home / "fresh.ons"
    call(exe, "pack", fresh, LIB.with_suffix(".omni"))
    assert declarations(exe, fresh) == declarations(exe, LIB)
    lock = home / "fresh.lock"
    call(exe, "lock", lock, LIB, "바이트", "바이트")
    assert lock.read_bytes() == LOCK.read_bytes()
    package = read(LIB)
    assert len(index(package)) == len(package["nodes"])
    return package


def library_pair(exe, home, package):
    # The origin must still have a module after moving the shared one.
    def other(name):
        source = home / (name + ".omni")
        source.write_bytes((f"1 함수 기존 모듈:{name} 범위:공개\n1-1 출력 정수\n1-2 반환 1\n").encode())
        compiled = source.with_suffix(".ons")
        call(exe, "pack", compiled, source)
        return read(compiled)

    left, right = other("보관"), other("도착")
    left["nodes"].extend(package["nodes"])
    left["roots"].extend(package["roots"])
    return left, right


def moved_package(exe, home, package):
    # Also test the lower-level operation independently of the command-line editor.
    left, right = library_pair(exe, home, package)
    original = serialize(left)
    before = home / "before.ons"
    before.write_bytes(original)
    call(exe, "unpack", before, home / "before.omni")
    info = move_module(left, right, "바이트")
    assert info["nodes"] == len(package["nodes"])
    old, new = index(left), index(right)
    for key, value in index(read(LIB)).items():
        assert key not in old and new[key] == value
    for name, doc in [("left", left), ("right", right)]:
        saved = home / (name + ".ons")
        source = saved.with_suffix(".omni")
        saved.write_bytes(serialize(doc))
        call(exe, "unpack", saved, source, "--lang", "ko", "--compact")
        again = home / (name + "-roundtrip.ons")
        call(exe, "pack", again, source)
        assert saved.read_bytes() == again.read_bytes()
    after = home / "right.ons"
    for lib in [before, after]:
        call(exe, "lock", lib.with_suffix(".lock"), lib, "바이트", "바이트")
    return before, after


def build(exe, src, out, lib=LIB, lock=LOCK):
    call(exe, "build", src, out, "--lock", lock, "--library", lib)
    return out


def check_interface(exe, home, data):
    contracts(exe, home, data, False)
    source = home / "lines.ons"
    call(exe, "pack", source, LINES)
    image = home / "lines.obc"
    call(exe, "build", source, image)
    data.write_bytes(b"\n" * 512 + b"X\n")
    results = [report(exe, item, LINE, data) for item in (LINES, source, image)]
    assert results[0] == results[1] == results[2]
    assert results[0]["root"]["payload"]["value"] == "513"
    assert b"fold-file" in call(exe, "--help").stdout
    assert b"fold-file" in call(exe, "fold-file", image, code=2).stdout


def unpack_field(obj, option="rational"):
    if option == "integer":
        assert obj["type"] == "option<integer>"
    if obj["type"] == "integer":
        return int(obj["value"])
    if obj["type"] == "rational":
        return Fraction(obj["value"])
    if obj["type"] == "text":
        return obj["value"]
    if obj["type"] == f"option<{option}>":
        if obj["tag"] == "none":
            return None
        assert obj["tag"] == "some"
        assert obj["payload"]["type"] == option
        return unpack_field(obj["payload"])
    raise AssertionError(obj)


def check_case(exe, image, data, raw, expected, *, flags=(), entries=ENTRIES, integer_options=()):
    data.write_bytes(raw)
    problem = isinstance(expected, tuple)
    args = command(exe, image, entries, data)
    p = call(exe, *flags, *args[1:], "--require-ok", code=int(problem))
    assert raw == data.read_bytes()
    result = json.loads(p.stdout)
    root = result["root"]
    assert result["format"] == "omnis-fold-file/1"
    assert root["tag"] == ("err" if problem else "ok"), (expected, result)
    payload = root["payload"]
    observed = {name: unpack_field(value, "integer" if name in integer_options else "rational")
                for name, value in payload["fields"].items()}
    if problem:
        assert payload["type"] == "바이트::문제" and observed["사유"]
        assert (observed["코드"], observed["위치"], result["phase"]) == expected, (expected, result)
    else:
        assert result["phase"] == "finish" and observed == expected, (observed, expected)
        assert result["bytesRead"] == len(raw)
        assert result["chunks"] == (len(raw) + 511) // 512
    return p.stdout, p.stderr


def maps():
    prefix = b"P5\n2 1\n255\n"
    yield prefix + b"\n#", dict(가로=2, 세로=1, 상한=255, 최저=10, 최고=35, 평균=Fraction(45, 2))
    yield prefix + b"\0\xff", dict(가로=2, 세로=1, 상한=255, 최저=0, 최고=255, 평균=Fraction(255, 2))
    for size in (511, 512, 513, 1023):
        samples = [0x102, 0xff, 0xffff, 0] * 257
        header = b"P5\n#" + b"x" * (size - len(b"P5\n#\n257 4\n65535\n")) + b"\n257 4\n65535\n"
        assert len(header) == size
        yield header + struct.pack(">1028H", *samples), dict(
            가로=257, 세로=4, 상한=65535, 최저=0, 최고=65535, 평균=Fraction(sum(samples), len(samples)))
    yield b"", ("E_PGM_SHORT", 0, "finish")
    yield b"P2", ("E_PGM_MAGIC", 1, "step")
    yield b"P51", ("E_PGM_HEADER", 2, "step")
    yield b"P5 1 0 ", ("E_PGM_ZERO", 5, "step")
    yield b"P5 1 1 65536 ", ("E_PGM_MAX", 11, "step")
    yield b"P5 2147483648 ", ("E_MAP_LIMIT", 12, "step")
    yield b"P5 1 1 9 \n", ("E_MAP_RANGE", 9, "step")
    yield b"P5 1 1 256 \1", ("E_MAP_SHORT", 12, "finish")
    yield prefix + b"x", ("E_MAP_SHORT", len(prefix) + 1, "finish")
    yield prefix + b"abc", ("E_MAP_EXTRA", len(prefix) + 2, "step")



def chunk(tag, data):
    return tag + struct.pack("<I", len(data)) + data + b"\0" * (len(data) % 2)


def riff(*parts):
    return chunk(b"RIFF", b"WAVE" + b"".join(parts))


def fmt(bits=16, channels=1, rate=48000, codec=1):
    size = channels * bits // 8
    return chunk(b"fmt ", struct.pack("<HHIIHH", codec, channels, rate, size * rate, size, bits))


def pcm(data):
    return chunk(b"data", data)


def audio():
    for bits, channels, values in [
        (8, 1, []), (8, 1, [128] * 3), (8, 1, [0, 127, 255]),
        (8, 2, [128, 127, 123, 135]), (16, 2, [-256, 13, 0, 2] * 401),
        (16, 1, [1, -2, 32767]), (16, 2, [32767, -32768]),
    ]:
        width = bits // 8
        data = struct.pack("<" + ("h" if width == 2 else "B") * len(values), *values)
        # The next identifier starts at 510, splitting a 4-byte field.
        for junk in [b"", chunk(b"JUNK", bytes(489))]:
            raw = riff(junk, fmt(bits, channels), pcm(data), chunk(b"list", b"xyz"))
            with wave.open(io.BytesIO(raw)) as ref:
                count, rate = ref.getnframes(), ref.getframerate()
                assert ref.getnchannels() == channels and ref.getsampwidth() == width
                assert ref.readframes(count) == data
            center = 128 if width == 1 else 0
            peak = Fraction(max(abs(x - center) for x in values), 1 << (bits - 1)) if values else None
            yield raw, dict(통로=channels, 초당=rate, 비트=bits, 프레임수=count,
                            시간초=Fraction(count, rate), 최대진폭=peak)
    good = riff(fmt(), pcm(b"\0\0"))
    yield b"", ("E_WAV_SHORT", 0, "finish")
    yield b"xxxx", ("E_WAV_RIFF", 0, "step")
    yield b"RIFF\x01\0\0\0", ("E_WAV_SIZE", 4, "step")
    yield chunk(b"RIFF", b"none"), ("E_WAV_TYPE", 8, "step")
    yield riff(b"xx"), ("E_WAV_SIZE", 12, "step")
    yield riff(fmt()), ("E_WAV_DATA", 36, "finish")
    yield riff(fmt(), fmt()), ("E_WAV_FMT", 40, "step")
    yield riff(fmt(24)), ("E_WAV_BITS", 34, "step")
    yield riff(fmt(channels=3)), ("E_WAV_CHANNELS", 22, "step")
    yield riff(fmt(codec=3)), ("E_WAV_CODEC", 20, "step")
    yield riff(fmt(rate=0)), ("E_WAV_RATE", 24, "step")
    yield good[:28] + bytes(4) + good[32:], ("E_WAV_RATE", 28, "step")
    yield good[:32] + bytes(2) + good[34:], ("E_WAV_ALIGN", 32, "step")
    yield riff(pcm(b"")), ("E_WAV_ORDER", 12, "step")
    yield riff(fmt(), pcm(b""), pcm(b"")), ("E_WAV_ORDER", 44, "step")
    yield riff(fmt(channels=2), pcm(b"xx")), ("E_WAV_FRAME", 40, "step")
    yield good[:40] + bytes([255]) * 4 + good[44:], ("E_WAV_SIZE", 40, "step")
    yield good + b"0", ("E_WAV_EXTRA", len(good), "step")
    for end in [2, 11, 20, 33, 39, 45]:
        yield good[:end], ("E_WAV_SHORT", end, "finish")


def budget(exe, image, data):
    raw = b"P5 256 256 255 " + bytes(range(256)) * 256
    expected = dict(가로=256, 세로=256, 상한=255, 최저=0, 최고=255, 평균=Fraction(255, 2))
    _, err = check_case(exe, image, data, raw, expected, flags=["--memory-stats", "--run-memory", "1MiB"])
    stats = json.loads(err)
    assert stats["split"] and stats["runsStarted"] == 1 and stats["runLimitBytes"] == 2**20
    assert 0 < stats["runPeakBytes"] <= 2**20
    args = command(exe, image, ENTRIES, data)[1:]
    for mode, runs in (("--build-memory", 0), ("--run-memory", 1)):
        p = call(exe, "--memory-stats", mode, "1", *args, code=3)
        assert not p.stdout and b"E_RESOURCE" in p.stderr and mode.encode() in p.stderr
        assert json.loads(p.stderr.splitlines()[-1])["runsStarted"] == runs
        assert data.read_bytes() == raw
    return stats["runPeakBytes"]


def apps(exe, home, data, before, after):
    count = 0
    for name, cases in [("지형", maps), ("녹음", audio)]:
        src = APPS / (name + ".omni")
        original = src.read_bytes()
        image = build(exe, src, home / (name + ".obc"))
        stale = home / "stale.obc"
        bad = call(exe, "build", src, stale, "--lock", before.with_suffix(".lock"), "--library", after, code=2)
        assert b"E_IMPORT" in bad.stderr and not stale.exists()
        pair = [build(exe, src, home / (name + lib.stem + ".obc"), lib, lib.with_suffix(".lock"))
                for lib in (before, after)]
        for raw, expected in cases():
            result = check_case(exe, image, data, raw, expected)
            for other in pair:
                assert check_case(exe, other, data, raw, expected) == result
            count += 1
        assert src.read_bytes() == original
    return count, budget(exe, home / "지형.obc", data)


# Bytes 0..2 choose width, bytes in the first chunk, and byte order/sign.
# Modes 4 and 5 inject malformed carry states that a real caller must reject.
PROBE = """1 묶음 검사
1-1 칸 위치 종류:정수
1-2 칸 너비 종류:정수
1-3 칸 큰쪽 종류:판정
1-4 칸 부호 종류:판정
1-5 칸 값수 종류:선택<정수>
1-6 칸 꼬리 종류:목록<정수>

2 함수 시작
2-1 출력 검사
2-2 반환 검사(위치:0,너비:0,큰쪽:거짓,부호:거짓,꼬리:[])

3 함수 설정
3-1 입력 조각 종류:파일.바이트조각
3-2 입력 위치 종류:정수
3-3 출력 정수
3-4 대조 값:파일.조각바이트(조각,위치)
3-4-1 경우 패턴:없음
3-4-1-1 반환 0
3-4-2 경우 패턴:있음(수)
3-4-2-1 반환 수

4 함수 누적
4-1 입력 앞 종류:검사
4-2 입력 조각 종류:파일.바이트조각
4-3 출력 결과<검사,바이트::문제>
4-4 변수 설정값 종류:검사 값:앞
4-5 변수 처음 종류:정수 값:0
4-6 변수 기준 종류:정수 값:앞.위치
4-7 조건 값:앞.위치=0
4-7-1 참일때
4-7-1-1 상수 너비 값:설정(조각:조각,위치:0)
4-7-1-2 상수 앞길이 값:설정(조각:조각,위치:1)
4-7-1-3 상수 방식 값:설정(조각:조각,위치:2)
4-7-1-4 바꾸기 대상:처음 값:512-앞길이
4-7-1-5 바꾸기 대상:설정값 값:묶음.복사(앞,너비:너비,큰쪽:방식%2=1,부호:방식>=2)
4-7-1-6 조건 값:방식=4
4-7-1-6-1 참일때
4-7-1-6-1-1 바꾸기 대상:설정값 값:묶음.복사(설정값,꼬리:[0])
4-7-1-6-2 거짓일때
4-7-1-7 조건 값:방식=5
4-7-1-7-1 참일때
4-7-1-7-1-1 바꾸기 대상:처음 값:0
4-7-1-7-1-2 바꾸기 대상:기준 값:8
4-7-1-7-1-3 바꾸기 대상:설정값 값:묶음.복사(설정값,꼬리:[1,256])
4-7-1-7-2 거짓일때
4-7-2 거짓일때
4-8 상수 읽음 값:전파(바이트::정수읽기(조각:조각,기준:기준,시작:처음,앞:설정값.꼬리,너비:설정값.너비,큰쪽먼저:설정값.큰쪽,부호있음:설정값.부호))
4-9 반환 성공(묶음.복사(설정값,위치:기준+읽음.다음,값수:읽음.수치,꼬리:읽음.꼬리))

5 함수 완료
5-1 입력 최종 종류:검사
5-2 출력 결과<검사,바이트::문제>
5-3 반환 성공(최종)
"""


def check_writer(exe, home):
    from check_refactor import run

    fresh, lock, image = (home/("writer."+suffix) for suffix in ("ons", "lock", "obc"))
    run(exe, "pack", fresh, WRITER.with_suffix(".omni"))
    assert declarations(exe, fresh) == declarations(exe, WRITER)
    run(exe, "lock", lock, LIB, "바이트", "바이트", WRITER, "바이트쓰기", "출력")
    assert lock.read_bytes() == OUTPUT_LOCK.read_bytes()
    run(exe, "build", WRITER, image)
    name = "바이트쓰기::정수쓰기"
    for path in (WRITER.with_suffix(".omni"), WRITER, image):
        assert run(exe, "run", path, name, "--arg", -129, "--arg", 2,
                   "--arg", "참", "--arg", "참") == "성공([255, 127])"
        assert run(exe, "run", path, "바이트쓰기::정수이어쓰기", "--arg", -129, "--arg", 2,
                   "--arg", "참", "--arg", "참", "--arg", "[2,5]") == "성공([2, 5, 255, 127])"
    run(exe, "run", image, name, "--arg", 1, "--arg", 1, "--arg", "모름", "--arg", "거짓", error="E_TYPE")
    return image


def check_encoding(exe, image, observed):
    from check_refactor import digest, run

    name = "바이트쓰기::정수쓰기"
    rows = []

    def add(value, width, big, signed, expected):
        args = [str(value), str(width), "참" if big else "거짓", "참" if signed else "거짓"]
        result = f'실패("{expected}")' if isinstance(expected, str) else f"성공({list(expected)})"
        rows.append((args, result))

    # The first group must reproduce the original bytes at every split.
    for value, raw, big, signed in observed:
        add(value, len(raw), big, signed, raw)
    for width in range(1, 9):
        for signed in (False, True):
            end = 1 << (8*width - int(signed))
            low = -end if signed else 0
            for big in (False, True):
                for value in (low-1, low, low+1, -1, 0, 1, end-2, end-1, end, 10**90, -10**90):
                    try:
                        raw = value.to_bytes(width, "big" if big else "little", signed=signed)
                    except OverflowError:
                        raw = "E_BYTE_RANGE"
                    add(value, width, big, signed, raw)
    for width in (-1, 0, 9, 10**30):
        add(0, width, False, False, "E_BYTE_WIDTH")
    key = digest(image)
    for i in range(0, len(rows), 64):
        batch = rows[i:i+64]
        command = [exe, "run-many", image, "--expect", key]
        for args, _ in batch:
            command += ["--case", name]
            for value in args:
                command += ["--arg", value]
        reply = json.loads(run(*command))
        assert reply["imageSha256"] == key and len(reply["results"]) == len(batch)
        for (args, expected), actual in zip(batch, reply["results"]):
            assert actual["entry"] == name and actual["args"] == args
            assert actual["value"] == expected, (args, expected, actual)
    print(f"바이트 쓰기 · 읽기 경계 {len(observed)}건 복원, 별도 정수 범위·거절 {len(rows)-len(observed)}건 대조")


def check_widths(exe, home, data):
    source = home / "probe.omni"
    source.write_bytes(PROBE.encode())
    image = build(exe, source, home / "probe.obc")
    observed = []
    for width in range(1, 9):
        for mode in range(4):
            order, signed = ("big" if mode & 1 else "little"), mode >= 2
            number = bytes([0x80]) + bytes(range(1, width))
            if order == "little":
                number = number[::-1]
            for first in range(1, width + 1):
                data.write_bytes(bytes([width, first, mode]).ljust(512 - first, b"x") + number)
                root = report(exe, image, ENTRIES, data)["root"]
                assert root["tag"] == "ok", root
                f = root["payload"]["fields"]
                value = f["값수"]
                assert value["tag"] == "some"
                assert unpack_field(value["payload"]) == int.from_bytes(number, order, signed=signed)
                assert unpack_field(f["위치"]) == 512 - first + width
                assert f["꼬리"]["list"] == []
                observed.append((unpack_field(value["payload"]), number, order == "big", signed))
    for width, first, mode, code, where in [
        (0, 1, 0, "E_BYTE_WIDTH", 511), (9, 1, 0, "E_BYTE_WIDTH", 511),
        (2, 0, 0, "E_BYTE_OFFSET", 512), (4, 1, 4, "E_BYTE_PREFIX", 511),
        (4, 1, 5, "E_BYTE_VALUE", 7),
    ]:
        raw = bytes([width, first, mode]).ljust(512, b"x")
        check_case(exe, image, data, raw, (code, where, "step"))
    check_encoding(exe, check_writer(exe, home), observed)
    return len(observed)



def check_targets(exe, home, qemu):
    from check_common_semantics import guest
    from check_refactor import digest, run
    from check_target import inspect
    from check_virt import TARGET
    from check_virt_channels import ok
    from check_virt_disk import DISK, pack as disk_pack, device
    from check_virt_file import ERROR, FILE, error_result, match, options, pack, some, with_reader
    from check_virt_tasks import TRACE, ICOUNT

    def reader(name, step):
        take = some("v", step, "c", 'return err("end")')
        body = with_reader([match("file.read_chunk(r,4095)", ERROR, [take])])
        src = home / (name + ".omni")
        src.write_bytes(body.encode())
        return src

    links = ["--lock", LOCK, "--library", LIB]
    streams = []
    for i, pair in enumerate([b"\x01\x80", b"\xff\x7f", b"\x00\x00", b"\xff", b""]):
        raw = home / f"file{i}.dat"
        raw.write_bytes(bytes(4095) + pair)
        mem, disk = raw.with_suffix(".bin"), raw.with_suffix(".raw")
        assert pack(raw, mem) == disk_pack(raw, disk) == len(raw.read_bytes())
        streams.append((raw, pair, {FILE: options(mem), DISK: (*ICOUNT, *device(disk.name))}))

    boots = 0
    for name, big, signed in [("map", True, False), ("audio", False, True)]:
        step = ("return 바이트::두바이트(조각:c,시작:0,"
                f"큰쪽먼저:{'참' if big else '거짓'},부호있음:{'참' if signed else '거짓'})")
        doc = reader(name, step)
        obc = build(exe, doc, doc.with_suffix(".obc"))
        expected = []
        for raw, pair, _ in streams:
            if len(pair) < 2:
                value = "E_BYTE_SHORT" if pair else "end"
                want = f'성공(실패(실행실패("{value}")))'
            else:
                value = int.from_bytes(pair, "big" if big else "little", signed=signed)
                want = f"성공(성공({value}))"
            assert run(exe, "run", obc, "--read-file", raw) == want
            expected.append(value)

        for target in (FILE, DISK):
            image = home / (name + target + ".elf")
            flags = [TARGET, target, "main", TRACE, *links]
            check = inspect(exe, doc, *flags)
            info = json.loads(run(exe, "build", doc, image, *flags, "--stats"))
            assert digest(image) == check["sha256"]
            if qemu:
                for (_, _, loaders), value in zip(streams, expected, strict=True):
                    result, _ = guest(qemu, image, loaders[target])
                    want = error_result(info, value) if isinstance(value, str) else ok(8, value)
                    assert result == want, (image, value, result, want)
                    boots += 1

    # The more general API needs a record containing a list. An unsupported
    # return type must be diagnosed at the library declaration before execution.
    expr = "바이트::정수읽기(조각:c,기준:4095,시작:0,앞:[],너비:2,큰쪽먼저:참,부호있음:거짓)"
    step = match(expr, ["return err(why.코드)"], [some("num.수치", "return ok(item)")], "num", "why")
    doc = reader("general", step)
    obc = build(exe, doc, doc.with_suffix(".obc"))
    assert run(exe, "run", obc, "--read-file", streams[0][0]) == "성공(성공(384))"
    flags = [TARGET, FILE, "main", *links]
    issue = inspect(exe, doc, *flags, error="E_VIRT_CHANNEL")["error"]
    assert issue["file"] == read(LIB)["packageId"] + ".ons"
    assert index(read(LIB))[issue["id"]]["kind"] == "output"
    assert issue["declaredType"] == "result<바이트::읽은수,바이트::문제>"
    denied = home / "general.elf"
    err = call(exe, "build", doc, denied, *flags, code=2).stderr
    assert b"E_VIRT_CHANNEL" in err and issue["id"].encode() in err and not denied.exists()
    return boots


def measure_audio(exe, home, data):
    """Optional wall clock observation. No time threshold is a correctness test."""
    from test_fold_file import SIMPLE, GENERIC

    recording = io.BytesIO()
    with wave.open(recording, "wb") as ref:
        ref.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
        ref.writeframes(struct.pack("<4h", -32768, 32767, 32, 0) * 24000)
    raw = recording.getvalue()
    image = home / "녹음.obc"
    expected = dict(통로=2, 초당=48000, 비트=16, 프레임수=48000, 시간초=Fraction(1), 최대진폭=Fraction(1))
    baseline, _ = check_case(exe, image, data, raw, expected)
    times, peaks = [], []
    args = command(exe, image, ENTRIES, data)[1:]
    for _ in range(3):
        start = perf_counter()
        p = call(exe, "--memory-stats", "--run-memory", "1MiB", *args, "--require-ok")
        times.append(round(perf_counter() - start, 4))
        assert p.stdout == baseline
        peaks.append(json.loads(p.stderr)["runPeakBytes"])
    # A different computation on the same file, to isolate how much time
    # simply traversing the chunks takes. This cannot replace the decoder.
    src, control = home / "length.omni", home / "length.obc"
    src.write_bytes(SIMPLE.encode())
    call(exe, "build", src, control)
    args = command(exe, control, GENERIC, data)[1:]
    traversal = []
    for _ in range(3):
        start = perf_counter()
        p = call(exe, "--memory-stats", "--run-memory", "1MiB", *args, "--require-ok")
        traversal.append(round(perf_counter() - start, 4))
        row = json.loads(p.stdout)
        assert row["root"]["tag"] == "ok" and row["bytesRead"] == len(raw)
        assert row["chunks"] == json.loads(baseline)["chunks"]
    print({"bytes": len(raw), "chunks": json.loads(baseline)["chunks"],
           "elapsedSeconds": times, "managedPeakBytes": peaks, "traversalSeconds": traversal})


def main(exe, qemu, measure):
    with TemporaryDirectory() as wd:
        home = Path(wd)
        data = home / "입력.bin"
        check_interface(exe, home, data)
        package = check_package(exe, home)
        before, after = moved_package(exe, home, package)
        widths = check_widths(exe, home, data)
        count, peak = apps(exe, home, data, before, after)
        if measure:
            measure_audio(exe, home, data)
        boots = check_targets(exe, home, qemu)
        print("두 바이트 · Windows 10건, 확장 반환형 거절 위치 확인, " +
              (f"기기 부팅 {boots}건" if qemu else "기기 실행 미검증"))
        print(f"바이트 읽기 · 정수 {widths}건, 녹음·지형 {count}건, 모듈 이동 전후 일치, 관리 메모리 최고 {peak}바이트")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--qemu", type=Path)
    parser.add_argument("--measure", action="store_true")
    args = parser.parse_args()
    main(args.exe.resolve(strict=True), args.qemu.resolve(strict=True) if args.qemu else None, args.measure)
