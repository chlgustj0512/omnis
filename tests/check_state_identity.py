"""Check that declaration order, package layout and unrelated values cannot change a state."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from check_common_semantics import ICOUNT, TARGET, TRACE, boot, guest, ok
from check_linked_units import FULL, PUBLIC, libraries, main
from check_refactor import ROOT, digest, run
from check_target import inspect
from check_virt_file import some
from source_fixture import fixed_id, pin
from test_channels import fn, match

EXAMPLE = ROOT / "examples/systems/녹음상태.omni"
TASK = (TARGET, "--task", "main", TRACE)
PADS = ("", "const pad value:[1]", "const pad value:Box(v:참)")


def source(folder, text):
    path = folder / "app.omni"
    path.write_bytes(text.encode())
    return path


def rejected(exe, src, options, code):
    issue = inspect(exe, src, *options, error=code)["error"]
    image = src.with_suffix(".elf")
    result = subprocess.run([exe, "build", src, image, *options], capture_output=True, timeout=90)
    message = result.stderr.decode("utf8")
    assert result.returncode == 2 and not result.stdout and not image.exists(), result
    assert code in message and issue["id"] in message and issue["message"] in message, message
    assert f':{issue["line"]} [{issue["path"]}]' in message, message
    return issue


def declarations(exe, work, previous):
    matched = 0
    kind = "list<list<integer>>"
    cases = (
        ("input", [("w", kind)], "integer", "list.length(w)", "A::take0(w:[[],[]])"),
        ("output", [], kind, "[[2,4],[]]", "list.length(A::take0())"),
    )
    for name, inputs, result, body, call in cases:
        folder = work / name
        folder.mkdir()
        lib = fn(1, "take0" + PUBLIC, inputs, result, ["return " + body])
        # Same module and declaration in a second package with a different ID.
        flags = libraries(exe, folder, [lib, lib])
        helper = pin(lib, "u-0", 0, False)
        app = pin(main(call), "caller", 0, False)

        def second(text):
            return re.sub(r"^1(?=[- ])", "2", text, flags=re.M)

        for index, (text, options, path) in enumerate((
            (helper + second(app.replace("A::", "M::")), [], "1-1"),
            (app.replace("A::", "M::") + second(helper), [], "2-1"),
            (app, flags, "1-1"),
            (app, flags + FULL, "1-1"),
        )):
            src = source(folder, text)
            image = folder / f"order{index}.obc"
            run(exe, "build", src, image, *options)
            assert run(exe, "run", image) == "2"
            issue = rejected(exe, src, [*options, *TASK], "E_VIRT_CHANNEL")
            assert issue["declaredType"] == kind and issue["path"] == path, issue
            assert issue["id"] == fixed_id("u-0/0/1-1"), issue
            assert issue["file"] == (fixed_id("u-0") + ".ons" if options else str(src)), issue
            if previous:
                before = inspect(previous, src, *options, *TASK, error="E_VIRT_CHANNEL")["error"]
                matched += all(before.get(k) == issue[k] for k in ("id", "path", "file", "declaredType"))
    if previous:
        print(f"이전 선언 위치 일치 {matched}/8")

    # Language errors must still point to the bad argument in the caller.
    folder = work / "range"
    folder.mkdir()
    lib = fn(1, "take0" + PUBLIC, [("x", "signed<13>")], "integer", ["return 0"])
    flags = libraries(exe, folder, [lib])
    for value in (-4097, 4096):
        src = source(folder, pin(main(f"A::take0(x:{value})"), "caller", 0, True))
        for extra in ([], FULL):
            issue = rejected(exe, src, [*flags, *extra, *TASK], "E_RANGE")
            assert issue["id"] == fixed_id("caller/0/1-2") and issue["file"] == str(src), issue


def execution(exe, qemu, src, name, expected, tag=0, entry="main", flags=(), pad=False):
    display = ("거짓", "참", "모름")[expected] if tag else str(expected)
    outputs = []
    for mode, options in (
        ("host", ()), ("board", ("--rv64", entry)), ("virt", (TARGET, entry)),
        ("task", (TARGET, "--task", entry, TRACE)),
    ):
        # Lists and records used for this control only exist in the task profile.
        if pad and mode in ("board", "virt"):
            continue
        image = src.parent / (name + mode + (".elf" if options else ".obc"))
        report = inspect(exe, src, *flags, *options)
        stats = json.loads(run(exe, "build", src, image, *flags, *options, "--stats"))
        assert report["sha256"] == digest(image)
        if flags and mode == "host":
            assert (stats["reusedBodies"] > 0) == ("--recheck-libraries" not in flags), stats
        outputs.append(digest(image))
        if mode in ("host", "board"):
            got = run(exe, "run" if mode == "host" else "run-rv64", image)
            assert got == display, (name, mode, got, display)
        elif qemu:
            if mode == "virt":
                got = boot(qemu, image, b"", 0, options=ICOUNT, max_output=32768).decode().strip()
                assert got == "OMNIS " + ok(tag, expected), (name, got)
            else:
                got, _ = guest(qemu, image, ICOUNT)
                assert got == ok(tag, expected), (name, got)
    return outputs


def recording(exe, work, qemu):
    # Check the real result<integer,text> library in a repeated scalar call.
    # The two RV targets encode its error string differently.
    natural = ROOT / "src/stdlib/numbers/자연수.omni"
    positions = source(work, natural.read_text(encoding="utf8") + """
