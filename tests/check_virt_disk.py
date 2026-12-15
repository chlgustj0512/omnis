"""Run OMNIS on a real emulated block device with a bounded guest cache."""
import argparse
from pathlib import Path
import json
import re
import struct
from tempfile import TemporaryDirectory

from check_refactor import digest, run
from check_virt import EX, TARGET, boot
from check_virt_channels import check_image, ok
from check_virt_tasks import ICOUNT, TRACE
from check_virt_file import (ARG, EXAMPLE, GREETING, NO_SCOPE, after_scope, at, byte,
                             cancel_source, checksum, compare, error_result, inputs, some)
from check_virt_file import stress as transfer_stress
from test_channels import fn, match
from test_files import entry
from virt_disk import LIMIT, PAGE, SECTOR, device, pack

LENGTH = EX / "files/파일길이.omni"
DISK = "--disk-in"
TRANSFERS = "trace:virtio_blk_handle_read"


def requests(log):
    return [(int(s), int(n)) for s, n in re.findall(
        rb"sector (\d+) nsectors (\d+)", log.read_bytes())]


def counts(rows):
    record, = [row for row in rows if row.startswith("OMNIS DISK ")]
    values = [int(v, 16) for v in record.split()[2:]]
    assert len(values) == 5
    return values


def competing(cancel):
    reader = fn(1, "read0", [("r", "file.reader"), ("ix", "integer")], "result<integer,file.error>", [
        "const b value:propagate(file.byte_at(r,ix))", some("b", "return ok(item)")])
    if cancel:
        work = ["const accepted value:task.cancel(h)", match("task.wait(h)", [
            match("file.byte_at(r,4096)", ['return err("read")'], [some("v", "return ok(item)")])],
            ["return ok(-50)"], "gone", "reason")]
    else:
        both = match("task.wait(k)", ['return err("right")'], ["return ok(left0*256+right0)"], "right0", "reason2")
        work = [match("task.start(read0(r:r,ix:4096))", ['return err("start")'], [
            match("task.wait(h)", ['return err("left")'], [both], "left0", "reason")], "k", "te2")]
    body = fn(2, "body", ARG, "result<integer,text>", [
        match("file.open_read(inputFile)", ['return err("open")'], [
            match("task.start(read0(r:r,ix:0))", ['return err("start")'], work, "h", "te")], "r", "oe")])
    return reader + body + entry("integer", "text")


def unaligned():
    return compare("=").replace("file.read_chunk(r,0)", "file.read_chunk(r,1)").replace(
        "file.read_chunk(r,4096)", "file.read_chunk(r,4097)")


def saved_chunk():
    # Delay the first use past four rotations of the reading task's cache.
    reads = [f"const ignored{k} value:propagate(file.byte_at(r,{k*PAGE}))" for k in range(1, 17)]
    body = fn(1, "body", ARG, "result<integer,file.error>", [
        "const r value:propagate(file.open_read(inputFile))",
        "const kept value:propagate(file.read_chunk(r,0))", *reads,
        some("kept", some("file.chunk_at(c,1)", "return ok(item)"), "c")])
    return body + entry("integer")


def large_file(path, pages):
    # Page-specific data, streamed on the host as well. Include a partial
    # last page and no sentinel inside the user's file.
    with path.open("xb") as stream:
        for index in range(pages):
            stream.write(struct.pack("<I", index) + b"x" * (PAGE - 4))
        stream.write(b"Z")
    return pages * PAGE + 1


