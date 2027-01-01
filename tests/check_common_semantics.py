"""Observable contracts, independent expected values and explicit target limits.

A successful build or matching incorrect results cannot satisfy a row.
File helpers map a missing byte/chunk to -10 and a missing chunk item to -20.
Neither sentinel is a possible unsigned byte.
"""
import argparse
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from check_refactor import ROOT, digest, named, read, run, sub
from check_target import inspect as preview
from check_virt import TARGET, boot
from check_virt_channels import ok
from check_virt_disk import DISK, counts, device, pack as pack_disk
from check_virt_file import ERROR, FILE, at, byte, error_result, options, pack, some, with_reader
from check_virt_tasks import ICOUNT, TRACE
from test_channels import fn, match
from test_file_sites import forms

MAX = (1 << 63) - 1
DATA = b"\x00\xff"


def host(exe, work, name, program, expected, raw=None):
    paths = forms(exe, work, name, program)
    for path in paths:
        args = ["--read-file", raw] if raw else []
        observed = run(exe, "run", path, *args)
        assert observed == expected, (path, expected, observed)
    return paths[1]


def guest(qemu, image, flags, status=0):
    rows = boot(qemu, image, b"", status, options=flags, max_output=32768).decode().splitlines()
    tasks = [s for s in rows if s.startswith("OMNIS TASK ")]
    assert len(tasks) == 1 and tasks[0].startswith("OMNIS TASK 01 "), (image, rows[-10:])
    return tasks[0].removeprefix("OMNIS TASK 01 "), rows


def faults(exe, work):
    raw = work / "fault.dat"
    for name, data, code in [("zero", DATA, 87), ("max-byte", DATA, 30),
                             ("max-chunk", DATA, 30), ("one-left", b"abc", None)]:
        raw.write_bytes(data)
        value = run(exe, "run", work / (name + ".obc"), "--read-file", raw)
        if code is None:
            assert value == "성공(성공(123))", value
        else:
            assert value == '성공(실패(실행실패("read_failed")))', value
            op = "file.read_chunk" if name == "max-chunk" else "file.byte_at"
            offset = 0 if name == "zero" else MAX
            observe = some("file.os_code(e)", "return ok(item)")
            source = with_reader([match(f"{op}(r,{offset})", [observe], ["return ok(-20)"])])
            probe = work / (name + "-code.omni")
            probe.write_bytes(source.encode())
            assert run(exe, "run", probe, "--read-file", raw) == f"성공(성공({code}))"
    print("파일 경계 · 실제 읽기 실패, 길이 조회 실패 두 경로, 마지막 한 바이트 대조")


def optional_task_output(exe, work, qemu, entry, reason, program, exhaustive):
    paths = forms(exe, work, "optional-" + entry, program)
    declared = f"result<result<option<integer>,task_reason<{reason}>>,task.start_error>"
    images = {}
    for target in (FILE, DISK):
        flags = TARGET, target, entry, TRACE
        image = work / f"optional-{reason}{target}.elf"
        report = preview(exe, paths[1], *flags)
        # Absence cannot be inferred while the file is still unknown.
        checks = report["valueChecks"]
        assert checks["partial"] and checks["incompleteTasks"] == [1]
        assert checks["outcomes"] == [dict(kind="unknown", task=1)]
        info = json.loads(run(exe, "build", paths[1], image, *flags, "--stats"))
        assert report["sha256"] == digest(image) == info["sha256"]
        task, = info["tasks"]
        assert (task["stateEncoding"], task["stateTag"], task["result"]) == ("tag-word/1", 18, declared)
        images[target] = image, report["sha256"]
    data = work / "optional.dat"
    boots = 0
    values = range(256) if exhaustive else (0, 1)
    for index, n in enumerate([None, *values]):
        if n is None:
            payload, value, tag, word = b"", "없음", 1, 0
        else:
            payload, value, tag, word = bytes([n]), f"있음({n})", 0, n
        data.write_bytes(payload)
        for path in paths:
            assert run(exe, "run", path, "--read-file", data) == f"성공(성공({value}))"
        if qemu:
            for target, (image, expected) in images.items():
                blob = work / f"optional-{reason}{index}{target}.bin"
                assert (pack if target == FILE else pack_disk)(data, blob) == len(payload)
                opts = options(blob) if target == FILE else (*ICOUNT, *device(blob.name))
                result, _ = guest(qemu, image, opts)
                assert result == f"OK 12 {tag:016x} {word:016x}", (target, value, result)
                assert digest(image) == expected and data.read_bytes() == payload
                boots += 1
    print(f"작업 선택값 · {reason} · 빈 파일과 첫 바이트 {len(values)}종 구별, 기기 반환형 검사, 부팅 {boots}건")
    return boots


