"""Exercise the ordinary list syntax on one RV64 hart, including live input."""
import argparse
from itertools import accumulate
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import digest, run
from check_virt import EX, TARGET, boot
from check_virt_channels import check_image, ok
from check_virt_file import some
from check_virt_input import ICOUNT as INPUT_CLOCK
from check_virt_tasks import ICOUNT, TRACE
from test_channels import RX, fn, match
from test_files import entry
from test_file_sites import forms
from virt_ticket_cases import list_ticket
import virt_disk
import virt_file

WAVE = EX / "systems/파형전달.omni"
PACKET = EX / "systems/목록응답.omni"
SCORE = EX / "collections/점수판.omni"
INTS = "list<integer>"


def main(lines, result="integer"):
    return fn(1, "main", [], result, lines)


def root(items):
    return f"OK 11 {len(items):04x}" + "".join(f" {i % (1 << 64):016x}" for i in items)


def append_series(size):
    return main(["var a type:list<integer> value:[]",
                 f"loop mode:times count:{size}\n@-1 set target:a value:list.append(a,list.length(a))",
                 some("list.at(a,list.length(a))", "return item", none="return -1")])


def pressure(size):
    # Keep the original two-item prefix while the physical buffer grows.
    return main(["const base value:[42,43]", "var xs type:list<integer> value:[]",
                 "var i type:integer value:0",
                 f"loop mode:times count:{size}\n@-1 set target:i value:i+1\n@-2 set target:xs value:list.append(base,i)",
                 "return xs"], INTS)


def waited(n):
    # Only the still-live ticket retains the child's result at the second wait.
    worker = fn(1, "make0", [("input0", INTS)], "result<list<integer>,text>",
                ["return ok(list.append([11,22],list.length(input0)+97))"])
    fail = ["return ok([-1])"]
    return worker + fn(2, "main", [], "result<list<integer>,task.start_error>", [
        "const base value:[11,22]", "const h value:propagate(task.start(make0(input0:base)))",
        match("task.wait(h)", fail, [
            f"loop mode:times count:{n}\n@-1 const d value:list.append(base,111)",
            match("task.wait(h)", fail, ["return ok(after)"], "after", "err2")])])


def cancelled():
    worker = fn(1, "collect0", [("wire", RX), ("input0", "list<integer>")],
                "result<list<integer>,channel.error>", [
                    "const a value:list.append(input0,9)", "const b value:propagate(channel.receive(wire))",
                    "return ok(a)"])
    parent = fn(2, "main", [], "result<list<integer>,channel.error>", [
        "const base value:[11,22]", "const pipe value:propagate(channel.direct<unsigned<8>>())",
        match("task.start(collect0(wire:pipe,input0:base))", ["return ok([-3])"], [
            "const stopped value:task.cancel(h)",
            match("task.wait(h)", [
                "loop mode:times count:200\n@-1 const ignored value:[5,6]",
                "return ok(base)"], ["return ok([-2])"], "done0", "why")], "h", "te")])
    return worker + parent


def denied_resource():
    make = fn(1, "many", [], "result<integer,text>", [
        "var a type:list<integer> value:[]",
        "loop mode:times count:4097\n@-1 set target:a value:list.append(a,3)",
        "return ok(list.length(a))"])
    return make + fn(2, "main", [], "result<integer,task.start_error>", [
        "const h value:propagate(task.start(many(),4000000))",
        match("task.wait(h)", ["return ok(42)"], ["return ok(-2)"])])


def iterated():
    # Overwrite the source local so only the loop keeps the original sequence.
    return main(["var sample type:list<integer> value:[1,2,3,4,5,6,7,8,9]",
                 "var total type:integer value:0",
                 "반복 방식:각각 모음:sample 이름:val\n@-1 set target:sample value:[5,6]"
                 "\n@-2 set target:total value:total+val\n@-3 loop mode:times count:100\n@-3-1 const other value:[5,7]",
                 "return total"])


