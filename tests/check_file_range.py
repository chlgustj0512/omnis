"""Portable positions, bounded consumption, retry and partial 16-bit samples."""
import argparse
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from check_binary_stream import declarations, fmt, pcm, riff
from check_common_semantics import DISK, FILE, ICOUNT, MAX, TARGET, TRACE, device, guest, options, pack, pack_disk
from check_refactor import ROOT, digest, run
from check_target import inspect as preview
from check_virt_channels import ok
from check_virt_file import ERROR, error_result, some, with_reader
from check_virt_records import read_word
from test_channels import choose, fn, match

LIB = ROOT / "src/stdlib/binary/파일구간.ons"
APP = ROOT / "examples/media/구간표본.omni"
LOCK = APP.with_name("파일구간.lock")
LINKS = "--lock", LOCK, "--library", LIB
AUDIO = "녹음네표본"
ROW = "지형첫줄"
RESULT = "결과<표본상태,글자>"
SOURCE = [("data0", "file.source")]


def sample_state(start, length, prefix, audio):
    """Compute progress and the saved low/high byte independently of the program."""
    size = len(prefix)
    assert size <= length
    total = sum(n for n, in struct.iter_unpack("<h" if audio else ">H", prefix[:size - size % 2]))
    carry = f"있음({prefix[-1]})" if size % 2 else "없음"
    return (f"표본상태(구간: 파일구간::진행(시작위치: {start}, 다음위치: {start+size}, 끝위치: {start+length}), "
            f"앞바이트: {carry}, 합: {total}, 녹음: {'참' if audio else '거짓'})")


def check_package(exe, work):
    repacked = work / "fresh.ons"
    run(exe, "pack", repacked, LIB.with_suffix(".omni"))
    assert declarations(exe, repacked) == declarations(exe, LIB)
    lock = work / "fresh.lock"
    run(exe, "lock", lock, LIB, "파일구간", "파일구간")
    assert lock.read_bytes() == LOCK.read_bytes()
    bad = work / "stale.obc"
    run(exe, "build", APP, bad, "--lock", lock, "--library", repacked, error="E_IMPORT")
    assert not bad.exists()


class Trial:
    def __init__(self, exe, work, qemu):
        self.exe, self.work, self.qemu = exe, work, qemu
        self.boots = self.tested = 0

    def build(self, name, entry, program):
        self.entry = entry
        self.images = {}
        if isinstance(program, Path):
            source = program
        else:
            source = self.work / f"{name}.omni"
            source.write_bytes(program.encode())
        self.obc = self.work / f"{name}.obc"
        run(self.exe, "build", source, self.obc, *LINKS)
        checked = self.work / f"{name}-again.obc"
        run(self.exe, "build", source, checked, *LINKS, "--recheck-libraries")
        assert self.obc.read_bytes() == checked.read_bytes()
        for target in (FILE, DISK):
            image = self.work / f"{name}{target}.elf"
            flags = TARGET, target, entry, TRACE, *LINKS
            info = json.loads(run(self.exe, "build", source, image, *flags, "--stats"))
            assert preview(self.exe, source, *flags)["sha256"] == digest(image) == info["sha256"]
            self.images[target] = image, info

    def test(self, data, expected, *, failure=None, limit=None, host_only=False, runner=None, peak=None):
        self.tested += 1
        raw = self.work / f"data{self.tested}.bin"
        raw.write_bytes(data)
        label = (f'성공(실패(실행실패("{failure}")))' if failure else f"성공(성공({expected}))")
        flags = [] if limit is None else ["--chunk-bytes", limit]
        args = self.obc, self.entry, "--read-file", raw, *flags
        observed = run(runner or self.exe, "run", *args)
        assert observed == label, (self.obc.name, data[:12], limit, observed, label)
        rows = [json.loads(line) for line in run(runner or self.exe, "trace-tasks", *args).splitlines()]
        assert rows[-1]["value"] == label
        if limit is not None:
            assert rows[-1]["chunkPeakBytes"] <= limit
            if peak is not None:
                assert rows[-1]["chunkPeakBytes"] == peak, rows[-1]
        if self.qemu and not host_only:
            assert limit is None and runner is None
            for target, (image, info) in self.images.items():
                blob = self.work / f"in{self.tested}{target}.bin"
                assert (pack if target == FILE else pack_disk)(raw, blob) == len(data)
                opts = options(blob) if target == FILE else (*ICOUNT, *device(blob.name))
                value, _ = guest(self.qemu, image, opts)
                assert digest(image) == info["sha256"]
                if failure:
                    want = "FAIL 08 EXEC E_RANGE" if failure == "E_RANGE" else error_result(info, failure)
                    if self.entry != "main":
                        want = "FAIL 10 " + want.removeprefix("FAIL 08 ")
                    assert value == want, (image, failure, value, want)
                elif isinstance(expected, int):
                    assert value == ok(8, expected), (image, value, expected)
                else:
                    assert value.startswith("OK 10 "), (image, value)
                    assert read_word(info, 0, int(value.split()[2], 16)) == expected, (image, expected)
                self.boots += 1
        assert raw.read_bytes() == data
        return [(r["offset"], r["bytes"]) for r in rows if r["event"] == "file-read-chunk"]


