"""Boot the existing file transfer unchanged, then check reads, lifetime and refusal."""
import argparse
import json
import random
import re
from pathlib import Path
import struct
import sys
from tempfile import TemporaryDirectory

from check_refactor import digest, run
from check_virt import BASE, EX, HEADER, TARGET, boot
from check_virt_channels import check_image, ok
from check_virt_tasks import ICOUNT, TRACE
from check_virt_input import ICOUNT as SERIAL_CLOCK, EXAMPLE as SERIAL, INPUT, READ
from test_channels import fn, match
from test_file_chunks import EXAMPLE, cancel_source, checksum, inputs
from test_files import entry

sys.path.insert(0, str(EX.parent / "src/tools"))
from virt_file import LIMIT, loader, pack

ARG = [("inputFile", "file.source")]
GREETING = EX / "files/인사.txt"
FILE = "--file-in"
OPEN = "file.open_read(inputFile)"
ERROR = ["return err(file.error_code(e))"]
NO_SCOPE = fn(1, "main", ARG, "result<boolean,text>", [
    match(OPEN, ['return ok(file.error_code(e) = "scope_required")'], ["return ok(false)"])])
OTHER = fn(10, "other", [], "integer", ["return 31"])


def some(expr, yes, name="item", none="return ok(-10)"):
    return (f"대조 값:{expr}\n@-1 경우 패턴:없음\n@-1-1 {none}\n@-2 경우 패턴:있음({name})"
            f"\n@-2-1 {yes.replace('@', '@-2-1')}")


def with_reader(statements, output="integer"):
    return fn(2, "body", ARG, f"result<{output},text>", [
        match(OPEN, ['return err(file.error_code(oe))'], statements, "r", "oe")]) + entry(output, "text")


def byte(offset):
    return with_reader([match(f"file.byte_at(r,{offset})", ERROR, [some("v", "return ok(item)")])])


def at(offset, index):
    lookup = some(f"file.chunk_at(c,{index})", "return ok(item)", none="return ok(-20)")
    return with_reader([match(f"file.read_chunk(r,{offset})", ERROR, [some("v", lookup, "c")])])


def compare(op):
    missing = 'return err("missing")'
    second = some("other", f"return ok(first {op} second)", "second", missing)
    read = match("file.read_chunk(r,4096)", ['return err(file.error_code(ce))'], [second], "other", "ce")
    first = some("v", read, "first", missing)
    return with_reader([match("file.read_chunk(r,0)", ERROR, [first])], "boolean")


def after_scope():
    # The presence bit lies at bit 63. The offset and length travel through
    # the second word of a ticket. Access happens after the producer exits.
    packet = "1 record Box\n1-1 field mark type:unsigned<63>\n1-2 field part type:option<file.chunk>\n"
    body = fn(2, "body", ARG, "result<Box,text>", [
        match(OPEN, ['return err(file.error_code(oe))'], [
            match("file.read_chunk(r,4096)", ERROR, ["return ok(Box(mark:17,part:v))"])], "r", "oe")])
    value = some("file.chunk_at(c,0)", "return ok(item + integer.widen(v.mark))", none="return ok(-20)")
    main = fn(3, "main", ARG, "result<integer,text>", [
        match("task.scope(body(inputFile:inputFile))", ['return err("start")'], [
            match("task.wait(child)", ['return err("read")'], [some("v.part", value, "c")])], "child", "other")])
    return packet + body + main


def child_read():
    body = fn(1, "child", [("lease", "file.reader")], "result<integer,text>", [
        match("file.byte_at(lease,1)", ERROR, [some("v", "return ok(item)")])])
    return body + with_reader([
        match("task.start(child(lease:r))", ['return err("start")'], [
            match("task.wait(t)", ['return err("wait")'], ["return ok(v)"])], "t", "te")])


def no_os_error():
    check = some("file.os_code(e)", "return ok(false)", none='return ok(file.error_code(e) = "offset_range")')
    return with_reader([match("file.read_chunk(r,-1)", [check], ["return ok(false)"])], "boolean")


def typed_error():
    return fn(1, "body", ARG, "result<integer,file.error>", [
        "const r value:propagate(file.open_read(inputFile))",
        "const b value:propagate(file.byte_at(r,-1))", "return ok(100)"]) + entry("integer")


def error_result(info, code):
    symbol, = [s["symbol"] for s in info["channels"]["literals"] if s["text"] == code]
    return f"FAIL 08 EXEC TEXT {symbol:016x}"


def options(blob):
    return (*ICOUNT, "-device", loader(blob.name))