def exhausted(n, compare=False):
    names = [f"l{i}" for i in range(n)]
    lines = [f"const {name} value:[{i}]" for i, name in enumerate(names)]
    total = "+".join(f"list.length({name})" for name in names)
    if compare:
        # Keep every list live across the right operand. Its allocation
        # must still run (and can fail) even with none on the left.
        return main(lines + [f"return (none!=list.replace(l0,1,9)) and (({total})={n})"], "boolean")
    return main(lines + ["return " + total])


def replace(index):
    return main(["const orig value:[5,7]", some(f"list.replace(orig,{index},9)", "return item",
                                               none="return orig")], INTS)


def nested(pages):
    # The left argument must survive a collection inside the right one.
    return fn(1, "other0", [], "integer", [
        f"loop mode:times count:{pages}\n@-1 const tmp value:[3,4,5]", "return 7"
    ]) + fn(2, "main", [], INTS, ["return list.append([5,6],other0())"])


def read_file():
    return fn(1, "body", [("inputFile", "file.source")], "result<list<integer>,file.error>", [
        "const r value:propagate(file.open_read(inputFile))",
        "var samples type:list<integer> value:[]", "var offset type:integer value:4093",
        "loop mode:times count:8\n@-1 const b value:propagate(file.byte_at(r,offset))"
        "\n@-2 대조 값:b\n@-2-1 경우 패턴:없음\n@-2-1-1 return ok(samples)\n@-2-2 경우 패턴:있음(v)"
        "\n@-2-2-1 set target:samples value:list.append(samples,v)\n@-3 set target:offset value:offset+1",
        "return ok(samples)"]) + entry(INTS)


def competing():
    # A root that has already finished is still waiting for final reporting.
    short = fn(1, "early", [], INTS, ["return [11,22]"])
    busy = fn(2, "late", [], INTS, ["var a type:list<integer> value:[]",
              "loop mode:times count:600\n@-1 set target:a value:[3,4,5]", "return a"])
    return short + busy


def sequence(kind, values):
    return main([f"var incoming type:list<{kind}> value:[{values}]", f"var out0 type:list<{kind}> value:[]",
                 "반복 방식:각각 모음:incoming 이름:item\n@-1 set target:out0 value:list.append(out0,item)",
                 "return out0"], f"list<{kind}>")


def logic(a, b, op="="):
    return main([f"const lhs type:list<논리> value:[{a}]", f"const rhs type:list<논리> value:[{b}]",
                 f"return lhs {op} rhs"], "논리")


def counts(rows):
    line, = [s for s in rows if s.startswith("OMNIS LIST ")]
    fields = tuple(int(x, 16) for x in line.split()[2:])
    assert len(fields) == 5
    return fields