2 함수 주함수
2-1 출력 정수
2-2 변수 순서 종류:정수 값:0
2-3 변수 합계 종류:정수 값:0
2-4 반복 방식:정해진횟수 횟수:4096
2-4-1 대조 값:자연수::몫(전체:순서*44100,단위:1000)
2-4-1-1 경우 패턴:실패(문제)
2-4-1-1-1 반환 -1
2-4-1-2 경우 패턴:성공(위치)
2-4-1-2-1 바꾸기 대상:합계 값:합계+위치
2-4-2 바꾸기 대상:순서 값:순서+1
2-5 반환 합계
""")
    total = sum(ms*44100//1000 for ms in range(4096))
    execution(exe, qemu, positions, "positions", total, entry="주함수")
    text = EXAMPLE.read_text("utf8")
    src = source(work, text)
    execution(exe, qemu, src, "sample", 1234, entry="주함수")
    doc = work / "sample.ons"
    run(exe, "pack", doc, src)
    execution(exe, qemu, doc, "stored", 1234, entry="주함수")
    lib, app = text.split("\n\n")
    flags = libraries(exe, work, [lib.replace("모듈:녹음", "모듈:M")])
    for index, (caller, value) in enumerate((
        (app, 1234),
        (app.replace("있음(0)", "있음(-1)").replace("측정 대기", "재측정").replace("장치 오류", "중단"), 5289),
    )):
        src = source(work, pin(caller.replace("녹음::", "A::"), "caller", 0, True))
        first = execution(exe, qemu, src, f"linked{index}", value, entry="주함수", flags=flags)
        full = execution(exe, qemu, src, f"full{index}", value, entry="주함수", flags=flags + FULL)
        assert first == full, (first, full)


def read_option(value, pad):
    text = fn(1, "main", [], "integer", [
        *([pad] if pad else []),
        "const x type:option<integer> value:" + value,
        some("x", "return item", none="return 81"),
    ])
    if "Box" in pad:
        text += "8 record Box\n8-1 field v type:boolean\n"
    return text


def choices(exe, work, qemu):
    for i, (value, expected) in enumerate((("some(0)", 0), ("none", 81), ("some(-7)", -7))):
        for j, pad in enumerate(PADS):
            src = source(work, pin(read_option(value, pad), "read", 0, True))
            execution(exe, qemu, src, f"pad{i}{j}", expected, pad=bool(pad))

    # The high bit of a present integer is data. Zero is also data.
    values = ("none", "some(none)", "some(some(0))", "some(some(-9223372036854775808))")
    comparisons = [("option<integer>", left, "=", right, 1, int(i == j))
                   for i, left in enumerate(values) for j, right in enumerate(values)]
    comparisons.extend([
        ("integer", "some(9223372036854775807)", "!=", "some(-1)", 1, 1),
        ("integer", "some(-7)", "!=", "some(-7)", 1, 0),
        ("boolean", "some(false)", "=", "none", 1, 0),
        ("logic", "some(모름)", "=", "none", 2, 0),
        ("logic", "some(모름)", "=", "some(모름)", 2, 2),
        ("logic", "some(모름)", "!=", "some(참)", 2, 2),
    ])
    for k, (kind, left, op, right, tag, expected) in enumerate(comparisons):
        text = main("x" + op + "y", "logic" if tag == 2 else "boolean", [
            f"const x type:option<{kind}> value:{left}",
            f"const y type:option<{kind}> value:{right}",
        ])
        src = source(work, pin(text, "cmp", 0, True))
        execution(exe, qemu, src, f"cmp{k}", expected, tag)
    # Both the local symbol table and the task channel table must give
    # checked overflow the same meaning as the user-written reason.
    for i, literal in enumerate(("E_RANGE", "other")):
        for k in range(2):
            extra = ["const a type:option<integer> value:some(0)"] if k else []
            text = fn(1, "main", [], "boolean", [
                *extra, "const n type:unsigned<8> value:255",
                match("n + 1", [f'return e = "{literal}"'], ["return false"]),
            ])
            src = source(work, pin(text, "overflow", 0, True))
            execution(exe, qemu, src, f"range{i}{k}", int(i == 0), 1)
    return len(comparisons)


def limits(exe, work):
    # No guest pointer may come from a local symbol. An internal state
    # need not be a valid entry point result or an E_RANGE failure.
    count = 0
    outputs = {"reason": "result<integer,text>", "option": "option<integer>", "text-option": "option<text>"}
    for name, program, task_code in (
        ("length", main('text.byte_length("x")'), "E_VIRT_TYPE"),
        ("index", fn(1, "main", [], "integer", [
            some('text.byte_at("x",0)', "return item", none="return -9")]), "E_VIRT_CHANNEL"),
        ("reason", main('err("wrong")', "result<integer,text>"), None),
        ("option", main("some(0)", "option<integer>"), None),
        ("text-option", main('some("x")', "option<text>"), "E_VIRT_CHANNEL"),
    ):
        src = source(work, pin(program, name, 0, True))
        for flags, code in (((TARGET, "main"), "E_VIRT_TYPE"), (TASK, task_code)):
            if not code:
                continue
            issue = rejected(exe, src, flags, code)
            output = name in outputs
            path = "1-1" if output else "1-2"
            assert issue["id"] == fixed_id(f"{name}/0/{path}"), issue
            if output:
                assert issue["declaredType"] == outputs[name], issue
            count += 1
    return count


def baseline(previous, work):
    # For comparison only. Count actual builds independently of execution.
    rows = []
    for i, value in enumerate(("some(0)", "none", "some(-7)")):
        for j, pad in enumerate(PADS):
            folder = work / f"before{i}{j}"
            folder.mkdir()
            src = source(folder, pin(read_option(value, pad), "read", 0, True))
            rows.append((src, TASK))
    rows.extend([(EXAMPLE, (TARGET, "주함수")), (EXAMPLE, (TARGET, "--task", "주함수", TRACE))])
    outcomes = []
    for index, (src, flags) in enumerate(rows):
        image = work / f"before{index}.elf"
        proc = subprocess.run([previous, "build", src, image, *flags], capture_output=True, timeout=90)
        if proc.returncode:
            assert proc.returncode == 2 and not image.exists(), proc
            code = re.search(rb"\bE_[A-Z_]+\b", proc.stderr)
            assert code, proc
            outcomes.append(inspect(previous, src, *flags, error=code[0].decode())["error"]["code"])
        else:
            assert digest(image) == inspect(previous, src, *flags)["sha256"]
            outcomes.append("OK")
    print(f"이전 빌드 · {digest(previous)} · 선택 {outcomes[:9].count('OK')}/9, 녹음 {outcomes[9:].count('OK')}/2",
          outcomes)


def suite(exe, work, qemu, previous):
    declarations(exe, work, previous)
    if previous:
        baseline(previous, work)
    recording(exe, work, qemu)
    total = choices(exe, work, qemu)
    denied = limits(exe, work)
    print(f"상태와 선언 · 선언 위치 8건, 호출 오류 4건, 녹음 6건과 시간 위치 4,096개 합계, 선택 9건, 비교 {total}건, 범위 실패 이유 4건, 기기 거절 {denied}건 · "
          + ("시험 보드와 QEMU 단독·작업 실행 대조" if qemu else "시험 보드 실행, QEMU 미검증"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--qemu", type=Path)
    cli.add_argument("--previous", type=Path, help="이전판의 선언 위치와 빌드 결과도 보고")
    args = cli.parse_args()
    with TemporaryDirectory() as folder:
        suite(args.exe.resolve(strict=True), Path(folder).resolve(),
              args.qemu.resolve(strict=True) if args.qemu else None,
              args.previous.resolve(strict=True) if args.previous else None)