def runtime_boundary(exe, work, qemu):
    """Change only the input, keeping each executable and its site IDs fixed."""
    body = some("v", f"return ok({MAX} + item)")
    source = with_reader([match("file.byte_at(r,0)", ERROR, [body])])
    paths = forms(exe, work, "dynamic", source)
    doc = read(paths[1])
    site, = [n for n in doc["nodes"] if n["kind"] == "return" and
             n["attributes"]["value"][3][:2] == ["binary", "+"]]
    images = {}
    for target in (FILE, DISK):
        flags = TARGET, target, "main", TRACE
        image = work / ("dynamic" + target + ".elf")
        report = preview(exe, paths[1], *flags)
        hazard, = report["runtimeChecks"]
        # Which file byte will arrive is not known during compilation.
        extra = report["valueChecks"]
        assert not extra["failures"] and extra["partial"] and extra["incompleteTasks"] == [1]
        assert (hazard["operation"], hazard["reason"], hazard["condition"]) == (
            "+", "integer-range", "value-dependent")
        assert hazard["id"] == site["id"] and hazard["functionId"] == named(doc, "body")["id"]
        run(exe, "build", paths[1], image, *flags)
        assert report["sha256"] == digest(image)
        images[target] = image, report["sha256"], report["faultKey"], hazard

    boots = 0
    for name, data, value in (("empty", b"", -10), ("zero", b"\x00", MAX), ("one", b"\x01", MAX + 1)):
        raw = work / (name + ".dat")
        raw.write_bytes(data)
        for path in paths:
            assert run(exe, "run", path, "--read-file", raw) == f"성공(성공({value}))"
        if qemu:
            for target, (image, expected, key, hazard) in images.items():
                blob = work / (name + target + ".bin")
                packer = pack if target == FILE else pack_disk
                assert packer(raw, blob) == len(data)
                opts = options(blob) if target == FILE else (*ICOUNT, *device(blob.name))
                result, _ = guest(qemu, image, opts, 6 if value > MAX else 0)
                if value > MAX:
                    assert re.fullmatch(r"ERR 03 [0-9a-f]{16}", result), result
                    flags = TARGET, target, "main", TRACE
                    error = "OMNIS TASK 01 " + result
                    found = preview(exe, paths[1], *flags, "--fault", key, error)
                    assert found["fault"]["site"] == hazard and found["fault"]["task"] == 1
                    other = images[DISK if target == FILE else FILE][2]
                    preview(exe, paths[1], *flags, "--fault", other, error, error="E_FAULT_KEY")
                else:
                    assert result == ok(8, value), result
                assert digest(image) == expected
                boots += 1
        assert raw.read_bytes() == data
    return boots


def check_position_ranges(report, lib):
    # The call to the linked library fails before a second read for all
    # but two inputs. One-byte analysis must not guess that second read.
    package = read(lib)
    function = named(package, "계산")
    statements = {s["attributes"]["name"]: s for s in sub(package, function) if s["kind"] == "const"}
    values = report["valueChecks"]
    assert values["partial"] and not values["failures"]
    view = values["byteCases"]
    assert (view["returned"], view["rangeErrors"], view["failed"], view["unknown"]) == (254, 254, 0, 2)
    negative, unread, product = view["ranges"]
    assert [(r["first"], r["last"], r["step"]) for r in view["ranges"]] == [(0, 0, 1), (1, 2, 1), (3, 255, 1)]
    assert unread["outcome"] == "unknown" and "origin" not in unread and "error" not in unread
    for part, operation, site in [(negative, "checked", "순서칸"), (product, "*", "이동량")]:
        assert part["outcome"] == "return" and part["error"] == "E_RANGE"
        origin = part["origin"]
        assert origin["type"] == "unsigned<63>" and origin["operation"] == operation
        assert origin["functionId"] == function["id"] and origin["id"] == statements[site]["id"]


