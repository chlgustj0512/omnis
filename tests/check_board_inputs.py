"""Check the host, board and image verifier against the same sensor results."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from entry_budget import board_hash
from check_refactor import ROOT, digest, run
from test_channels import fn


SENSOR = ROOT / "src/states/센서.omni"
CASES = {
    "영점": "성공(확인(있음(0)))",
    "빈칸": "성공(확인(없음))",
    "대기중": '성공(미확인("응답 대기"))',
    "끊김": '실패("연결 끊김")',
    "영점안내": "측정 완료",
    "빈칸안내": "등록된 측정값 없음",
    "대기안내": "응답 대기",
    "실패안내": "연결 끊김",
}


def altered_text(tool, home, image, src, entry):
    # Only the text changes. A check over instructions alone would accept it.
    blob = image.read_bytes()
    old = "응답 대기".encode()
    assert blob.count(old) == 1
    other = home / "다른이유.elf"
    other.write_bytes(blob.replace(old, "점검 대기".encode()))
    assert run(tool, "run-rv64", other) == '성공(미확인("점검 대기"))'
    for op in ("verify-rv64", "profile-rv64"):
        run(tool, op, other, src, entry, error="E_RV_MISMATCH")
    bad = home / "손상.elf"
    bad.write_bytes(blob.replace(old, b"\xff" + old[1:]))
    for op in ("run-rv64", "inspect-rv64"):
        run(tool, op, bad, error="E_RV_FILE")


def check_image(tool, home, src, entry, expected, legacy, bootstrap=False):
    image, raw = home / (entry + ".elf"), home / (entry + ".bin")
    assert run(tool, "run", src, entry) == expected
    for path in (image, raw):
        run(tool, "build", src, path, "--rv64", entry)
    assert run(tool, "verify-rv64", image, src, entry) == expected
    stats = json.loads(run(tool, "run-rv64", raw, "--stats"))
    profile = json.loads(run(tool, "profile-rv64", image, src, entry))
    assert stats["value"] == profile["value"] == expected
    assert stats["instructions"] == profile["instructions"]
    assert stats["stack_peak"] == profile["stack_peak"]
    blob = image.read_bytes()
    # Read offsets from the two ELF64 program headers, independently of the CLI.
    assert blob[:4] == b"\x7fELF" and blob[56:58] in (b"\1\0", b"\2\0")
    start = int.from_bytes(blob[72:80], "little")
    size = int.from_bytes(blob[96:104], "little")
    code = blob[start:]
    assert len(code) == size and profile["sha256"] == sha256(code).hexdigest()
    data = b""
    if blob[56] == 2:
        assert not legacy
        offset = int.from_bytes(blob[128:136], "little")
        count = int.from_bytes(blob[152:160], "little")
        data = blob[offset:offset+count]
        assert offset == 176 and count == len(data) == profile["textBytes"] > 0
        assert sha256(data).hexdigest() == profile["textSha256"]
    else:
        assert "textSha256" not in profile and "textBytes" not in profile
    assert raw.read_bytes() == code + data
    if entry == "대기중" and not legacy:
        assert data
        altered_text(tool, home, image, src, entry)
    if legacy:
        return digest(image), digest(raw)
    debit = 3 if bootstrap and src == SENSOR else 0
    return board_hash(image, debit), board_hash(raw, debit)


def interleave(tool, quantum, *jobs, expected_turns=None, bindings=None):
    args = [tool, "run-rv64", "--slice-instructions", str(quantum)]
    for image, limit in jobs:
        args.extend(("--image", image))
        if bindings and image in bindings:
            args.extend(("--from-obc", *bindings[image]))
        if limit is not None:
            args.extend(("--limit", str(limit)))
    p = subprocess.run(args, capture_output=True, timeout=90)
    assert not p.stderr and p.returncode in (0, 1), p
    report = json.loads(p.stdout)
    assert report["format"] == "omnis-rv-runs/1" and report["sliceInstructions"] == quantum
    rows = report["images"]
    assert p.returncode == int(any(r["status"] == "fault" for r in rows))
    rounds = expected_turns or [(r["instructions"] + quantum - 1) // quantum for r in rows]
    assert report["turns"] == sum(rounds)
    for i, (r, (path, limit)) in enumerate(zip(rows, jobs, strict=True)):
        assert r["index"] == i+1 and r["imageSha256"] == digest(path)
        assert r["limit"] == (limit or 32000000) and 0 < r["instructions"] <= r["limit"]
        assert r["turns"] == rounds[i]
        # Later slots have not had their turn in this image's final round.
        assert r["lastTurn"] == sum(min(n, rounds[i] - (j > i)) for j, n in enumerate(rounds))
        if r["status"] == "fault":
            assert r["code"] and r["message"] and "value" not in r
        else:
            assert r["status"] == "returned" and "code" not in r and "value" in r
    return rows


def check_origins(tool, home, raw, division):
    from source_fixture import pin, fixed_id

    # Both programs trap at the same machine address. The site, including
    # the statement ID, must come from the matching program, in either order.
    bindings, sites = {}, {}
    for n, name in enumerate(("alpha", "bravo")):
        src = home / (name + ".omni")
        obj, image = src.with_suffix(".obc"), src.with_suffix(".elf")
        text = fn(1, name, [], "integer", [f"return {2**63-1} + {n+1}"])
        text += fn(2, "main", [], "integer", [f"return {name}()"])
        src.write_bytes(pin("\n\n"*n + text, name, 0, False).encode())
        run(tool, "build", src, obj)
        run(tool, "build", obj, image, "--from-obc", "--rv64")
        src.rename(src.with_suffix(".saved"))
        bindings[image] = (obj,)
        sites[image] = dict(line=3+2*n, path="1-2", file=src.name, id=fixed_id(name + "/0/1-2"))
    a, b = bindings
    # The second item takes the sum beyond this board's integer range.
    # The host preserves the wider value. The board must identify the add.
    counter = home / "counter.omni"
    loop = fn(1, "main", [], "integer", ["var n type:integer value:9223372036854775806",
              "loop mode:each items:array<signed<8>,2>.of(1,1) name:x"
              "\n@-1 set target:n value:n+integer.widen(x)", "return n"])
    counter.write_bytes(pin(loop, "counter", 0, False).encode())
    obj, loop_image = counter.with_suffix(".obc"), counter.with_suffix(".elf")
    run(tool, "build", counter, obj)
    assert run(tool, "run", obj) == str(2**63)
    run(tool, "build", obj, loop_image, "--from-obc", "--rv64")
    bindings[loop_image] = (obj,)
    sites[loop_image] = dict(line=5, path="1-3-1", file=counter.name, id=fixed_id("counter/0/1-3-1"))
    zero = ROOT / "examples/05-오류-위치.omni"
    obj = home / "division.obc"
    run(tool, "build", zero, obj)
    bindings[division] = (obj, "주함수", "--exact")
    sites[division] = dict(line=3, path="1-2", file=zero.name)
    for order in ((a, b, loop_image, raw, division), (division, raw, loop_image, b, a)):
        rows = interleave(tool, 1, *((image, None) for image in order), bindings=bindings)
        results = dict(zip(order, rows, strict=True))
        assert results[a]["pc"] == results[b]["pc"]
        assert results[raw]["value"] == "17" and "origin" not in results[raw]
        for image, site in sites.items():
            fault = results[image]
            assert fault["code"] == ("E_ZERO_DIVIDE" if image == division else "E_RV_RANGE")
            assert fault["origin"] == site and fault["obcSha256"] == digest(bindings[image][0])
    assert "origin" not in interleave(tool, 1, (a, 1), bindings=bindings)[0]  # startup
    assert "origin" not in interleave(tool, 1, (a, None))[0]  # no binding

    sensor = home / "sensor.obc"
    run(tool, "build", SENSOR, sensor)
    group = ("run-rv64", "--slice-instructions", "1", "--image", raw, "--image")
    for image, args in [(a, bindings[b]), (home / "다른이유.elf", (sensor, "대기중"))]:
        p = subprocess.run([tool, "--memory-stats", *group, image, "--from-obc", *args],
                           capture_output=True, timeout=90)
        assert p.returncode == 2 and not p.stdout and b"E_RV_MISMATCH" in p.stderr
        assert json.loads(p.stderr.splitlines()[-1])["runsStarted"] == 0
    run(tool, *group, a, "--from-obc", error="E_ARGUMENT")

    # Matching bytecode may share a plan. Code and ROM still have to match
    # every board, including a duplicate with different instruction limits.
    # Make the positive controls from this OBC, whose constructors can
    # differ from the source compiler's. Alter just its ROM for the negative.
    elf = home / "bound.elf"
    packed, empty = elf.with_suffix(".bin"), home / "empty.elf"
    for path, name in ((elf, "대기중"), (packed, "대기중"), (empty, "빈칸")):
        run(tool, "build", sensor, path, "--from-obc", "--rv64", name)
    altered = home / "changed-rom.elf"
    original = elf.read_bytes()
    assert original.count("응답 대기".encode()) == 1
    altered.write_bytes(original.replace("응답 대기".encode(), "점검 대기".encode()))
    assert run(tool, "run-rv64", altered) == '성공(미확인("점검 대기"))'
    args = ("run-rv64", "--slice-instructions", "5", "--image", elf, "--from-obc", sensor, "대기중")
    again = ("--image", packed, "--from-obc", sensor, "대기중")
    broken = home / "truncated.obc"
    broken.write_bytes(sensor.read_bytes()[:-1])
    for wrong in (a, altered):
        mismatch = ("--image", wrong, *again[2:])
        p = subprocess.run([tool, "--memory-stats", *args, *mismatch], capture_output=True, timeout=90)
        assert p.returncode == 2 and not p.stdout and b"E_RV_MISMATCH" in p.stderr
        assert json.loads(p.stderr.splitlines()[-1])["runsStarted"] == 0
        # All inputs are prepared before the first machine comparison.
        run(tool, *args, *mismatch, "--image", elf, "--from-obc", broken, error="E_OBC")
    other = ("--image", empty, "--from-obc", sensor, "빈칸")
    rows = json.loads(run(tool, *args, *other, *again))["images"]
    assert [r["value"] for r in rows] == [CASES["대기중"], CASES["빈칸"], CASES["대기중"]]
    assert all(r["obcSha256"] == digest(sensor) for r in rows)
    # Load a different type table and recover both sensor plans. The second
    # entry has its own code and ROM, including when reused a second time.
    bindings[elf] = (sensor, "대기중")
    bindings[empty] = (sensor, "빈칸")
    for order in ((elf, a, empty, empty, elf), (empty, b, elf, elf, empty)):
        rows = interleave(tool, 7, *((path, None) for path in order), bindings=bindings)
        assert rows[1]["origin"] == sites[order[1]]
        for path, row in zip(order, rows, strict=True):
            if path in (elf, empty):
                assert row["value"] == CASES[bindings[path][1]] and row["obcSha256"] == digest(sensor)
    run(tool, *args, *other, "--image", empty, "--from-obc", sensor, "대기중", error="E_RV_MISMATCH")
    run(tool, *args, *other, "--image", empty, "--from-obc", sensor, "unknownFn", error="E_NAME")
    limited = interleave(tool, 1, (a, 1), (a, None), (a, 1), bindings=bindings)
    assert [r["code"] for r in limited] == ["E_RESOURCE", "E_RV_RANGE", "E_RESOURCE"]
    assert limited[1]["origin"] == sites[a] and all("origin" not in limited[j] for j in (0, 2))


def packed_loops():
    # Replacing the local cannot replace the iteration in progress. The
    # second element is zero and the sign bit is not at bit 63.
    for t, values, expected in (("signed<5>", "-16,0,-1", "-1601"), ("unsigned<8>", "255,0,16", "25516")):
        ty = f"array<{t},3>"
        yield fn(1, "main", [], "integer", [
            f"var data type:{ty} value:{ty}.of({values})", "var n type:integer value:0",
            f"loop mode:each items:data name:x\n@-1 set target:data value:{ty}.of(0,0,0)"
            "\n@-2 set target:n value:n*10+integer.widen(x)", "return n"]), expected

    item = "array<signed<16>,2>"
    table = f"array<{item},2>"
    pair = fn(1, "pair", [], table, [f"return {table}.of({item}.of(-2,0),{item}.of(3,4))"])
    push = fn(2, "push0", [("n", "integer"), ("v", "signed<16>")], "integer",
              ["return n*10+integer.widen(v)"])
    yield pair + push + fn(3, "main", [], "result<integer,text>", [
        "var n type:integer value:0", "loop mode:each items:pair() name:row"
        "\n@-1 loop mode:each items:row name:x\n@-1-1 set target:n value:push0(n:n,v:x)",
        "return ok(n)"]), "성공(-1966)"

    yield fn(1, "main", [], "integer", [
        "var n type:integer value:0", "loop mode:each items:array<boolean,64>.of(" + ",".join(["false"]*64) +
        ") name:x\n@-1 if value:x\n@-1-1 then\n@-1-1-1 return -1\n@-1-2 else\n@-1-2-1 set target:n value:n+1",
        "return n"]), "64"
    for t, init, values, answer in (("unsigned<64>", "0", str(2**64-1), str(2**64-1)),
                                     ("bits<3>", "0b000", "0b011,0b110", "0b110")):
        yield fn(1, "main", [], t, [
            f"var y type:{t} value:{init}",
            f"loop mode:each items:array<{t},{values.count(',')+1}>.of({values}) name:x\n@-1 set target:y value:x",
            "return y"]), answer
    yield fn(1, "main", [], "integer", [
        "var n type:integer value:0", "loop mode:each items:array<signed<4>,5>.of(3,-5,2,0,5) name:x"
        "\n@-1 if value:(x < 0)\n@-1-1 then\n@-1-1-1 continue\n@-1-2 else"
        "\n@-1-2-1 if value:(x = 0)\n@-1-2-1-1 then\n@-1-2-1-1-1 break"
        "\n@-1-2-1-2 else\n@-1-2-1-2-1 set target:n value:n*10+integer.widen(x)", "return n"]), "32"


def check_type_tables(tool, home):
    # Opposite meanings for the first compound type number. The two 64-bit
    # operands even have the same bits. Check the source-independent result,
    # then bind each standalone binary after loading other programs.
    opt = "option<signed<8>>"
    table = fn(1, "lookup", [("offset", "integer")], opt,
               ["return array.at(array<signed<8>,3>.of(1,-128,5),offset)"])
    cases = [
        ("unsigned<8>", "unsigned<8>.of(255)", "255"),
        ("signed<8>", "signed<8>.of(-128)", "-128"),
        ("boolean", "unsigned<64>.of(18446744073709551615) > unsigned<64>.of(0)", "참"),
        ("boolean", "signed<64>.of(-1) > signed<64>.of(0)", "거짓"),
        ("result<bits<4>,text>", "bits.shift_left(0b1101,1)", "성공(0b1010)"),
        ("result<option<integer>,text>", 'err("빈칸")', '실패("빈칸")'),
        (opt, "lookup(offset:1)", "있음(-128)"),
    ]
    bindings, expected = {}, {}
    programs = []
    for declared, expr, answer in cases:
        prefix = table if declared == opt else ""
        programs.append((prefix + fn(2 if prefix else 1, "main", [], declared, ["return " + expr]), answer))
    for n, (program, answer) in enumerate([*programs, *packed_loops()]):
        src = home / f"types{n}.omni"
        obj, image = src.with_suffix(".obc"), src.with_suffix(".elf")
        src.write_bytes(program.encode())
        reference = src.with_suffix(".source.elf")
        if n >= len(cases):
            run(tool, "build", src, reference, "--rv64")
            assert run(tool, "verify-rv64", reference, src) == answer
        run(tool, "build", src, obj)
        src.rename(src.with_suffix(".saved"))
        assert run(tool, "run", obj) == answer
        run(tool, "build", obj, image, "--from-obc", "--rv64")
        if n >= len(cases):
            # Source and portable lowering use different result constructors.
            # Verify each image against its own input and the same answer.
            assert run(tool, "verify-rv64", image, obj, "--from-obc") == answer
        bindings[image], expected[image] = (obj,), answer
    for order in (list(bindings), list(reversed(bindings))):
        rows = interleave(tool, 1, *((p, None) for p in order), bindings=bindings)
        for image, row in zip(order, rows, strict=True):
            assert row["value"] == expected[image] and row["obcSha256"] == digest(bindings[image][0])

    # Revisit the same OBC through a different entry after another image
    # used its first compound type number for unsigned<8>.
    narrow = next(image for image, value in expected.items() if value == "255")
    src, obj = home / "wide.omni", home / "wide.obc"
    program = fn(1, "main", [], "unsigned<16>", ["return unsigned<16>.of(0)"])
    program += fn(2, "larger", [], "unsigned<16>", ["return unsigned<16>.of(65535)"])
    src.write_bytes(program.encode())
    run(tool, "build", src, obj)
    first, second = home / "wide.elf", home / "larger.elf"
    for image, entry in ((first, "main"), (second, "larger")):
        run(tool, "build", obj, image, "--from-obc", "--rv64", entry)
        bindings[image] = (obj, entry)
    rows = interleave(tool, 1, (first, None), (narrow, None), (second, None), bindings=bindings)
    assert [row["value"] for row in rows] == ["0", "255", "65535"]
    assert rows[0]["obcSha256"] == rows[2]["obcSha256"] == digest(obj)


def check_interleave(tool, home):
    # Store at the same guest address 0x21fff8, erase x5, then reload into a0.
    # Eight instructions including EBREAK. No compiler or board as the oracle.
    def sample(n):
        path = home / f"ram{n}.bin"
        words = (0x22000113, 0x00c11113, 0xff810113, (n << 20) | 0x293,
                 0x00513023, 0x293, 0x00013503, 0x00100073)
        path.write_bytes(b"".join(w.to_bytes(4, "little") for w in words))
        return path

    a, b = sample(17), sample(83)
    bad = home / "invalid.bin"
    bad.write_bytes(bytes(4))
    for q in (1, 5, 8):
        rows = interleave(tool, q, (a, 7), (b, 8), (bad, 1), (a, 8))
        assert [(r["instructions"], r["stack_peak"], int(r["pc"], 16), r["bank_switches"],
                 r.get("value", r.get("code"))) for r in rows] == [
            (7, 8, 0x1001c, 0, "E_RESOURCE"), (8, 8, 0x1001c, 0, "83"),
            (1, 0, 0x10000, 0, "E_RV_BOARD"), (8, 8, 0x1001c, 0, "17")]

    # A bad fetch does not consume an instruction. With a one-word slice the
    # attempted fetch has its own turn. At the limit there is no next fetch.
    short = home / "no-break.bin"
    short.write_bytes(bytes.fromhex("13000000"))  # one NOP
    address, limit, other = interleave(tool, 1, (short, 2), (short, 1), (a, 8),
                                       expected_turns=[2, 1, 8])
    assert [(r["code"], r["instructions"], r["pc"]) for r in (address, limit)] == [
        ("E_RV_BOARD", 1, "0x10004"), ("E_RESOURCE", 1, "0x10004")]
    assert other["value"] == "17"

    # Identical code with different ROM strings, another source and an exact sum.
    exact = home / "pieces.elf"
    run(tool, "build", ROOT / "examples/numbers/일곱조각.omni", exact, "--rv64", "주함수", "--exact")
    images = (home / "대기중.elf", home / "다른이유.elf", home / "경계.bin", exact)
    alone = [json.loads(run(tool, "run-rv64", path, "--stats")) for path in images]
    assert [r["value"] for r in alone] == [
        CASES["대기중"], '성공(미확인("점검 대기"))', "A가🪐", str(1 << 64)]
    for q in (1, 37):
        rows = interleave(tool, q, *((path, None) for path in images))
        for r, single in zip(rows, alone, strict=True):
            assert all(r[key] == single[key] for key in ("value", "instructions", "stack_peak"))
            assert r["bank_switches"] == single.get("bank_switches", 0)

    # A returned error value is valid data. A machine trap belongs only to its job.
    zero = home / "division.elf"
    run(tool, "build", ROOT / "examples/05-오류-위치.omni", zero, "--rv64", "주함수", "--exact")
    run(tool, "verify-rv64", zero, ROOT / "examples/05-오류-위치.omni", "주함수", "--exact",
        error="[1-2] E_ZERO_DIVIDE")
    data, fault, later = interleave(tool, 3, (home / "끊김.elf", None), (zero, None), (b, None))
    assert data["value"] == CASES["끊김"] and fault["code"] == "E_ZERO_DIVIDE" and later["value"] == "83"

    check_origins(tool, home, a, zero)
    check_type_tables(tool, home)
    repeated = home / "many.omni"
    obj, elf = repeated.with_suffix(".obc"), repeated.with_suffix(".elf")
    repeated.write_bytes(fn(1, "main", [], "integer", ["var t type:integer value:0"] +
                            ["set target:t value:t+1"]*256 + ["return t"]).encode())
    run(tool, "build", repeated, obj)
    run(tool, "build", obj, elf, "--from-obc", "--rv64")
    pair = ["--image", elf, "--from-obc", obj]
    group = ["run-rv64", "--slice-instructions", "64"]
    run(tool, *group, *pair, *pair, "--exact", error="E_RV_MISMATCH")
    args = group + pair*16
    p = subprocess.run([tool, "--memory-stats", "--build-memory", "2MiB", *args],
                       check=True, capture_output=True, timeout=90)
    stats = json.loads(p.stderr)
    assert stats["runPeakBytes"] >= 16*131072 and stats["runsStarted"] == 1
    assert [r["value"] for r in json.loads(p.stdout)["images"]] == ["256"]*16
    run(tool, "--build-memory", stats["buildPeakBytes"]-1, *args, error="E_RESOURCE")
    assert json.loads(run(tool, "--build-memory", stats["buildPeakBytes"], *args)) == json.loads(p.stdout)
    group = ["run-rv64", "--slice-instructions", "5", "--image", a]
    for options in (["--limit", "0"], ["--limit", "32000001"], ["--limit", "3", "--limit", "4"]):
        run(tool, *group, *options, error="E_ARGUMENT")
    run(tool, *group, *(["--image", b] * 16), error="E_COUNT")
    run(tool, *group, "--image", home / "손상.elf", error="E_RV_FILE")
    # The host pays for all live RAM and the full report once. If encoding
    # the last field runs out of room, even the first byte must stay private.
    for args in (["run-rv64", home / "긴글자.elf", "--stats"], group + ["--image", b]):
        p = subprocess.run([tool, "--memory-stats", *args], capture_output=True, check=True, timeout=60)
        stats = json.loads(p.stderr)
        peak = stats["runPeakBytes"]
        assert stats["runsStarted"] == 1 and peak >= (2 if args[1] == "--slice-instructions" else 1)*131072
        run(tool, "--build-memory", 1, *args, error="E_RESOURCE")
        run(tool, "--run-memory", peak-1, *args, error="E_RESOURCE")
        assert json.loads(run(tool, "--run-memory", peak, *args)) == json.loads(p.stdout)


def check_shared_program(tool, home):
    # One verified program, two disjoint call trees, sixteen independent
    # executions. Run both the host and direct OBC-to-board path.
    src = home / "entries.omni"
    obj = src.with_suffix(".obc")
    body = "".join(fn(k+1, f"leaf{k}", [], "integer", [f"return {k}"]) for k in range(512))
    body += fn(513, "first", [], "integer", ["return leaf0() + 9"])
    body += fn(514, "last", [], "integer", ["return leaf511() - 7"])
    src.write_bytes(body.encode())
    run(tool, "build", src, obj)
    saved = digest(obj)
    board, host = [], []
    for name in ("first", "last"):
        elf = home / (name + ".elf")
        run(tool, "build", obj, elf, "--from-obc", "--rv64", name)
        board += ["--image", elf, "--from-obc", obj, name]
        host += ["--image", obj, name, "--image-memory", "192KiB"]
    for op, jobs in (("run-rv64", board*8), ("run-images", ["--workers", 4, *host*8])):
        result = run(tool, "--build-memory", "2MiB", op, "--slice-instructions", 8, *jobs)
        assert [row["value"] for row in json.loads(result)["images"]] == ["9", "504"]*8
    # Sixteen different roots must also fit. An exact-repeat cache alone
    # cannot help. The two callers retain their original callee numbers.
    expected = ["9", "504"]
    for k in range(2, 16):
        index = k * 97 % 512
        name = f"leaf{index}"
        elf = home / (name + ".elf")
        run(tool, "build", obj, elf, "--from-obc", "--rv64", name)
        board += ["--image", elf, "--from-obc", obj, name]
        expected.append(str(index))
    result = run(tool, "--build-memory", "2MiB", "run-rv64", "--slice-instructions", 8, *board)
    assert [row["value"] for row in json.loads(result)["images"]] == expected
    assert digest(obj) == saved


def check_recipe_budget(tool, home):
    # The 36-bit truncation and signed wrap_add previously fought over
    # slot 1. Only change the width, keeping text length and paths fixed.
    src, image = home / "width.omni", home / "width.bin"
    limit = None
    for width in (37, 36):
        kind = f"signed<{width}>"
        expr = "1"
        for _ in range(64):
            expr = f"{kind}.wrap_add({expr},1)"
        src.write_bytes(fn(1, "main", [], kind, ["return " + expr]).encode())
        options = [] if limit is None else ["--build-memory", str(limit)]
        p = subprocess.run([tool, "--memory-stats", *options, "build", src, image, "--rv64", "main"],
                           capture_output=True, check=True, timeout=60)
        limit = json.loads(p.stderr)["buildPeakBytes"]
        assert run(tool, "run-rv64", image) == run(tool, "run", src, "main") == "65"
        page = json.loads(run(tool, "explain-rv64", "--page", "2", src, "main"))
        raw = image.read_bytes()
        assert page["page"] == 2 and page["words"] * 4 == len(raw) and "helpers" not in page
        assert b"".join(int(row["word"], 16).to_bytes(4, "little")
                        for row in page["instructions"]) == raw[128:256]
        image.unlink()


def check(tools, legacy=None, bootstrap=None):
    with TemporaryDirectory() as folder:
        root = Path(folder)
        cases = [(SENSOR, entry, expected) for entry, expected in CASES.items()]
        for name, text in (("빈글자", ""), ("경계", "A가🪐"), ("긴글자", "밤" * 400)):
            src = root / (name + ".omni")
            src.write_bytes(fn(1, name, [], "글자", [f'return "{text}"']).encode())
            cases.append((src, name, text))
        before = {src: digest(src) for src, _, _ in cases}
        reference = None
        for index, tool in enumerate([*tools, *([bootstrap] if bootstrap else [])]):
            home = root / str(index)
            home.mkdir()
            images = [check_image(tool, home, *case, False, tool == bootstrap) for case in cases]
            assert len(set(images)) == len(images)
            if reference is None:
                reference = images
            assert images == reference, tool
            if tool != bootstrap:
                check_interleave(tool, home)
                check_recipe_budget(tool, home)
                check_shared_program(tool, home)
        if legacy:
            home = root / "초기형식"
            home.mkdir()
            for case in cases[:-1]:
                check_image(legacy, home, *case, True)
                for tool in tools:
                    for ext in (".elf", ".bin"):
                        assert run(tool, "run-rv64", home / (case[1] + ext)) == case[2]
            _, entry, _ = cases[-1]
            dest = home / (entry + ".elf")
            run(legacy, "build", cases[-1][0], dest, "--rv64", entry, error="E_RV_TEXT_LIMIT")
            assert not dest.exists()
        assert all(digest(src) == value for src, value in before.items())
        old = f"{2*(len(cases)-1)}개" if legacy else "별도 검사"
        print(f"보드 결과 · 실행기 {len(tools) + int(bootstrap is not None)}개, 상태와 안내 8종, 글자 3종, "
              f"기기 파일 {2*len(cases)}개, 글자 변경·손상 거절, 이전 형식 {old}")
        if tools:
            print("보드 교대 · 독립 RAM과 글자, 고정 배열 순회, 명령 한도·주소 오류, 정확한 수, 실패값과 중단, 메모리 경계")


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("exe", type=Path, nargs="+", help="current compilers")
    cli.add_argument("--legacy", type=Path, help="optional build-states host without a ROM segment")
    cli.add_argument("--bootstrap", type=Path, help="builder with a precharged instruction budget")
    args = cli.parse_args()
    check(args.exe, args.legacy, args.bootstrap)