def chunk_request(length, offset=0, *, index=None):
    result = "return ok(file.chunk_length(item))" if index is None else some(
        f"file.chunk_at(item,{index})", "return ok(octet)", name="octet", none="return ok(-20)")
    return with_reader([match(f"file.read_chunk(r,{offset},{length})", ERROR, [some("v", result)])])


def chunk_limits(trial, fault):
    # The maximum is evaluated at run time. The same guest image must honour
    # different requested sizes and distinguish early EOF from a bad limit.
    read = match("파일.조각읽기(r,1,n+0)", ERROR, [some("v", "return ok(file.chunk_length(item))")])
    source = with_reader([match("file.byte_at(r,0)", ERROR, [some("first", read, name="n")], "first")])
    trial.build("dynamic-bound", "main", source)
    for n, available in [(0, 0), (0, 10), (1, 0), (1, 2), (3, 2), (3, 6), (255, 9000)]:
        size = min(n, available)
        reads = trial.test(bytes([n])+bytes(available), size or -10, failure="length_range" if not n else None)
        assert reads == ([(1, size)] if n else []), reads
    for i, (at, length, expected, error) in enumerate([
        (-1, 0, None, "offset_range"), (MAX, 0, None, "length_range"),
        (0, -1, None, "length_range"), (MAX, MAX, -10, None),
        (510, 3, 3, None), (1, 4095, 4095, None), (1, 4096, 4096, None),
        (1, 4097, 4096, None), (1, MAX, 4096, None),
    ]):
        trial.build(f"bound{i}", "main", chunk_request(length, at))
        reads = trial.test(bytes(5000), expected, failure=error)
        assert reads == ([(at, max(0, expected))] if not error else []), reads

    for ix, expected in [(0, 0), (1, 255), (2, -20)]:
        trial.build(f"index{ix}", "main", chunk_request(2, 511, index=ix))
        assert trial.test(bytes(511)+b"\0\xff\x99", expected) == [(511, 2)]
    trial.build("budget", "main", chunk_request(3))
    for limit in (49, 50, 51, 4144):
        size = min(limit-48, 3)
        reads = trial.test(bytes(5000), size, limit=limit, host_only=True, peak=size+48)
        assert reads == [(0, size)], reads
    trial.test(b"", -10, limit=0, host_only=True, peak=0)
    trial.test(b"abc", None, failure="chunk_budget", limit=0, host_only=True, peak=0)
    if fault:
        trial.test(b"abc", None, failure="read_failed", runner=fault, host_only=True)
    trial.build("invalid-before-budget", "main", chunk_request(0))
    assert not trial.test(b"x", None, failure="length_range", limit=0, host_only=True, peak=0)