def dynamic_offsets(exe, work, qemu, exhaustive, links=()):
    """Distinguish bad file positions from arithmetic faults before any read."""
    protected = bool(links)
    mode = "checked" if protected else "plain"
    boots = 0
    for kind, op in [("byte", "byte_at"), ("chunk", "read_chunk")]:
        answer = "return ok(item)"
        if kind == "chunk":
            answer = some("file.chunk_at(item,0)", "return ok(octet)", "octet", "return ok(-20)")
        offset = (f"propagate(파일위치::계산(기준:0,순번:first-1,간격:{MAX}))" if protected
                  else f"(first - 1) * {MAX}")
        use = match(f"file.{op}(r,{offset})", ERROR, [some("v", answer)])
        program = with_reader([match("file.byte_at(r,0)", ['return err(file.error_code(problem))'],
                                     [some("head", use, "first", "return ok(-30)")], "head", "problem")])
        name = f"offset-{mode}-{kind}"
        if protected:
            source = work / (name + ".omni")
            source.write_bytes(program.encode())
            paths = [source.with_suffix(".obc")]
            run(exe, "build", source, paths[0], *links)
        else:
            paths = forms(exe, work, name, program)
            source = paths[1]
        images = {}
        for target in (FILE, DISK):
            image = work / f"{name}{target}.elf"
            flags = TARGET, target, "main", TRACE, *links
            info = json.loads(run(exe, "build", source, image, *flags, "--stats"))
            report = preview(exe, source, *flags)
            assert info["sha256"] == digest(image) == report["sha256"]
            if protected:
                check_position_ranges(report, links[links.index("--library")+1])
            images[target] = image, info, flags, report
        # At 0 the requested offset is negative. At 3 it is 2*MAX, beyond
        # the signed machine integer even before the second read is issued.
        invalid = "E_RANGE" if protected else "offset_range"
        cases = [(b"", -30), (b"\0", invalid), (b"\1", 1), (b"\2", -10), (b"\3", invalid)]
        if exhaustive:
            cases.extend((bytes([n]), invalid) for n in range(4, 256))
        for i, (payload, expected) in enumerate(cases):
            raw = work / f"{name}{i}.dat"
            raw.write_bytes(payload)
            want = (f'성공(실패(실행실패("{expected}")))' if isinstance(expected, str)
                    else f"성공(성공({expected}))")
            for path in paths:
                assert run(exe, "run", path, "--read-file", raw) == want, (path, payload)
            if qemu:
                for target, (image, info, flags, report) in images.items():
                    blob = work / f"{name}{i}{target}.bin"
                    assert (pack if target == FILE else pack_disk)(raw, blob) == len(payload)
                    opts = options(blob) if target == FILE else (*ICOUNT, *device(blob.name))
                    trap = not protected and bool(payload) and payload[0] >= 3
                    observed, _ = guest(qemu, image, opts, 6 if trap else 0)
                    if trap:
                        assert re.fullmatch(r"ERR 03 [0-9a-f]{16}", observed), observed
                        found = preview(exe, source, *flags, "--fault", report["faultKey"],
                                        "OMNIS TASK 01 " + observed)
                        hazard, = [r for r in report["runtimeChecks"] if r["operation"] == "*"]
                        assert hazard["condition"] == "value-dependent" and hazard["reason"] == "integer-range"
                        assert found["fault"]["site"] == hazard
                    elif expected == "E_RANGE":
                        assert observed == "FAIL 08 EXEC E_RANGE", observed
                    else:
                        value = error_result(info, expected) if isinstance(expected, str) else ok(8, expected)
                        assert observed == value, (image, payload, observed, value)
                    assert digest(image) == info["sha256"]
                    boots += 1
            assert raw.read_bytes() == payload
    print(f"실행 중 정한 위치 · {mode} · 빈 입력, 음수, 첫 위치, 최대 위치, 범위 초과의 바이트·조각 대조, 부팅 {boots}건")
    return boots