def scan(chunk, size):
    read = "file.chunk_at(c,pos)" if chunk else "propagate(file.byte_at(r,pos))"
    step = some(read, "set target:total value:(total * 31 + item) % 65521")
    loop = (f"loop mode:times count:{size}\n@-1 " + step.replace("@", "@-1")
            + "\n@-2 set target:pos value:pos + 1")
    if chunk:
        loop = some("propagate(file.read_chunk(r,0))", loop, "c")
    return fn(1, "body", ARG, "result<integer,file.error>", [
        "const r value:propagate(file.open_read(inputFile))",
        "var pos type:integer value:0", "var total type:integer value:0",
        loop, "return ok(total)"]) + entry("integer")


def measure(exe, home, qemu):
    from check_virt_records import execution_counts
    for size in (1, 96):
        raw, blob = home / f"sample{size}.dat", home / f"sample{size}.bin"
        data = inputs(size)
        raw.write_bytes(data)
        assert pack(raw, blob) == size
        for chunk in (False, True):
            mode = "chunk" if chunk else "byte"
            src = home / f"{mode}{size}.omni"
            src.write_bytes(scan(chunk, size).encode())
            image = src.with_suffix(".elf")
            info = json.loads(run(exe, "build", src, image, TARGET, FILE, "main",
                                  "--slice-us", 1000000, "--stats"))
            check_image(image, info)
            value = checksum(data)
            assert run(exe, "run", src, "--read-file", raw) == f"성공(성공({value}))"
            counts = [execution_counts(qemu, image, info, value, boot_options=options(blob))
                      for _ in range(3)]
            print(json.dumps(dict(mode=mode, size=size, checksum=value, bytes=info["bytes"], samples=counts)))


def stress(exe, home, qemu, *, flag=FILE, prepare=pack, attach=options):
    # Vary scheduling and rendezvous independently. The same data must
    # arrive once, in order, followed by exactly one end envelope.
    rng = random.Random(20261216)
    sizes = [0, 1, 2, 255, 256, 4095, 4096, 4097, 8192, 8193, 12287, 12289]
    sizes.extend(rng.randrange(1, 20000) for _ in range(12))
    samples = [rng.randbytes(size) for size in sizes]
    total = 0
    for direct in (False, True):
        mode = "direct" if direct else "buffer"
        source = EXAMPLE.read_text(encoding="utf8")
        if direct:
            assert source.count("연결.열기<") == 1
            source = source.replace("연결.열기<", "channel.direct<")
        src = home / f"{mode}.omni"
        src.write_bytes(source.encode())
        images = []
        for us in (100, 1000000):
            image = home / f"{mode}{us}.elf"
            info = json.loads(run(exe, "build", src, image, TARGET, flag, "주함수", "--slice-us", us, "--stats", TRACE))
            check_image(image, info)
            images.append(image)
        for index, data in enumerate(samples):
            raw, blob = home / f"{mode}{index}.dat", home / f"{mode}{index}.bin"
            raw.write_bytes(data)
            assert prepare(raw, blob) == len(data)
            value = checksum(data)
            assert run(exe, "run", src, "--read-file", raw) == f"성공(성공({value}))"
            for image in images:
                rows = boot(qemu, image, b"", 0, options=attach(blob), max_output=65536).decode().splitlines()
                assert f"OMNIS TASK 01 {ok(8, value)}" in rows, (image, index, rows[-8:])
                counts, = [r for r in rows if r.startswith("OMNIS CHANNEL ")]
                used, created, sent, handed, read, _ = [int(x, 16) for x in counts.split()[2:]]
                assert used == 1 and created == 3 and sent + handed == read == (len(data)+4095)//4096 + 1
                assert (sent if direct else handed) == 0
                total += 1
    assert total == 96
    print(f"파일 조각 · 입력 {len(samples)}개, 전달 2종, 전환 간격 2종, 기기 결과 {total}건")