def entry_cost(seed, exe, work):
    """Separate the historical entry debit from an instruction mismatch."""
    from entry_budget import obc_entry
    from test_files import OPEN, entry

    raw = work / "entry.bin"
    raw.write_bytes(b"ab")
    for bound, length in (("", 2), (",1", 1)):
        chunk = some(f"propagate(file.read_chunk(r,0{bound}))",
                     "return ok(file.chunk_length(item))", none="return ok(0)")
        body = fn(1, "body", [("inputFile", "file.source")], "result<integer,file.error>", [OPEN, chunk])
        for n, debit in ((0, 8), (999980, 10)):
            stem = f"entry-{length}-{n}"
            src = work / f"{stem}.omni"
            src.write_bytes((body + entry("integer", extra=[f"loop mode:times count:{n}"])).encode())
            legacy, current = (work / f"{stem}-{name}.obc" for name in ("seed", "current"))
            run(seed, "build", src, legacy)
            run(exe, "build", src, current)
            assert obc_entry(legacy.read_bytes(), debit) == obc_entry(current.read_bytes(), 0)
            args = "main", "--read-file", raw
            expected = f"성공(성공({length}))"
            for runner in (seed, exe):
                assert run(runner, "run", current, *args) == expected
                if n:
                    run(runner, "run", legacy, *args, error="E_RESOURCE")
                else:
                    assert run(runner, "run", legacy, *args) == expected
            assert run(exe, "run", src, *args) == expected
    print("조각 읽기 · 두 입력과 세 입력의 준비 비용 및 실행 한도 교차 대조")


def watch_position(seed, work):
    """A third expression must not steal the observed slot from the offset."""
    from test_file_sites import forms, fixed_id

    raw = work / "where.bin"
    raw.write_bytes(b"123456")
    for i, maximum in enumerate(("size0", "size0+1", "size0*2+1")):
        name = f"watch{i}"
        source = with_reader(["const where0 value:1", "const size0 value:2",
                              match(f"file.read_chunk(r,where0,{maximum})", ERROR,
                                    [some("v", "return ok(file.chunk_length(item))")])])
        src, pkg, obc = forms(seed, work, name, source)
        for field in (1, 2):
            selector = fixed_id(f"{name}/0/2-3-2-{field}")
            for path in (src, pkg, obc):
                selection = ("--slot", header["functionId"], str(header["slot"])) if path == obc else (selector,)
                trace = run(seed, "trace-value", path, *selection, "main", "--read-file", raw)
                header, *events = map(json.loads, trace.splitlines())
                reads = [event for event in events if event["event"] == "file-read"]
                assert events[-1]["fileObservations"] == len(reads) == int(field == 1), events
                if reads:
                    size = (2, 3, 5)[i]
                    assert reads[0]["offset"] == 1 and reads[0]["maximum"] == str(size)
                    assert reads[0]["bytes"] == size


