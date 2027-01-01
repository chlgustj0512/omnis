"""Check the production ELF against the board, then optionally boot it in QEMU."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from itertools import accumulate
import json
from pathlib import Path
import re
import socket
import struct
import subprocess
from tempfile import TemporaryDirectory
from time import monotonic

from check_refactor import ROOT, SHOP, digest, named, read, run, sub

EX = ROOT / "examples"
SCORE = EX / "rv64/연속득점.omni"
GCD = EX / "rv64/나머지.omni"
BYTE = EX / "numbers/한칸.omni"
UART = EX / "systems/독립실행.omni"
BASE = 0x80000000
HEADER = 4096
EBREAK = 0x00100073
TARGET = "--rv64-virt"
BLOCK = "--uart-block"
CASES = """1 함수 중단
1-1 입력 이번값 종류:무부호정수<8>
1-2 출력 무부호정수<8>
1-3 조건 값:(이번값 = 99)
1-3-1 참일때
1-3-1-1 변수 수 종류:정수 값:(42 % 0)
1-3-1-2 반환 이번값
1-3-2 거짓일때
1-3-2-1 반환 이번값

2 함수 한계
2-1 출력 정수
2-2 반환 (9223372036854775807 + 1)

3 함수 확인
3-1 출력 결과<무부호정수<8>,글자>
3-2 상수 밝기 종류:무부호정수<8> 값:250
3-3 반환 (밝기 + 1)

4 함수 깊이
4-1 출력 정수
4-2 반환 깊이()

5 함수 미정
5-1 출력 논리
5-2 반환 논리.모름

6 함수 글
6-1 출력 글자
6-2 반환 "확인"

7 함수 부호
7-1 입력 수 종류:부호정수<8>
7-2 출력 부호정수<8>
7-3 반환 수

8 함수 수신
8-1 입력 수 종류:무부호정수<8>
8-2 출력 정수
8-3 반환 0

9 함수 반복초과
9-1 출력 정수
9-2 변수 합 종류:정수 값:0
9-3 반복 방식:정해진횟수 횟수:1000001
9-3-1 바꾸기 대상:합 값:(합 + 1)
9-4 반환 합

10 함수 최솟값
10-1 출력 정수
10-2 반환 (-9223372036854775808)

11 함수 최댓값
11-1 출력 무부호정수<64>
11-2 반환 18446744073709551615

12 함수 이진
12-1 출력 판정
12-2 반환 거짓