def file_positions(exe, work, qemu, exhaustive):
    """Exercise the shipped module and lock, including checked addition after a valid product."""
    from check_binary_stream import declarations

    lib = ROOT / "src/stdlib/binary/파일위치.ons"
    app = ROOT / "examples/files/레코드첫값.omni"
    lock = app.with_name("파일위치.lock")
    fresh = work / "position.ons"
    run(exe, "pack", fresh, lib.with_suffix(".omni"))
    assert declarations(exe, fresh) == declarations(exe, lib)
    run(exe, "lock", fresh.with_suffix(".lock"), lib, "파일위치", "파일위치")
    assert fresh.with_suffix(".lock").read_bytes() == lock.read_bytes()
    links = "--lock", lock, "--library", lib
    boots = dynamic_offsets(exe, work, qemu, exhaustive, links)
    obc = work / "records.obc"
    run(exe, "build", app, obc, *links)
    again = work / "rechecked.obc"
    run(exe, "build", app, again, *links, "--recheck-libraries")
    assert obc.read_bytes() == again.read_bytes()
    images = {}
    for target in (FILE, DISK):
        image = work / f"records{target}.elf"
        flags = TARGET, target, "주함수", TRACE, *links
        run(exe, "build", app, image, *flags)
        assert preview(exe, app, *flags)["sha256"] == digest(image)
        images[target] = image
    for i, (payload, byte_value) in enumerate([(b"", None), (b"\0\0", 0), (b"\1abcd", None),
                                               (b"\1abcd\xff", 255), (b"\2abcdefghZ", 90)]):
        raw = work / f"records{i}.dat"
        raw.write_bytes(payload)
        label = "없음" if byte_value is None else f"있음({byte_value})"
        assert run(exe, "run", obc, "--read-file", raw) == f"성공(성공({label}))"
        if qemu:
            for target, image in images.items():
                blob = work / f"records{i}{target}.bin"
                assert (pack if target == FILE else pack_disk)(raw, blob) == len(payload)
                opts = options(blob) if target == FILE else (*ICOUNT, *device(blob.name))
                value, _ = guest(qemu, image, opts)
                assert value == f"OK 12 {int(byte_value is None):016x} {byte_value or 0:016x}", value
                boots += 1

    for i, (base, index, stride, expected) in enumerate([
        (0, 0, 0, 0), (1, 2, MAX // 2, MAX), (1, 1, MAX, "E_RANGE"),
        (MAX, 0, MAX, MAX), (-1, 1, 1, "E_RANGE"), (0, 0, -1, "E_RANGE"),
    ]):
        expr = f"파일위치::계산(기준:{base},순번:{index},간격:{stride})"
        program = work / f"position{i}.omni"
        program.write_bytes(fn(1, "main", [], "result<integer,text>", ["return " + expr]).encode())
        image = program.with_suffix(".obc")
        run(exe, "build", program, image, *links)
        label = '실패("E_RANGE")' if expected == "E_RANGE" else f"성공({expected})"
        assert run(exe, "run", image) == label
        elf = image.with_suffix(".elf")
        run(exe, "build", program, elf, TARGET, "--task", "main", TRACE, *links)
        if qemu:
            value, _ = guest(qemu, elf, ICOUNT)
            assert value == ("FAIL 08 E_RANGE" if expected == "E_RANGE" else ok(8, expected)), value
            boots += 1
    return boots


def stored_board(exe, work):
    """Exercise the closed board path after taking the source out of reach."""
    from entry_budget import obc_entry
    from source_fixture import pin, fixed_id

    source, obj = work / "stored.omni", work / "stored.obc"
    source.write_bytes(pin(
        fn(1, "extra", [], "list<integer>", ["return [7,8,9]"]) +
        fn(2, "diff", [("x", "integer"), ("y", "integer")], "integer", ["return x-y"]) +
        fn(3, "main", [], "integer", ["return diff(y:23,x:800)"]) +
        fn(4, "third", [], "rational", ["return 1 / 3"]) +
        fn(5, "overflow", [], "integer", [f"return diff(y:-1,x:{MAX})"]),
        "stored", 0, False).encode())
    run(exe, "build", source, obj)
    ref, image = work / "reference.elf", work / "stored.elf"
    run(exe, "build", source, ref, "--rv64")
    assert preview(exe, source, "--rv64", "extra", error="E_RV_TYPE")["error"]["path"] == "1-1"
    source.rename(work / "stored.saved")
    original = obj.read_bytes()
    flags = "--from-obc", "--rv64"
    run(exe, "build", obj, image, *flags)
    assert image.read_bytes() == ref.read_bytes()
    assert preview(exe, obj, *flags)["sha256"] == digest(image)
    assert run(exe, "run", obj) == run(exe, "verify-rv64", image, obj, "--from-obc") == str(800-23)
    selected = json.loads(run(exe, "map-rv64", obj, "--from-obc"))["functions"]
    assert [f["name"] for f in selected] == ["diff", "main"]
    assert selected[0]["sites"][0]["id"] == fixed_id("stored/0/2-4")
    issue = preview(exe, obj, *flags, "extra", error="E_RV_TYPE")["error"]
    assert (issue["path"], issue["id"], issue["declaredType"]) == ("1", fixed_id("stored/0/1"), "list<integer>")
    failure = preview(exe, obj, *flags, "overflow")["valueChecks"]["failures"][0]
    assert failure["calls"][0]["integers"] == [{"slot": 0, "value": str(MAX)}, {"slot": 1, "value": "-1"}]
    exact = work / "third.bin"
    run(exe, "build", obj, exact, *flags, "third", "--exact-opt")
    assert run(exe, "verify-rv64", exact, obj, "third", "--from-obc", "--exact-opt") == "1/3"

    charged, broken = work / "charged.obc", work / "broken.obc"
    charged.write_bytes(obc_entry(original, 0, 1))
    assert run(exe, "run", charged) == "777"
    broken.write_bytes(original[:-1])
    for file, args, code in [(charged, flags, "E_RV_BUDGET"), (broken, flags, "E_OBC"),
                             (obj, (*flags, "diff"), "E_ENTRY"), (obj, (*flags, "--lock", "absent"), "E_ARGUMENT"),
                             (obj, ("--from-obc", "--rv64-virt"), "E_ARGUMENT")]:
        run(exe, "build", file, image, *args, error=code)
        assert image.read_bytes() == ref.read_bytes()
    assert obj.read_bytes() == original


def stored_obc_proofs(exe, work):
    """OBC stack validity alone does not justify eliding either operation."""
    from test_bytecode import body, seal, instruction as ins, NUMBER, RETURN, END

    source = work / "narrow.omni"
    narrow = source.with_suffix(".obc")
    source.write_bytes(fn(1, "main", [], "unsigned<8>", ["return unsigned<8>.of(255)"]).encode())
    run(exe, "build", source, narrow)
    valid = work / "byte.elf"
    run(exe, "build", narrow, valid, "--from-obc", "--rv64")
    assert run(exe, "run-rv64", valid) == "255"
    good = work / "byte.obc"
    good.write_bytes(narrow.read_bytes())
    original = narrow.read_bytes()[:-64]
    assert original.count(b"255") == 1
    narrow.write_bytes(seal(original.replace(b"255", b"256")))

    # Jump directly to unary minus. Its operand is 7, not the adjacent 2^63.
    skip = work / "skip-magnitude.obc"
    magnitude = str(1 << 63).encode()
    skip.write_bytes(seal(body(ins(1, 1, 1, ord("7")), ins(10, 0, 3),
                               ins(1, 1, len(magnitude), *magnitude), ins(5, 1, 1, 1), RETURN, END)))
    run(exe, "run", narrow, error="[1-2] E_RANGE")
    assert run(exe, "run", skip) == "-7"
    for path in (narrow, skip):
        image = path.with_suffix(".elf")
        run(exe, "check", path)
        run(exe, "build", path, image, "--from-obc", "--rv64", error="E_RV_PROOF")
        assert not image.exists(), path
    for first, second in ((good, narrow), (narrow, good)):
        run(exe, "run-rv64", "--slice-instructions", 1, "--image", valid, "--from-obc", first,
            "--image", valid, "--from-obc", second, error="narrow.omni:3 [1-2] E_RV_PROOF")

    # Two initialized counters, 251 locals and a one-word operand stack.
    # Returning to the first TICK from the second body needs both counters.
    # The only difference is the destination of the jump at instruction 11.
    for target, expected in ((9, "0"), (2, "37")):
        tick = ins(0, 0)
        code = body(ins(1, 1, 1, 49), ins(15, 1, 0), tick, ins(16, 1, 0, 0, 5),
                    ins(10, 0, 7), NUMBER, RETURN,
                    ins(1, 1, 1, 50), ins(15, 1, 1), tick, ins(16, 1, 1, 0, 12),
                    ins(10, 0, target), ins(1, 1, 1, 48), RETURN, END, iterators=2)
        # body() encodes only one-byte lengths. Supply 251 as a varint.
        obj = work / f"counter{target}.obc"
        obj.write_bytes(seal(code.replace(b"main\0\1\0\0", b"main\0\1\0\xfb\x01" + b"\1"*251)))
        assert run(exe, "run", obj) == expected
        dest = obj.with_suffix(".elf")
        args = (exe, "build", obj, dest, "--from-obc", "--rv64")
        if target == 9:
            run(*args)
            assert run(exe, "run-rv64", dest) == expected
        else:
            run(*args, error="E_RV_LIMIT")
            assert not dest.exists()


def suite(exe, work, qemu, exhaustive=False):
    stored_board(exe, work)
    stored_obc_proofs(exe, work)
    raw, memory, disk = (work / name for name in ("input.dat", "memory.bin", "disk.raw"))
    raw.write_bytes(DATA)
    assert pack(raw, memory) == pack_disk(raw, disk) == len(DATA)
    inputs = {FILE: (memory, options(memory)), DISK: (disk, (*ICOUNT, *device(disk.name)))}
    original = [digest(path) for path in (raw, memory, disk)]
    # The last two spans straddle the maximum exclusive end of a 4096-byte read.
    cases = [
        ("zero", byte(0), 0), ("last", byte(1), 255), ("end", byte(2), -10),
        ("within", at(0, 1), 255), ("short", at(1, 1), -20), ("negative", byte(-1), "offset_range"),
        ("large", byte(1 << 32), -10), ("max-byte", byte(MAX), -10),
        ("max-chunk", at(MAX, 0), -10), ("one-left", at(MAX-1, 0), -10),
        ("fits", at(MAX-4096, 0), -10), ("crosses", at(MAX-4095, 0), -10),
    ]
    boots = 0
    for name, program, value in cases:
        expected = ('성공(실패(실행실패("offset_range")))' if value == "offset_range"
                    else f"성공(성공({value}))")
        doc = host(exe, work, name, program, expected, raw)
        for target, (_, flags) in inputs.items():
            image = work / (name + target + ".elf")
            info = json.loads(run(exe, "build", doc, image, TARGET, target, "main", TRACE, "--stats"))
            want = error_result(info, value) if isinstance(value, str) else ok(8, value)
            if qemu:
                result, rows = guest(qemu, image, flags)
                assert result == want, (image, want, result)
                if target == DISK and value in (-10, "offset_range"):
                    assert counts(rows)[:2] == [0, 0], (image, counts(rows))
                boots += 1
    # Windows x64 explicitly limits retained chunks (48 bytes of metadata).
    # A short chunk says nothing about whether the *file* has a second byte.
    for limit, first in [(0, '성공(실패(실행실패("chunk_budget")))'), (49, "성공(성공(-20))"), (50, "성공(성공(255))")]:
        for name, expect in [("within", first), ("last", "성공(성공(255))"), ("max-chunk", "성공(성공(-10))")]:
            for suffix in (".omni", ".ons", ".obc"):
                got = run(exe, "run", work / (name + suffix), "--read-file", raw, "--chunk-bytes", limit)
                assert got == expect, (limit, name, suffix, got)
    assert [digest(path) for path in (raw, memory, disk)] == original

    def scalar(expr, kind="integer"):
        return fn(1, "main", [], kind, ["return " + expr])

    # A target limitation is neither a matching result nor a silent conversion.
    rejected = [
        ("literal", scalar(str(MAX+1)), str(MAX+1), "E_RV_RANGE", None),
        ("outside", byte(MAX+1), '성공(실패(실행실패("offset_range")))', "E_RV_RANGE", raw),
        ("fraction", scalar("1 / 3", "rational"), "1/3", "E_RV_TYPE", None),
    ]
    for name, program, expected, diagnostic, data in rejected:
        doc = host(exe, work, name, program, expected, data)
        image = doc.with_suffix(".elf")
        flags = [TARGET, FILE if data else "--task", "main", TRACE]
        assert preview(exe, doc, *flags, error=diagnostic)["phase"] == "target"
        run(exe, "build", doc, image, *flags, error=diagnostic)
        assert not image.exists(), (name, image)
    for name, expr, value, tag in [
        ("min", str(-MAX-1), -MAX-1, 0), ("max", str(MAX), MAX, 0),
        ("unknown", "논리.모름", "모름", 2), ("overflow", f"{MAX} + 1", MAX+1, None),
    ]:
        program = scalar(expr, "논리" if tag == 2 else "integer")
        doc = host(exe, work, name, program, str(value))
        image = doc.with_suffix(".elf")
        report = preview(exe, doc, TARGET, "--task", "main", TRACE)
        run(exe, "build", doc, image, TARGET, "--task", "main", TRACE)
        assert report["sha256"] == digest(image)
        if tag is None:
            overflow, = report["runtimeChecks"]
            assert overflow["reason"] == "integer-range" and overflow["condition"] == "fails-if-reached"
        else:
            assert not report["runtimeChecks"]
        if qemu:
            result, _ = guest(qemu, image, ICOUNT, 6 if tag is None else 0)
            if tag is None:
                assert re.fullmatch(r"ERR 03 [0-9a-f]{16}", result), result
            else:
                assert result == ok(tag, 2 if tag == 2 else value), (name, result)
            boots += 1
    program = with_reader([match("file.byte_at(r,0)", ERROR, ["return ok(v)"])], "option<integer>")
    boots += optional_task_output(exe, work, qemu, "main", "text", program, exhaustive)
    sample = Path(__file__).resolve().parents[1] / "examples/rv64/선택반환.omni"
    boots += optional_task_output(exe, work, qemu, "주함수", "file.error", sample.read_text(encoding="utf8"), exhaustive)
    boots += runtime_boundary(exe, work, qemu)
    boots += dynamic_offsets(exe, work, qemu, exhaustive)
    boots += file_positions(exe, work, qemu, exhaustive)
    print(f"공통 계약 · 파일 {len(cases)}종, 정수 양끝과 모름, Windows 원문·저장본·바이트코드 대조, "
          f"대상 빌드 거부 {len(rejected)}종, "
          + (f"상수·파일 입력의 산술 범위 대조 포함 QEMU 부팅 {boots}건" if qemu else "기기 실행 미검증"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--qemu", type=Path)
    cli.add_argument("--fault-exe", type=Path)
    cli.add_argument("--all-first-bytes", action="store_true",
                     help="선택값 반환과 기존·검사식 위치 계산에 첫 바이트 0~255를 각각 적용합니다.")
    args = cli.parse_args()
    with TemporaryDirectory() as folder:
        qemu = args.qemu.resolve(strict=True) if args.qemu else None
        suite(args.exe.resolve(strict=True), Path(folder), qemu, args.all_first_bytes)
        if args.fault_exe:
            faults(args.fault_exe.resolve(strict=True), Path(folder))