def suite(exe, home, qemu):
    builds = normal = boots = rejected = 0

    def build(source, other=False, serial=False):
        nonlocal builds
        builds += 1
        image = home / f"file{builds}.elf"
        if isinstance(source, str):
            src = image.with_suffix(".omni")
            src.write_bytes((source + (OTHER if other else "")).encode())
        else:
            src = source
        name = "주함수" if src == EXAMPLE or serial else "main"
        original = digest(src)
        extra = [INPUT, READ] if serial else ["--task", "other"] if other else []
        flags = [TARGET, *extra, FILE, name, "--slice-us", 100, TRACE]
        info = json.loads(run(exe, "build", src, image, *flags, "--stats"))
        repeat = image.with_suffix(".again.elf")
        assert json.loads(run(exe, "build", src, repeat, *flags)) == {k: v for k, v in info.items() if k != "ranges"}
        assert digest(image) == digest(repeat) == info["sha256"] and digest(src) == original
        check_image(image, info)
        assert info["fileIn"] == dict(slot=2 if extra else 1, format="omfile/1", base=0x81000000,
                                      limitBytes=16777216, chunkBytes=4096, lengthBits=13)
        return src, image, info

    def check(case, data, expected, *, levels=2):
        nonlocal normal, boots
        src, image, info = case
        normal += 1
        raw, blob = home / f"source{normal}.dat", home / f"in{normal}.bin"
        raw.write_bytes(data)
        assert pack(raw, blob) == len(data)
        is_bool = type(expected) is bool
        value = ("참" if expected else "거짓") if is_bool else str(expected)
        if isinstance(expected, str):
            want = error_result(info, "offset_range")
        else:
            value = "성공(" * levels + value + ")" * levels
            want = ok(1 if is_bool else 8, expected)
        assert run(exe, "run", src, "--read-file", raw) == value, (src, value)
        assert raw.read_bytes() == data and digest(image) == info["sha256"]
        if qemu:
            rows = boot(qemu, image, b"", 0, options=options(blob), max_output=16384).decode().splitlines()
            boots += 1
            slot = info["fileIn"]["slot"]
            tasks = [f"OMNIS TASK 01 {ok(0, 31)}"] if slot == 2 else []
            tasks.append(f"OMNIS TASK {slot:02x} {want}")
            assert [r for r in rows if r.startswith("OMNIS TASK ")] == tasks, (src, tasks, rows[-8:])
            if src == EXAMPLE:
                counts, = [r for r in rows if r.startswith("OMNIS CHANNEL ")]
                used, created, sent, direct, received, _ = [int(x, 16) for x in counts.split()[2:]]
                assert (used, created, direct) == (1, 3, 0)
                assert sent == received == (len(data)+4095)//4096 + 1
        return blob

    example = build(EXAMPLE)
    schema, = example[2]["records"]["types"]
    field, = schema["fields"]
    assert (schema["bits"], field["kind"], field["presence"]) == (38, "fileChunk", 1)
    for size in (0, 1, 4095, 4096, 4097, 8193, 16385):
        data = inputs(size)
        check(example, data, checksum(data))
    assert checksum(GREETING.read_bytes()) == 42040
    valid = check(example, GREETING.read_bytes(), 42040)
    # File and live serial input belong to different task roots.
    receiver = SERIAL.read_text(encoding="utf8").split("\n\n")[0]
    receiver = re.sub("^1", "6", receiver, flags=re.MULTILINE)
    joined = EXAMPLE.read_text(encoding="utf8") + "\n" + receiver + "\n"
    _, joint, info = build(joined, serial=True)
    assert info["uartIn"]["slot"] == 1
    if qemu:
        flags = (*SERIAL_CLOCK, "-device", loader(valid.name))
        for wire in (b"ABC", b"\0\xff\0"):
            rows = boot(qemu, joint, wire, 0, options=flags, max_output=16384).decode().splitlines()
            assert [r for r in rows if r.startswith("OMNIS TASK ")] == [
                f'OMNIS TASK 01 {ok(8, int.from_bytes(wire, "big"))}', f"OMNIS TASK 02 {ok(8, 42040)}"]
            boots += 1
    check(build(NO_SCOPE), b"", True, levels=1)
    check(build(child_read()), b"\0\xff", 255)
    check(build(cancel_source()), inputs(4097), True)
    check(build(no_os_error()), b"", True)
    check(build(typed_error()), b"abc", '성공(실패(실행실패(파일위치범위밖)))')

    delayed = build(after_scope())
    check(delayed, inputs(4096), -10, levels=1)
    check(delayed, inputs(4096) + b"\xff", 272, levels=1)
    mixed = build(byte(0), other=True)
    check(mixed, b"\xff", 255)
    check(mixed, b"", -10)
    check(build(byte(-1)), b"abc", '성공(실패(실행실패("offset_range")))')
    check(build(byte(1 << 32)), b"abc", -10)
    for offset, index, want in [(0, -1, -20), (0, 0, 0), (0, 1, 255), (0, 2, -20),
                                (0, 1 << 32, -20), (1, 0, 255), (2, 0, -10)]:
        check(build(at(offset, index)), b"\0\xff", want)
    check(build(at(LIMIT-1, 0)), bytes(LIMIT-1) + b"\xfe", 254)

    # On Windows this request can fail in the OS before an EOF response.
    # A bounded in-memory file has no host error to report. Keep this case
    # separate from the paired runs instead of claiming identical outcomes.
    src, image, _ = build(byte((1 << 63)-1))
    big_offset = run(exe, "run", src, "--read-file", GREETING)
    assert big_offset in ('성공(실패(실행실패("read_failed")))', "성공(성공(-10))")
    if qemu:
        rows = boot(qemu, image, b"", 0, options=options(valid), max_output=16384).decode().splitlines()
        assert f"OMNIS TASK 01 {ok(8, -10)}" in rows
        boots += 1
    print(f"최대 위치 별도 검사 · 일반 실행 {big_offset}, 기기 " + ("파일 끝" if qemu else "미지정"))

    for op in ("=", "!="):
        both = build(compare(op))
        for data, same in [(inputs(8192), True), (inputs(8191) + b"\0", False), (inputs(8191), False)]:
            check(both, data, same == (op == "="))

    for src, flags, reason in [
            (OTHER, [FILE, "other"], "E_VIRT_FILE"),
            (NO_SCOPE, [FILE, "main", FILE, "main"], "E_ARGUMENT"),
            (NO_SCOPE, ["--task", "main"], "E_ENTRY"),
            (compare("=").replace("first = second", "v = other"), [FILE, "main"], "E_VIRT_FILE")]:
        source = home / "invalid.omni"
        source.write_bytes(src.encode())
        dest = home / "invalid.elf"
        run(exe, "build", source, dest, TARGET, *flags, error=reason)
        assert not dest.exists() and source.read_bytes() == src.encode()
        rejected += 1

    large, target = home / "large", home / "unused"
    with large.open("wb") as stream:
        stream.truncate(LIMIT + 1)
    before = digest(valid)
    for raw, dest, exception in [(large, target, ValueError), (GREETING, valid, FileExistsError)]:
        try:
            pack(raw, dest)
        except exception:
            rejected += 1
        else:
            raise AssertionError("invalid pack accepted")
    assert not target.exists() and digest(valid) == before

    if qemu:
        original = valid.read_bytes()
        bad = home / "broken.bin"
        for data in [None, bytes(8) + original[8:], original[:-1], original[:16],
                     original[:8] + struct.pack("<I", LIMIT+1) + original[12:],
                     original[:16] + b"X" + original[17:]]:
            if data is not None:
                bad.write_bytes(data)
            flags = ICOUNT if data is None else options(bad)
            assert boot(qemu, example[1], b"", 6, options=flags) == b"OMNIS ERR FILE_INPUT\n"
            boots += 1
            rejected += 1
        # Replace just the reader serial in a test copy, leaving the monitor
        # intact. A matching slot number is insufficient for a live reader.
        _, image, info = mixed
        pc, = [s["pc"] for s in info["channels"]["sites"] if s["operation"] == "file.byte_at"]
        raw = bytearray(image.read_bytes())
        off = HEADER + pc - BASE - 8
        assert struct.unpack_from("<I", raw, off)[0] == 0xe0513
        struct.pack_into("<I", raw, off, 0x00100513)  # serial 1 belongs to other
        fixture = home / "wrong-reader.elf"
        fixture.write_bytes(raw)
        lines = boot(qemu, fixture, b"", 0, options=options(valid), max_output=16384).decode().splitlines()
        assert f'OMNIS TASK 02 {error_result(info, "expired")}' in lines
        assert f"OMNIS TASK 01 {ok(0, 31)}" in lines
        assert digest(image) == info["sha256"]
        boots += 1
        rejected += 1
    assert (builds, normal, rejected, boots) == (22, 33, 13 if qemu else 6, 43 if qemu else 0)
    print(f"기기 파일 입력 · 실행 파일 {builds}개 재현, 일반 실행 {normal}건, 거부 {rejected}건, "
          + (f"QEMU 부팅 {boots}건" if qemu else "기기 미지정"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--qemu", type=Path)
    modes = cli.add_mutually_exclusive_group()
    modes.add_argument("--measure", action="store_true")
    modes.add_argument("--stress", action="store_true")
    args = cli.parse_args()
    if (args.measure or args.stress) and not args.qemu:
        cli.error("--measure와 --stress에는 --qemu가 필요합니다.")
    with TemporaryDirectory() as folder:
        check = measure if args.measure else stress if args.stress else suite
        check(args.exe.resolve(strict=True), Path(folder), args.qemu.resolve(strict=True) if args.qemu else None)