13 함수 음수반복
13-1 출력 정수
13-2 반복 방식:정해진횟수 횟수:(-1)
13-2-1 반환 1
13-3 반환 0
"""


def boot(qemu, image, data, status, *, options=(), wait_for=b"", max_output=None, one_instruction=False):
    accel = "tcg,one-insn-per-tb=on" if one_instruction else "tcg"
    cmd = [qemu, "-machine", "virt", "-accel", accel, "-m", "64M", "-smp", "1",
           "-bios", "none", "-kernel", image.name, "-display", "none", "-monitor", "none",
           "-nic", "none", "-no-reboot"]
    limit = max_output or max(64, len(data))
    # A Windows TCP reset on exit can discard the unread tail of the UART.
    # For output only, a pipe preserves those bytes after QEMU exits.
    if not data and not wait_for:
        with ThreadPoolExecutor(1) as reader, subprocess.Popen(
                [*cmd, "-serial", "stdio", *options], cwd=image.parent, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                out = reader.submit(proc.stdout.read, limit + 1).result(timeout=20)
                assert len(out) <= limit, (image, limit)
                code = proc.wait(timeout=5)
                stderr = proc.stderr.read()
                assert code == status and not stderr, (image, code, out[:80], stderr)
                return out
            finally:
                if proc.poll() is None:
                    proc.kill()

    # The Windows stdio backend may consume a single byte from a pipe.
    # Use a local serial cable, no guest NIC, no disks and no guest firmware.
    with socket.socket() as cable:
        cable.bind(("127.0.0.1", 0))
        cable.listen(1)
        port = cable.getsockname()[1]
        cmd += ["-chardev", f"socket,id=uart,host=127.0.0.1,port={port},nodelay=on",
                "-serial", "chardev:uart", *options]
        out = bytearray()
        deadline = monotonic() + (60 if len(data) == 65536 else 20)
        with subprocess.Popen(cmd, cwd=image.parent, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                cable.settimeout(15)
                with cable.accept()[0] as uart:
                    uart.settimeout(10)
                    sent = not wait_for
                    if data and sent:
                        uart.sendall(data)
                    while True:
                        remaining = deadline - monotonic()
                        if remaining <= 0:
                            raise TimeoutError(image.name)
                        uart.settimeout(remaining)
                        try:
                            chunk = uart.recv(4096)
                        except ConnectionResetError:
                            # Windows can reset the connection at guest shutdown.
                            # Always check the exit code AND the complete response.
                            break
                        if not chunk:
                            break
                        out.extend(chunk)
                        assert len(out) <= limit
                        if not sent and wait_for in out:
                            uart.sendall(data)
                            sent = True
                    assert sent, (image.name, wait_for, out[:160])
                code = proc.wait(timeout=5)
            finally:
                if proc.poll() is None:
                    proc.kill()
                stdout, stderr = proc.communicate()
            assert code == status and not stdout and not stderr, (image, code, out[:80], stdout, stderr)
        return bytes(out)


def inspect(path, report, block, inputs):
    image = path.read_bytes()
    size = len(image) - HEADER
    assert report["target"] == "rv64-virt" and report["profile"] == "omnis-virt/1"
    assert report["bytes"] == len(image) and report["sha256"] == digest(path)
    assert report["uartBlock"] == block and report["inputs"] == inputs
    assert report["base"] == BASE and 0 < size <= 1 << 20 and not size % 4
    assert BASE + size <= report["stackBase"] == BASE + (2 << 20)
    assert 64 * 2032 + 16 <= report["stackBytes"] == 128 << 10
    header = struct.pack("<16sHHIQQQIHHHHHH", b"\x7fELF\x02\x01\x01", 2, 243, 1, BASE,
                         64, 0, 0, 64, 56, 1, 0, 0, 0)
    segment = struct.pack("<IIQQQQQQ", 1, 5, HEADER, BASE, BASE, size, size, HEADER)
    assert image[:HEADER] == (header + segment).ljust(HEADER, b"\0")
    cursor = BASE
    ranges = report["ranges"]
    for row in ranges:
        assert row["start"] == cursor < row["end"] and not row["end"] % 4
        cursor = row["end"]
    assert cursor == BASE + size and ranges[0]["kind"] == "startup"
    assert BASE < report["faultHandler"] < ranges[0]["end"]
    words = struct.unpack_from(f"<{size//4}I", image, HEADER)
    assert EBREAK not in words and 0x73 not in words
    return words


def check_body(exe, source, args, board, words, report):
    """Every board guard must instead jump to this image's fault handler.
    No other emitted function instruction should have changed."""
    run(exe, "build", source, board, "--rv64", *args)
    mapping = json.loads(run(exe, "map-rv64", source, *args))
    offset = mapping["functions"][0]["start"] - mapping["base"]
    old = board.read_bytes()[HEADER+offset:]
    start = report["ranges"][0]["end"]
    new = words[(start-BASE)//4:]
    assert len(old) == len(new) * 4
    for i, (insn,) in enumerate(struct.iter_unpack("<I", old)):
        if insn != EBREAK:
            assert new[i] == insn
            continue
        jump = new[i]
        assert jump & 4095 == 9 << 7 | 0x6f  # jal x9
        delta = ((jump >> 31) << 20 | (jump & 0xff000) |
                 (jump >> 20 & 1) << 11 | (jump >> 21 & 1023) << 1)
        if delta >= 1 << 20:
            delta -= 1 << 21
        assert start + i * 4 + delta == report["faultHandler"]


def suite(exe, home, qemu):
    cases = home / "cases.omni"
    cases.write_text(CASES, encoding="utf8")
    package = home / "gcd.ons"
    run(exe, "pack", package, GCD)
    app = home / "shop.omni"
    app.write_text("""1 함수 주함수