def chunk_formats(exe, work, previous=None):
    from hashlib import sha256

    src = work / "wire.omni"
    raw = work / "wire.bin"
    raw.write_bytes(b"012345")
    for i, (length, error) in enumerate([("true", "E_TYPE"), ("none", "E_TYPE"), ("0,1", "E_SYNTAX")]):
        src.write_bytes(chunk_request(length).encode())
        bad = work / f"bad{i}.obc"
        run(exe, "build", src, bad, error=error)
        assert not bad.exists()
    src.write_bytes(chunk_request(1).encode())
    pkg = work / "wire.ons"
    obc = work / "wire.obc"
    run(exe, "pack", pkg, src)
    run(exe, "build", src, obc)
    args = "main", "--read-file", raw
    for path in (src, pkg, obc):
        assert run(exe, "run", path, *args) == "성공(성공(1))"
    for lang, call in (("ko", "파일.조각읽기"), ("en", "file.read_chunk")):
        shown = run(exe, "show", pkg, "--lang", lang)
        assert call+"(r,0,1)" in shown
        view = work / f"{lang}.omni"
        view.write_bytes(shown.encode())
        assert run(exe, "run", view, *args) == "성공(성공(1))"
    # The new instruction has its own tag. Recompute the checksum so the
    # decoder has to detect a missing stack operand or an unknown opcode.
    payload = obc.read_bytes()[:-64]
    tag = bytes((31 | 32, 45-31))
    assert payload.count(tag) == 1
    for opcode in (40, 46):
        altered = payload.replace(tag, bytes((tag[0], opcode-31)))
        bad = work / f"tag{opcode}.obc"
        bad.write_bytes(altered + sha256(altered).hexdigest().encode())
        run(exe, "run", bad, *args, error="E_OBC")

    # Integers wider than the guest can represent stay exact on Windows.
    src.write_bytes(chunk_request(MAX+1).encode())
    assert run(exe, "run", src, *args) == "성공(성공(6))"
    run(exe, "build", src, work/"too-wide.elf", TARGET, FILE, "main", TRACE, error="E_RV_RANGE")
    if previous:
        run(previous, "run", obc, *args, error="E_OBC")
        src.write_bytes(with_reader([match("file.read_chunk(r,0)", ERROR,
                                          [some("v", "return ok(file.chunk_length(item))")])]).encode())
        before, after = work/"old.obc", work/"new.obc"
        run(previous, "build", src, before)
        run(exe, "build", src, after)
        assert before.read_bytes() == after.read_bytes()
        for runner in (previous, exe):
            assert run(runner, "run", after, *args) == "성공(성공(6))"


def compare_windows(exe, work):
    """Same two adjacent blocks and checksum, four different read policies."""
    from check_virt_file import ARG
    from test_files import entry
    raw = work / "adjacent.bin"
    data = bytes(range(256))*32
    raw.write_bytes(data)
    for size in (4, 2048):
        checksum = 0
        for byte in data[:size*2]:
            checksum = (checksum*31 + byte) % 65521
        for reuse in (False, True):
            for bounded in (False, True):
                ops = ["const r value:propagate(file.open_read(inputFile))",
                       "var pos type:integer value:0", "var total type:integer value:0"]
                count = 1 if reuse else 2
                width = size*2 if reuse else size
                for n in range(count):
                    cap = f",{width}" if bounded else ""
                    ops.append(f"const part{n} value:propagate(file.read_chunk(r,{width*n}{cap}))")
                # Keep the two independent chunks live until both reads have
                # succeeded. A short read must not silently change the result.
                for n in range(2):
                    step = some("file.chunk_at(c,pos)", "set target:total value:(total*31+item)%65521",
                                none="return ok(-20)")
                    loop = (f"loop mode:times count:{size}\n@-1 " + step.replace("@", "@-1")
                            + "\n@-2 set target:pos value:pos+1")
                    if n and not reuse:
                        ops.append("set target:pos value:0")
                    ops.append(some(f"part{0 if reuse else n}", loop, "c"))
                source = fn(2, "body", ARG, "result<integer,file.error>", ops+["return ok(total)"])
                source += entry("integer", "file.error", budget=",1000000")
                name = f"plan-{size}-{int(reuse)}-{int(bounded)}"
                src = work/f"{name}.omni"
                image = src.with_suffix(".obc")
                src.write_bytes(source.encode())
                run(exe, "build", src, image)
                args = image, "main", "--read-file", raw, "--chunk-bytes", 16384, "--task-quantum", 65536
                value = run(exe, "run", *args)
                rows = [json.loads(line) for line in run(exe, "trace-tasks", *args).splitlines()]
                last = rows[-1]
                assert last["value"] == value == f"성공(성공({checksum}))"
                reads = [(r["offset"], r["bytes"]) for r in rows if r["event"] == "file-read-chunk"]
                assert reads == [(n*width, width if bounded else 4096) for n in range(count)], reads
                total = sum(length for _, length in reads)
                assert last["chunkPeakBytes"] == total+48*count, last
                print(f"인접 구간 · {size}×2 재사용={int(reuse)} 한도={int(bounded)} "
                      f"호출={count} 전달={total} 보관={last['chunkPeakBytes']} "
                      f"명령={last['dispatches']} 결과={checksum}")