def suite(exe, home, qemu, demo=None, stress=False):
    builds = host = boots = denied = 0

    def build(source, flags=("--task", "main"), us=100):
        nonlocal builds
        builds += 1
        image = home / f"program{builds}.elf"
        src = source
        if isinstance(source, str):
            src = image.with_suffix(".omni")
            src.write_bytes(source.encode())
        original = digest(src)
        args = (TARGET, *flags, "--slice-us", us, TRACE)
        info = json.loads(run(exe, "build", src, image, *args, "--stats"))
        again = image.with_suffix(".again.elf")
        assert json.loads(run(exe, "build", src, again, *args)) == {k: v for k, v in info.items() if k != "ranges"}
        assert digest(image) == digest(again) == info["sha256"] and digest(src) == original
        slot = info["lists"]["slotBytes"]
        assert slot in (4096, 8192, 16384, 32768)
        assert info["lists"] == dict(base=0x82200000, controlBytes=4096, capacity=64, maxItems=4096,
                                     slotBytes=slot, reuse="prefix-and-scan/1")
        assert info["lists"]["base"] + 4096 + slot * 64 <= 0x84000000
        if info["channels"]["sites"]:
            check_image(image, info)
        return src, image, info

    def check(source, expected, value, *, us=100, roots=1, slot=None, limit=False, resource=False, cancel=False):
        nonlocal host, boots, denied
        entry = "main" if isinstance(source, str) else "주함수"
        src, image, info = build(source, ("--task", entry) * roots, us)
        if slot:
            assert info["lists"]["slotBytes"] == slot
        assert run(exe, "run", src, entry) == expected
        host += 1
        if not qemu:
            return None
        rows = boot(qemu, image, b"", 6 if limit else 0, options=ICOUNT, max_output=130000).decode().splitlines()
        boots += 1
        results = [r for r in rows if r.startswith("OMNIS TASK ")]
        if limit:
            assert len(results) == 1 and results[0].startswith("OMNIS TASK 01 ERR 05 ")
            pc = int(results[0].split()[-1], 16)
            site, = (s for s in info["channels"]["sites"] if s["pc"] == pc)
            assert site["operation"] == value
            line = src.read_text("utf8").splitlines()[site["line"]-1]
            assert line.split()[0] == site["path"]
            if value == "list.replace":
                assert "none!=list.replace(" in line
        else:
            assert results == [f"OMNIS TASK {idx+1:02x} {value}" for idx in range(roots)], (src, results)
        if cancel:
            assert "OMNIS CANCEL" + " 0000000000000001" * 3 in rows
        if limit or resource:
            denied += 1
        assert digest(image) == info["sha256"]
        return counts(rows)

    def live(inputs):
        nonlocal boots
        _, image, info = build(PACKET, ("--uart-io", "묶어응답"))
        assert info["lists"]["slotBytes"] == 4096
        if not qemu:
            return
        for data in inputs:
            msg = bytes([len(data)]) + data
            expected = msg[:1] + bytes(n % 256 for n in accumulate(data))
            output = boot(qemu, image, msg, 0, options=INPUT_CLOCK, max_output=1024)
            assert output == expected and digest(image) == info["sha256"]
            boots += 1
            if demo is not None:
                print(f"실제 직렬 입력 {msg.hex(' ')} · 응답 {output.hex(' ')}")

    if demo is not None:
        live([demo])
        return
    if stress:
        import random
        rng = random.Random(20261216)
        live([rng.randbytes(n) for n in range(256)])
        for us in (100, 1000, 1000000):
            c = check(waited(4096), "성공([11, 22, 99])", root([11, 22, 99]), us=us)
            assert c[3] >= 64
            c = check(cancelled(), "성공([11, 22])", root([11, 22]), us=us, cancel=True)
            assert c[3] >= 3
        for width in range(1, 65):
            unit = next(n for n in (1, 2, 4, 8) if width <= n*8)
            top = 1 << (width-1)
            for kind, values in (("signed", [-top, top-1]), ("unsigned", [top, top*2-1]),
                                 ("bits", [top, top-1])):
                tokens = [f"0b{v:0{width}b}" if kind == "bits" else str(v) for v in values]
                source = sequence(f"{kind}<{width}>", ",".join(tokens))
                stats = check(source, "[" + ", ".join(tokens) + "]", root(values), slot=unit*4096)
                assert stats == (2, 1, 0, 0, 0)
        for us in (100, 1000000):
            src, image, _ = build(competing(), ("--task", "early", "--task", "late"), us)
            assert run(exe, "run", src, "early") == "[11, 22]"
            assert run(exe, "run", src, "late") == "[3, 4, 5]"
            rows = boot(qemu, image, b"", 0, options=ICOUNT, max_output=8192).decode().splitlines()
            assert [r for r in rows if r.startswith("OMNIS TASK ")] == [
                f"OMNIS TASK 01 {root([11, 22])}", f"OMNIS TASK 02 {root([3, 4, 5])}"]
            assert counts(rows)[3] >= 9
            boots += 1
        assert boots == 456
        print("목록 추가 검사 · 직렬 입력 길이 0~255, 전환 간격 3가지와 보존·취소 6건, 1~64비트 세 종류 192건, 시작 작업 결과 보존 2건")
        return

    check(list_ticket(), "성공(성공([1, 2]))", root([1, 2]))
    check(SCORE, "60", ok(0, 60))
    check(WAVE, "성공(성공([0, -2000, 32767, 0, -32768]))",
          root([0, -2000, 32767, 0, -32768]), slot=8192)
    check(PACKET, "성공([255, 0, 3, 8])", root([255, 0, 3, 8]), slot=4096)
    live([b"", b"\0", bytes([255, 1, 3, 5]), bytes(range(255))])
    check(main(["return []"], INTS), "[]", root([]))
    check(main(["return [7,8]"], INTS), "[7, 8]", root([7, 8]), roots=16)
    for kind, items, width in (
        ("signed<3>", [-4, 3, 1], 1), ("unsigned<8>", [0, 255, 128], 1),
        ("signed<16>", [-32768, 32767, 0], 2), ("unsigned<17>", [0, 131071, 1], 4),
        ("signed<32>", [-(1 << 31), 0, (1 << 31)-1], 4),
        ("unsigned<64>", [(1 << 64)-1, 0], 8), ("integer", [-1, 1, 2, 3, 4, 5, 6], 8),
    ):
        check(sequence(kind, ",".join(map(str, items))), str(items), root(items), slot=width * 4096)
    for spelling in ("모름", "논리.모름", "logic.unknown_value"):
        check(sequence("논리", f"참,{spelling},거짓"), "[참, 모름, 거짓]", root([1, 2, 0]), slot=4096)
    check(main(["const 모름 value:11", "return [모름,7]"], INTS), "[11, 7]", root([11, 7]))
    check(logic("참,모름", "참,거짓"), "모름", ok(2, 2))
    check(logic("참,모름", "참,거짓", "!="), "모름", ok(2, 2))
    check(logic("참,모름,거짓", "참,거짓,참"), "거짓", ok(2, 0))
    check(main(["return ([5,6]=[5,6])"], "boolean"), "참", ok(1, 1))
    check(main(["return ([5,6]!=[5,6,7])"], "boolean"), "참", ok(1, 1))
    for index, want in ((-1, -7), (0, -7), (1, 5), (2, 7), (3, -7)):
        check(main(["const a value:[5,7]", some(f"list.at(a,{index})", "return item", none="return -7")]),
              str(want), ok(0, want))
        items = [9, 7] if index == 1 else [5, 9] if index == 2 else [5, 7]
        stats = check(replace(index), str(items), root(items))
        if qemu:
            assert stats[2] == int(1 <= index <= 2)

    series = check(append_series(4096), "4095", ok(0, 4095))
    forks = check(pressure(540), "[42, 43, 540]", root([42, 43, 540]))
    across = check(iterated(), "45", ok(0, 45))
    # Keep only the iterator's list reference. A packed array and a count
    # loop have to survive the same collections without becoming list roots.
    mixed = main(["var total type:integer value:0", "var xs type:list<integer> value:[1,2]",
                  "loop mode:each items:xs name:k\n@-1 set target:xs value:[0]"
                  "\n@-2 loop mode:each items:array<signed<8>,3>.of(-7,0,2) name:x"
                  "\n@-2-1 loop mode:times count:80\n@-2-1-1 const spare value:[3,4]"
                  "\n@-2-2 set target:total value:total*10+k+integer.widen(x)", "return total"])
    expected = 0
    for k in (1, 2):
        for x in (-7, 0, 2):
            expected = expected*10+k+x
    mixed_counts = check(mixed, str(expected), ok(0, expected), roots=2)
    if qemu:
        assert mixed_counts[3] > 0
    before = check(nested(210), "[5, 6, 7]", root([5, 6, 7]))
    if qemu:
        assert series == (1, 4095, 0, 0, 0)
        assert forks == (540, 1, 539, 8, 1078)
        assert across[3] >= 14 and before[3] >= 3
    for us in (100, 1000000):
        after = check(waited(600), "성공([11, 22, 99])", root([11, 22, 99]), us=us)
        stopped = check(cancelled(), "성공([11, 22])", root([11, 22]), us=us, cancel=True)
        if qemu:
            assert after[3] >= 9 and stopped[3] >= 3
    check(exhausted(64), "64", ok(0, 64))
    # Deliberately exceed this target's limits. The unrestricted host
    # succeeds. The device must stop at the right operation or tell its parent.
    check(exhausted(65), "65", "list.make", limit=True)
    check(exhausted(63, compare=True), "참", ok(1, 1))
    check(exhausted(64, compare=True), "참", "list.replace", limit=True)
    check(append_series(4097), "4096", "list.append", limit=True)
    check(denied_resource(), "성공(-2)", ok(8, 42), resource=True)
    # The host has additional storage forms. An unqualified name may be a
    # checked literal or a genuine reference. Preserve that decision on disk.
    for n, (source, expected) in enumerate([
        (logic("참,모름", "참,거짓"), "모름"),
        (main(["const 모름 value:11", "return [모름,7]"], INTS), "[11, 7]"),
        (main(["return 모름"], "논리"), "모름"),
        (sequence("논리", "참,모름,거짓"), "[참, 모름, 거짓]"),
    ]):
        for path in forms(exe, home, f"spelling{n}", source):
            assert run(exe, "run", path) == expected
            host += 1

    # A scoped worker crosses a 4096-byte boundary. Its caller receives the
    # actual bytes after the reader expires, including both zero and 255.
    raw = home / "data.bin"
    items = [0, 255, 44, 99, 109]
    raw.write_bytes(b"_" * 4093 + bytes(items))
    for flag, tool in (("--file-in", virt_file), ("--disk-in", virt_disk)):
        path, image, info = build(read_file(), (flag, "main"))
        assert run(exe, "run", path, "--read-file", raw) == f"성공(성공({items}))"
        host += 1
        if qemu:
            blob = image.with_suffix(".raw")
            tool.pack(raw, blob)
            opts = virt_disk.device(blob.name) if tool is virt_disk else ("-device", virt_file.loader(blob.name))
            rows = boot(qemu, image, b"", 0, options=(*ICOUNT, *opts), max_output=32768).decode().splitlines()
            assert [r for r in rows if r.startswith("OMNIS TASK ")] == [f"OMNIS TASK 01 {root(items)}"]
            assert counts(rows) == (1, 4, 0, 0, 0) and digest(image) == info["sha256"]
            if tool is virt_disk:
                assert any(r.startswith("OMNIS DISK 0000000000000002 ") for r in rows)
            boots += 1

    for source, reason in [
        (main(["return [[1],[2,3]]"], "list<list<integer>>"), "E_VIRT_CHANNEL"),
        (main(["const pipe value:channel.open<list<integer>>()", "return 1"]), "E_CHANNEL_TYPE")
    ]:
        invalid, output = home / "invalid.omni", home / "invalid.elf"
        invalid.write_bytes(source.encode())
        run(exe, "build", invalid, output, TARGET, "--task", "main", error=reason)
        assert invalid.read_bytes() == source.encode() and not output.exists()

    assert (builds, host, boots, denied) == (50, 61, 53 if qemu else 0, 4 if qemu else 0)
    print(f"기기 목록 · 실행 파일 {builds}개 재현, 일반 실행 {host}건, 빌드 거부 2건, "
          + (f"QEMU 부팅 {boots}건 중 기기 한도 {denied}건" if qemu else "기기 미지정"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--qemu", type=Path)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--demo-hex", type=bytes.fromhex)
    mode.add_argument("--stress", action="store_true")
    args = cli.parse_args()
    if (args.demo_hex is not None or args.stress) and not args.qemu:
        cli.error("추가 검사와 시연에는 --qemu가 필요합니다.")
    if args.demo_hex and len(args.demo_hex) > 255:
        cli.error("시연 입력은 0~255바이트입니다.")
    with TemporaryDirectory() as folder:
        suite(args.exe.resolve(strict=True), Path(folder), args.qemu.resolve(strict=True) if args.qemu else None,
              args.demo_hex, args.stress)