1-1 출력 정수
1-2 반환 (가격::정산(기준::기본값()) + 가격::차감(원가:10,할인:4) - 별도::차감(원가:10,할인:4))
""", encoding="utf8")
    libs = [SHOP/"가.ons", SHOP/"나.ons"]
    lock = SHOP/"가게.lock"
    link = ["--lock", lock, "--library", libs[0], "--library", libs[1]]
    before = {p: digest(p) for p in [GCD, SCORE, BYTE, UART, cases, package, app, lock, *libs]}
    builds = boots = denied = comparisons = 0

    def build(source, args=(), block=0, inputs=0):
        nonlocal builds, comparisons
        builds += 1
        image = home / f"guest{builds}.elf"
        flags = [TARGET, *args]
        if block:
            flags.extend([BLOCK, str(block)])
        info = json.loads(run(exe, "build", source, image, *flags, "--stats"))
        words = inspect(image, info, block, inputs)
        copy = image.with_suffix(".copy.elf")
        other = json.loads(run(exe, "build", source, copy, *flags))
        assert "ranges" not in other and other["sha256"] == digest(copy) == digest(image)
        if not block:
            check_body(exe, source, args, image.with_suffix(".board.elf"), words, info)
            comparisons += 1
        return image, info

    def execute(image, data=b"", status=0):
        nonlocal boots
        boots += 1
        return boot(qemu, image, data, status)

    for source, args, tag, value, printed in [
        (SCORE, [], 0, 140, "140"), (GCD, [], 0, 21, "21"),
        (GCD, ["음수"], 0, -2, "-2"), (GCD, ["최솟값"], 0, 0, "0"),
        (UART, [], 7, 131, "131"), (BYTE, ["포화예제"], 7, 255, "255"),
        (app, link, 0, 24, "24"),
        (EX/"circuits/한자리덧셈.omni", [], 0x41, 2, "0b10"),
        (EX/"circuits/패드방향.omni", [], 8, -1, "성공(-1)"),
        (cases, ["최솟값"], 0, -(1 << 63), "-9223372036854775808"),
        (cases, ["최댓값"], 7, (1 << 64)-1, "18446744073709551615"),
        (cases, ["이진"], 1, 0, "거짓"),
        (BYTE, [], 9, None, '실패("E_RANGE")'),
        (cases, ["확인"], 9, 251, "성공(251)"), (cases, ["미정"], 2, 2, "모름")
    ]:
        image, info = build(source, args)
        if source == app:
            ids = {named(read(lib), "차감")["id"] for lib in libs}
            actual = [row["id"] for row in info["ranges"]
                      if row["kind"] == "frame" and row["function"] == "차감"]
            assert len(actual) == len(ids) == 2 and set(actual) == ids
        board = image.with_suffix(".board.elf")
        assert run(exe, "run", source, *args) == printed
        assert run(exe, "verify-rv64", board, source, *args) == printed
        run(exe, "run-rv64", image, error="E_RV_FILE")
        if qemu:
            expected = (f"OMNIS FAIL {tag:02x} E_RANGE\n" if value is None else
                        f"OMNIS OK {tag:02x} {value % (1 << 64):016x}\n")
            assert execute(image) == expected.encode(), (source, args)

    for source, entry, code, fault in [
        (package, "잘못된계산", 10, "E_ZERO_DIVIDE"),
        (cases, "음수반복", 4, "E_DOMAIN"),
        (cases, "한계", 3, "E_RV_RANGE"), (cases, "깊이", 5, "E_RESOURCE"),
        (cases, "반복초과", 5, "E_RESOURCE")
    ]:
        image, info = build(source, [entry])
        run(exe, "verify-rv64", image.with_suffix(".board.elf"), source, entry, error=fault)
        if qemu:
            raw = execute(image, status=code)
            match = re.fullmatch(rb"OMNIS ERR ([0-9a-f]{2}) ([0-9a-f]{16})\n", raw)
            assert match and int(match[1], 16) == code, raw
            pc = int(match[2], 16)
            row, = (r for r in info["ranges"] if r["start"] <= pc < r["end"])
            assert row["kind"] == "statement" and row["function"] == entry, row
            if source == package:
                doc = read(package)
                target, = (n for n in sub(doc, named(doc, entry)) if n["kind"] == "return")
                assert row["id"] == target["id"], row
                assert target["attributes"]["value"] == ["binary", "%", ["integer", "17"], ["integer", "0"]]

    raw = bytes(range(256))
    seq = bytes(reversed(raw)) + b"\x00\x01\xff"
    for source, entry, arity, data, result, code in [
        (UART, "대문자", 1, b"z", b"Z", 0),
        (UART, "대문자", 1, raw, raw.upper(), 0),
        (UART, "누적합", 2, seq, bytes(n % 256 for n in accumulate(seq)), 0),
        (cases, "중단", 1, b"abc", b"ab", 10)
    ]:
        image, info = build(source, [entry], len(data), arity)
        if qemu:
            assert execute(image, data, code) == result, entry
    assert run(exe, "run", UART, "누적합", "--arg", 255, "--arg", 2) == "1"
    assert run(exe, "run", UART, "대문자", "--arg", 122) == "90"
    image, _ = build(UART, ["누적합"], 65536, 2)
    if qemu:
        data = raw * 256
        assert execute(image, data) == bytes(n % 256 for n in accumulate(data))
    saved = digest(image)
    run(exe, "build", SCORE, image, TARGET, error="E_IO")
    assert digest(image) == saved

    def reject(source, *args, error="E_ARGUMENT", suffix=".elf"):
        nonlocal denied
        dest = home / ("rejected" + suffix)
        run(exe, "build", source, dest, *args, error=error)
        assert not dest.exists()
        denied += 1

    reject(UART, TARGET, suffix=".bin", error="E_RV_FILE")
    reject(app, TARGET, *link[:-2], error="E_IMPORT")
    reject(UART, TARGET, "대문자", error="E_ENTRY")
    reject(UART, TARGET, BLOCK, "1", error="E_VIRT_UART")
    reject(cases, TARGET, "글", error="E_VIRT_TYPE")
    for name in ("부호", "수신"):
        reject(cases, TARGET, name, BLOCK, "2", error="E_VIRT_UART")
    for bad in ("0", "-1", "1.0", "65537", "1e4", "9999999999999999999999999"):
        reject(UART, TARGET, "대문자", BLOCK, bad)
    for flag in ("--exact", "--exact-opt", "--exact-small", "--rv64", TARGET):
        reject(UART, TARGET, flag)
    reject(UART, TARGET, "--require-region", "주함수")
    reject(UART, TARGET, "대문자", BLOCK, "2", BLOCK, "2")
    reject(UART, BLOCK, "2")
    assert all(digest(p) == d for p, d in before.items())
    assert (builds, comparisons, denied) == (25, 20, 21)
    assert boots == (builds if qemu else 0)
    print(f"독립 실행 ELF {builds}건 재현, 기존 보드 대조 {comparisons}건, 거부 {denied}건과 기존 파일 보존, "
          + (f"QEMU 독립 부팅 {boots}건 통과" if qemu else "QEMU 미지정, 부팅 미실시"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--qemu", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        suite(args.exe.resolve(strict=True), Path(folder),
              args.qemu.resolve(strict=True) if args.qemu else None)