def media(trial):
    for audio, entry in [(True, AUDIO), (False, ROW)]:
        trial.build("audio" if audio else "row", entry, APP)
        for values in ([0, -32768, 32767, -1], [1, 0, -1, 257]) if audio else (
                [0, 65535, 256, 7], [256, 255, 0, 32768]):
            data = struct.pack("<4h" if audio else ">4H", *values)
            whole = riff(fmt(), pcm(data + b"\xaa\x55")) if audio else b"P5\n4 2\n65535\n" + data + bytes(8)
            start = 44 if audio else 13
            assert whole[start:start+8] == data
            expected = sample_state(start, 8, data, audio)
            # Bytes from the following sample or row must not enter the sum.
            for suffix in (b"", whole[start+8:], b"\xff" * 4097):
                reads = trial.test(whole[:start+8] + suffix, expected)
                assert reads == [(start, 8)], reads
            for budget in (49, 50, 51, 55, 4144):
                reads = trial.test(whole, expected, limit=budget, host_only=True)
                pos = start
                for offset, actual in reads:
                    assert offset == pos and 0 < actual <= min(budget-48, start+8-pos), reads
                    pos += min(actual, start + 8 - pos)
                assert pos == start+8
            trial.test(whole, None, limit=0, host_only=True, failure="chunk_budget")
            for n in (0, 1, 3, 7):
                reads = trial.test(whole[:start+n], None, failure="E_RANGE_EOF")
                assert reads[-1] == (start+n, 0), reads


def sample_program(start, length, audio, pause=None, resume=False, saved=None):
    """Run a prefix in its own scope, optionally handing only the checkpoint to a fresh reader."""
    initial = saved or f"propagate(시작(위치:{start},길이:{length},녹음:{'참' if audio else '거짓'}))"
    ops = ["const init0 value:" + initial]
    action = ("마치기(표:r,이전:init0)" if pause is None else f"이어읽기(표:r,이전:init0,최대:{pause})")
    first = match("file.open_read(data0)", ERROR, ["return " + action], "r")
    source = APP.read_text("utf8") + "\n" + fn(11, "first0", SOURCE, RESULT, [*ops, first])
    entry = ["const h value:propagate(task.scope(first0(data0:data0)))"]
    if resume:
        source += fn(12, "next0", SOURCE + [("prev", "표본상태")], RESULT, [
            match("file.open_read(data0)", ERROR, ["return 마치기(표:r,이전:prev)"], "r")])
        entry.append(match("task.wait(h)", ["return ok(err(e))"], [
            "const again value:propagate(task.scope(next0(data0:data0,prev:v)))",
            "return ok(task.wait(again))"]))
    else:
        entry.append("return ok(task.wait(h))")
    return source + fn(13, "sample0", SOURCE, "result<result<표본상태,task_reason<text>>,task.start_error>", entry)