def suite(exe, home, qemu, stress=False):
    builds = normal = boots = denied = 0

    def build(source, us=100):
        nonlocal builds
        builds += 1
        image = home / f"disk{builds}.elf"
        if isinstance(source, str):
            src = image.with_suffix(".omni")
            src.write_bytes(source.encode())
            name = "main"
        else:
            src, name = source, "주함수"
        original = digest(src)
        flags = (TARGET, DISK, name, "--slice-us", us, TRACE)
        info = json.loads(run(exe, "build", src, image, *flags, "--stats"))
        again = image.with_suffix(".again.elf")
        assert json.loads(run(exe, "build", src, again, *flags)) == {k: v for k, v in info.items() if k != "ranges"}
        assert digest(image) == digest(again) == info["sha256"] and digest(src) == original
        assert "fileIn" not in info and info["diskIn"] == dict(
            slot=1, format="omdisk/1", readOnly=True, limitBytes=1 << 51,
            chunkBytes=4096, lengthBits=13, base=0x81000000, controlBytes=4096, cacheBytes=262144)
        check_image(image, info)
        return src, image, info

    def guest(case, blob, want, *, slow=False, record=False):
        nonlocal boots
        _, image, info = case
        opts = device(blob.name)
        if slow:
            opts = tuple(arg.replace(",file=", ",throttling.iops-total=10,file=") for arg in opts)
        if record:
            log = image.with_suffix(".trace")
            opts += ("-d", TRANSFERS, "-D", log.name)
        rows = boot(qemu, image, b"", 0, options=(*ICOUNT, *opts), max_output=32768).decode().splitlines()
        boots += 1
        assert [s for s in rows if s.startswith("OMNIS TASK ")] == [f"OMNIS TASK 01 {want}"], (image, rows[-10:])
        reads, errors, parks, other, shared = counts(rows)
        assert reads >= errors and parks >= reads and digest(image) == info["sha256"]
        if record:
            trace = requests(log)
            assert trace[0] == (0, 1) and len(trace) == reads + 1
            assert all(n == 9 and s % 9 == 1 for s, n in trace[1:])
        return rows

    def check(case, data, value, *, levels=2, record=False):
        nonlocal normal
        src, _, _ = case
        normal += 1
        raw, blob = home / f"sample{normal}.dat", home / f"input{normal}.raw"
        raw.write_bytes(data)
        assert pack(raw, blob) == len(data)
        assert blob.stat().st_size == (1 + 9 * ((len(data) + PAGE - 1) // PAGE)) * SECTOR
        b = type(value) is bool
        text = ("참" if value else "거짓") if b else str(value)
        assert run(exe, "run", src, "--read-file", raw) == "성공(" * levels + text + ")" * levels
        before = digest(blob)
        rows = guest(case, blob, ok(1 if b else 8, value), record=record) if qemu else []
        assert digest(blob) == before and raw.read_bytes() == data
        return blob, rows

    size_case = build(LENGTH)
    pages = 65536 if stress else 16384
    raw, image = home / "large.dat", home / "large.raw"
    size = large_file(raw, pages)
    assert size > 64 * 1024**2 and pack(raw, image) == size
    assert image.stat().st_size == (1 + 9 * (pages + 1)) * SECTOR
    assert run(exe, "run", LENGTH, "--read-file", raw) == f"성공(성공({size}))"
    normal += 1
    if qemu:
        rows = guest(size_case, image, ok(8, size), record=True)
        assert counts(rows) == [pages + 1, 0, pages + 1, 0, 0]
        log = requests(size_case[1].with_suffix(".trace"))
        assert log[1:] == [(1 + 9*k, 9) for k in range(pages + 1)]
        print(f"기기 디스크 · 메모리 64 MiB, 원본 {size:,}바이트, 본문 읽기 {pages+1:,}회와 장치 기록 일치")
    last = build(at(size-1, 0))
    assert run(exe, "run", last[0], "--read-file", raw) == "성공(성공(90))"
    normal += 1
    if qemu:
        guest(last, image, ok(8, 90), record=True)
        assert requests(last[1].with_suffix(".trace")) == [(0, 1), (1 + 9*pages, 9)]
    if stress:
        transfer_stress(exe, home, qemu, flag=DISK, prepare=pack,
                        attach=lambda path: (*ICOUNT, *device(path.name)))
        return

    transfer = build(EXAMPLE)
    schema, = transfer[2]["records"]["types"]
    assert schema["bits"] == 65 and schema["fields"][0]["kind"] == "fileChunk"
    for n in (0, 1, 4095, 4096, 4097, 8193, 16401):
        data = inputs(n)
        _, rows = check(transfer, data, checksum(data), record=True)
        if qemu:
            chunks = (n+4095)//4096
            record, = [r for r in rows if r.startswith("OMNIS CHANNEL ")]
            assert [int(x, 16) for x in record.split()[2:7]] == [1, 3, chunks+1, 0, chunks+1]
            assert counts(rows)[:2] == [chunks, 0] and counts(rows)[4] == chunks
    valid, _ = check(transfer, GREETING.read_bytes(), 42040)
    check(build(NO_SCOPE), b"", True, levels=1)
    check(build(byte(1 << 32)), b"abc", -10)
    check(build(after_scope()), inputs(4096) + b"\xff", 272, levels=1)
    check(build(cancel_source()), inputs(4097), True)
    retained = build(saved_chunk())
    saved, _ = check(retained, inputs(PAGE*16+1), 47)
    if qemu:
        # QEMU blkdebug. Arm the fault well after the first page was
        # delivered. Only an actual second read of that page can fail.
        config = home / "reload.ini"
        rules = "".join(f'[set-state]\nevent = "read_aio"\nstate = "{i}"\nnew_state = "{i+1}"\n\n'
                        for i in range(1, 9))
        config.write_bytes((rules + '[inject-error]\nevent = "read_aio"\nstate = "9"\n'
                            'sector = "1"\nerrno = "5"\nonce = "on"\n').encode())
        log = home / "reload.trace"
        flags = device(f"blkdebug:{config.name}:{saved.name}")
        _, program, report = retained
        site, = [s for s in report["channels"]["sites"] if s["operation"] == "file.chunk_at"]
        failure = boot(qemu, program, b"", 6, options=(*ICOUNT, *flags, "-d", TRANSFERS, "-D", log.name),
                       max_output=32768)
        assert failure.endswith(f"OMNIS ERR DISK_VALUE {site['pc']:016x}\n".encode())
        assert b"OMNIS TASK " not in failure
        assert requests(log) == [(0, 1)] + [(1 + 9*k, 9) for k in range(17)] + [(1, 9)]
        boots += 1
        denied += 1
    for index, want in [(-1, -20), (0, 209), (1, 0), (4095, 162), (4096, -20)]:
        check(build(at(4095, index)), inputs(8192), want)
    compare_case = build(unaligned())
    check(compare_case, inputs(8193), True)
    check(compare_case, inputs(8192) + b"Y", False)
    check(compare_case, inputs(8192), False)

    workers, _ = check(build(competing(False), 1000000), b"R"+bytes(4095)+b"Z", 0x525a)
    if qemu:
        for cancel in (False, True):
            # Limit device throughput so the second task gets a turn before
            # the pending request completes. Never depend on host wall time.
            case = build(competing(cancel), 1000000)
            rows = guest(case, workers, ok(8, 90 if cancel else 0x525a), slow=True)
            reads, errors, parks, other, _ = counts(rows)
            assert (reads, errors) == (2, 0) and parks > reads and other > 0
            if cancel:
                assert "OMNIS CANCEL" + " 0000000000000001" * 3 in rows

        # Bad pages fail at the point of access. They never turn into EOF
        # or poison an unrelated read of the first page.
        raw2 = home / "partial.dat"
        raw2.write_bytes(b"X" + bytes(PAGE))
        two = home / "two.raw"
        pack(raw2, two)
        original = two.read_bytes()
        bad = home / "changed.raw"
        for pos in (10*SECTOR, 10*SECTOR+8, 11*SECTOR):
            changed = bytearray(original)
            changed[pos] ^= 1
            bad.write_bytes(changed)
            rows = guest(size_case, bad, error_result(size_case[2], "read_failed"), record=True)
            assert counts(rows)[:2] == [2, 1]
            denied += 1
        first = build(byte(0))
        rows = guest(first, bad, ok(8, 88), record=True)
        assert counts(rows)[:2] == [1, 0]
        rows = guest(transfer, bad, error_result(transfer[2], "read_failed"))
        assert counts(rows)[:2] == [2, 1]

        def refuse(flags):
            nonlocal boots, denied
            assert boot(qemu, size_case[1], b"", 6, options=(*ICOUNT, *flags)) == b"OMNIS ERR DISK_INPUT\n"
            boots += 1
            denied += 1

        refuse(())
        refuse(("-global", "virtio-mmio.force-legacy=true", *device(valid.name)[2:]))
        refuse([v.replace("readonly=on", "readonly=off") for v in device(valid.name)])
        refuse((*device(valid.name), "-drive", f"if=none,id=two,format=raw,readonly=on,file={two.name}",
                "-device", "virtio-blk-device,drive=two"))
        too_big = struct.pack("<QQ", LIMIT+1, (LIMIT+1) ^ ((1 << 64)-1))
        for data in (bytes(SECTOR), original[:-SECTOR], original + bytes(SECTOR),
                     original[:16] + bytes(8) + original[24:], original[:8] + too_big + original[24:]):
            bad.write_bytes(data)
            refuse(device(bad.name))

    for src, opts, reason in [
            (LENGTH, [DISK, "주함수", DISK, "주함수"], "E_ARGUMENT"),
            (LENGTH, [DISK, "주함수", "--file-in", "주함수"], "E_ARGUMENT"),
            (LENGTH, ["--file-in", "주함수", DISK, "주함수"], "E_ARGUMENT"),
            (size_case[0], [DISK, "길이재기", "--task", "주함수"], "E_ENTRY")]:
        refused = home / "invalid.elf"
        before = digest(src)
        run(exe, "build", src, refused, TARGET, *opts, error=reason)
        assert not refused.exists() and digest(src) == before
        denied += 1
    before = digest(valid)
    try:
        pack(GREETING, valid)
    except FileExistsError:
        denied += 1
    else:
        raise AssertionError("replaced an existing disk")
    assert before == digest(valid)
    assert (builds, normal, denied, boots) == ((18, 24, 18, 41) if qemu else (15, 24, 5, 0))
    print(f"읽기 전용 디스크 · 실행 파일 {builds}개 재현, 일반 실행 {normal}건, 거부 {denied}건, "
          + (f"QEMU 부팅 {boots}건" if qemu else "기기 미지정"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--qemu", type=Path)
    cli.add_argument("--stress", action="store_true")
    args = cli.parse_args()
    if args.stress and not args.qemu:
        cli.error("--stress에는 --qemu가 필요합니다.")
    with TemporaryDirectory() as folder:
        suite(args.exe.resolve(strict=True), Path(folder), args.qemu.resolve(strict=True) if args.qemu else None,
              args.stress)