def checkpoints(trial):
    for audio in (True, False):
        mode = "pcm" if audio else "map"
        data = b"\x00\x80\x00\xff\xfe\x7f\x00\x00"
        whole = b"x" + data + b"\x91" * 11
        trial.build(mode+"-prefix", "sample0", sample_program(1, 8, audio, 3))
        for n in (1, 2, 3, 8):
            trial.test(whole[:1+n], sample_state(1, 8, data[:min(n, 3)], audio))
        trial.build(mode+"-resume", "sample0", sample_program(1, 8, audio, 3, True))
        expected = sample_state(1, 8, data, audio)
        reads = trial.test(whole, expected)
        assert reads == [(1, 3), (4, 5)], reads
        trial.test(whole, expected, host_only=True, limit=49)
        for n in (3, 7):
            reads = trial.test(whole[:1+n], None, failure="E_RANGE_EOF")
            assert reads[-1] == (1+n, 0), reads
        # One partial sample is carried across tasks. The second read must
        # cross a complete 4096-byte chunk too, without first consuming the suffix.
        data = bytes(range(256))*16 + b"\x80\xff\x01\x80"
        trial.build(mode+"-long", "sample0", sample_program(1, len(data), audio, 3, True))
        reads = trial.test(b"x" + data + b"\xbb\x44", sample_state(1, len(data), data, audio))
        assert reads == [(1, 3), (4, 4096), (4100, 1)], reads
        # Exercise the default child budget in one task, with every signed
        # sample taking the negative path. Do not increase the budget to pass.
        data = b"\xff"*4098
        trial.build(mode+"-single", "sample0", sample_program(1, len(data), audio))
        reads = trial.test(b"x"+data, sample_state(1, len(data), data, audio))
        assert reads == [(1, 4096), (4097, 2)], reads
    trial.build("empty", "sample0", sample_program(MAX, 0, False))
    assert not trial.test(b"", sample_state(MAX, 0, b"", False))
    trial.build("incomplete", "sample0", sample_program(0, 3, False))
    assert not trial.test(b"abcd", None, failure="E_SAMPLE_LENGTH")


def retry(trial):
    # The caller decides what to keep. On premature EOF it can still return
    # its last successful checkpoint, even if that contains one byte of zero.
    step = "이어읽기(표:r,이전:prev,최대:3)"
    caught = match(step, [choose('why="E_RANGE_EOF"', "return ok(prev)", "return err(why)")],
                   ['return err("unexpected_progress")'], ok="changed", err="why")
    source = APP.read_text("utf8") + "\n" + fn(11, "save0", SOURCE, RESULT, [
        "const init0 value:propagate(시작(위치:1,길이:8,녹음:참))",
        match("file.open_read(data0)", ERROR, [
            "const prev value:propagate(이어읽기(표:r,이전:init0,최대:8))", caught], "r")])
    source += fn(12, "sample0", SOURCE, "result<result<표본상태,task_reason<text>>,task.start_error>", [
        "const h value:propagate(task.scope(save0(data0:data0)))", "return ok(task.wait(h))"])
    trial.build("retry", "sample0", source)
    data = b"\x00\x80\x00\xff\xfe\x7f\xab\x00"
    for n in range(1, 8):
        reads = trial.test(b"x"+data[:n], sample_state(1, 8, data[:n], True))
        assert reads == [(1, n), (1+n, 0)], reads


def saved_states(trial):
    # Public fields can be copied independently. Validate even a "finished"
    # snapshot and never start consuming data from an inconsistent one.
    for i, (start, at, end, carry, pause, error) in enumerate([
        (9, 6, 6, False, None, "E_RANGE_STATE"),
        (1, 4, 3, True, 3, "E_RANGE_STATE"),
        (1, 1, 2, False, None, "E_SAMPLE_LENGTH"),
        (2, 3, 4, False, 3, "E_SAMPLE_STATE"),
        (0, 1, 2, False, None, "E_SAMPLE_STATE"),
        (1, 1, 3, True, 3, "E_SAMPLE_STATE"),
        (1, 3, 3, True, None, "E_SAMPLE_STATE"),
        (0, 2, 4, False, None, "E_RANGE"),
    ]):
        state = f"파일구간::진행(시작위치:{start},다음위치:{at},끝위치:{end})"
        pending = "있음(전파(무부호정수<8>.담기(0)))" if carry else "없음"
        total = MAX if error == "E_RANGE" else 0
        saved = f"표본상태(구간:{state},앞바이트:{pending},합:{total},녹음:거짓)"
        trial.build(f"saved{i}", "sample0", sample_program(start, end-start, False, pause, saved=saved))
        reads = trial.test(b"ab\x00\x01", None, failure=error)
        assert reads == ([(2, 2)] if error == "E_RANGE" else []), reads


def bounds(trial, fault):
    def build(name, statements, first=0, length=2, state=None, error=ERROR):
        current = state or f"propagate(파일구간::준비(시작:{first},길이:{length}))"
        body = [f"const pos value:{current}",
                match("파일구간::미리읽기(표:r,현재:pos)", error, statements, "part")]
        trial.build(name, "main", with_reader(body))

    length = "return 파일구간::길이(받은:part)"
    build("available", [length])
    assert trial.test(b"abcd", 2) == [(0, 4)]
    assert trial.test(b"x", 1) == [(0, 1)]
    assert trial.test(b"", None, failure="E_RANGE_EOF") == [(0, 0)]
    trial.test(b"abc", None, failure="chunk_budget", limit=0, host_only=True)
    if fault:
        trial.test(b"abc", None, failure="read_failed", host_only=True, runner=fault)
        build("os-code", [length], error=[some("file.os_code(e)", "return ok(item)")])
        trial.test(b"abc", 87, host_only=True, runner=fault)

    for i, (start, size, reason) in enumerate([
        (-1, 1, "E_RANGE"), (0, -1, "E_RANGE"), (MAX, 1, "E_RANGE"),
        (MAX-1, 1, "E_RANGE_EOF"), (MAX, 0, None),
    ]):
        build(f"edge{i}", [length], start, size)
        reads = trial.test(b"x", 0, failure=reason)
        assert reads == ([(MAX-1, 0)] if reason == "E_RANGE_EOF" else []), reads
    for i, (a, b, c) in enumerate([(5, 4, 7), (2, 4, 3)]):
        build(f"invalid{i}", [length], state=f"파일구간::진행(시작위치:{a},다음위치:{b},끝위치:{c})")
        assert not trial.test(b"abcdefgh", None, failure="E_RANGE_STATE")
    for i, ix in enumerate((-1, 0, 1, 2, MAX)):
        build(f"access{i}", [some(f"파일구간::바이트(받은:part,순번:{ix})", "return ok(item)")])
        trial.test(b"\0\xffEXTRA", {0: 0, 1: 255}.get(ix, -10))
        if ix == 1:
            trial.test(b"\0", -10)
            trial.test(b"\0\xff", -10, limit=49, host_only=True)

    def advance(at, count):
        return f"propagate(파일구간::반영(현재:{at},받은:part,처리한수:{count}))"

    for i, n in enumerate((-1, 0, 1, 2, 3, MAX)):
        build(f"commit{i}", ["const saved value:" + advance("pos", n),
                              "return ok(정수.넓히기(saved.다음위치))"])
        trial.test(b"abcdefgh", n, failure=None if 0 < n <= 2 else "E_RANGE_COUNT")
        if n == 2:
            trial.test(b"a", None, failure="E_RANGE_COUNT")
            trial.test(b"abc", None, failure="E_RANGE_COUNT", limit=49, host_only=True)
    build("stale", ["const saved value:" + advance("pos", 1),
                    "const lost value:" + advance("saved", 1), "return ok(정수.넓히기(lost.다음위치))"])
    trial.test(b"abc", None, failure="E_RANGE_STALE")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--fault-exe", type=Path)
    parser.add_argument("--qemu", type=Path)
    parser.add_argument("--seed", type=Path)
    parser.add_argument("--previous", type=Path, help="runner predating bounded chunks")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        test = Trial(args.exe.resolve(strict=True), Path(tmp), args.qemu and args.qemu.resolve(strict=True))
        if args.seed:
            seed = args.seed.resolve(strict=True)
            entry_cost(seed, test.exe, test.work)
            watch_position(seed, test.work)
        check_package(test.exe, test.work)
        chunk_formats(test.exe, test.work, args.previous and args.previous.resolve(strict=True))
        chunk_limits(test, args.fault_exe and args.fault_exe.resolve(strict=True))
        compare_windows(test.exe, test.work)
        media(test)
        retry(test)
        saved_states(test)
        checkpoints(test)
        bounds(test, args.fault_exe and args.fault_exe.resolve(strict=True))
        print(f"파일 구간 · Windows {test.tested}건, " + (f"기기 부팅 {test.boots}건" if test.qemu else "기기 미검증"))
