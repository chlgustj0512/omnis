"""Run state values across real task boundaries and separate errors from absence."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_common_semantics import MAX, guest, host
from check_refactor import digest, run
from check_target import inspect as preview
from check_virt import TARGET, boot
from check_virt_channels import ok
from check_virt_disk import DISK
from check_virt_file import ERROR, FILE, byte, some, with_reader
from check_virt_tasks import ICOUNT, TRACE, request
from test_channels import fn, match
from test_file_sites import forms

FLAGS = TARGET, "--task", "main", TRACE


def state(tag, value=0):
    return f"OK 12 {tag:016x} {value % (1 << 64):016x}"


def ship(expr="ok(none)", kind="option<integer>", *, relay=False, scope=False, budget=None, error="text"):
    producer = fn(1, "make0", [], f"result<{kind},{error}>", ["return " + expr])
    err = f"task_reason<{error}>"
    limit = "" if budget is None else f",{budget}"
    launch = "task.scope" if scope else "task.start"
    body = [f"const h value:propagate({launch}(make0(){limit}))"]
    last = "h"
    if relay:
        producer += fn(2, "relay", [("ticket", f"task<{kind},{error}>")],
                       f"result<{kind},{err}>", ["return task.wait(ticket)"])
        body.append("const second value:propagate(task.start(relay(ticket:h)))")
        err, last = f"task_reason<{err}>", "second"
    body.append(f"return ok(task.wait({last}))")
    return producer + fn(3, "main", [], f"result<result<{kind},{err}>,task.start_error>", body)


def supervised(expr):
    # The enclosing scope reports unread child failures. A successful
    # missing result is not an error even if nobody reads the ticket.
    return fn(1, "make0", [], "result<option<integer>,text>", ["return " + expr]) + fn(
        2, "parent0", [], "result<integer,task.start_error>", [
            "const h value:propagate(task.start(make0()))", "return ok(19)"]) + fn(
        3, "main", [], "result<result<integer,task_reason<task.start_error>>,task.start_error>", [
            "const g value:propagate(task.scope(parent0()))", "return ok(task.wait(g))"])


def cancel_blocked():
    # No sender can win a race with cancel, even with a different scheduler.
    return fn(1, "reader", [("rx", "channel.receive_end<unsigned<8>>")],
              "result<option<unsigned<8>>,channel.error>", [
                  "const x value:propagate(channel.receive(rx))", "return ok(some(x))"]) + fn(
        2, "main", [], "result<result<option<unsigned<8>>,task_reason<channel.error>>,channel.error>", [
            "const rx value:propagate(channel.direct<unsigned<8>>())",
            match("task.start(reader(rx:rx))", ["return ok(ok(none))"], [
                "const accepted value:task.cancel(h)", "return ok(task.wait(h))"], "h")])


def repeat_reads():
    # Keep the earliest successful ticket across more than 64 other completions.
    return fn(1, "empty0", [], "result<option<integer>,text>", ["return ok(none)"]) + fn(
        2, "full0", [], "result<option<integer>,text>", ["return ok(some(0))"]) + fn(
        3, "main", [], "result<integer,task.start_error>", [
            "const first value:propagate(task.start(empty0()))",
            match("task.wait(first)", ["return ok(-1)"], [
                some("v", "return ok(-2)", none="const x value:0")]),
            "loop mode:times count:90\n@-1 const h value:propagate(task.start(full0()))\n@-2 " +
            match("task.wait(h)", ["return ok(-3)"], [
                some("v", "if (item != 0)\n@-1 then\n@-1-1 return ok(-7)\n@-2 else\n@-2-1 const saved value:item",
                     none="return ok(-4)")]).replace("@", "@-2"),
            match("task.wait(first)", ["return ok(-5)"], [
                some("v", "return ok(-6)", none="return ok(90)")])])


def symbol(info, text):
    names = dict(enumerate(info.get("textSymbols", ())))
    for row in info["channels"]["literals"]:
        assert row["symbol"] not in names
        names[row["symbol"]] = row["text"]
    key, = [i for i, name in names.items() if name == text]
    return key


def cases():
    def direct(expr, kind="option<integer>"):
        return fn(1, "main", [], kind, ["return " + expr])

    # Two outer results and thirty choices reach the language depth limit.
    deep = ship("ok(" + "some(" * 29 + "none" + ")" * 30, "option<" * 30 + "integer" + ">" * 30)
    yield "deep", deep, "성공(성공(" + "있음(" * 29 + "없음" + ")" * 31, state(1 << 29)
    yield "none", direct("none"), "없음", state(1)
    yield "zero", direct("some(0)"), "있음(0)", state(0)
    yield "nested", direct("some(none)", "option<option<integer>>"), "있음(없음)", state(2)
    yield "unknown", direct('some(unknown_value("대기"))', "option<observation<integer>>"), \
        '있음(미확인("대기"))', lambda info: state(2, symbol(info, "대기"))
    yield "min", ship(f"ok(some({-MAX-1}))"), f"성공(성공(있음({-MAX-1})))", state(0, -MAX-1)
    yield "max", ship(f"ok(some({MAX}))"), f"성공(성공(있음({MAX})))", state(0, MAX)
    last = (1 << 64) - 1
    yield "allbits", ship(f"ok(some(unsigned<64>.of({last})))", "option<unsigned<64>>"), \
        f"성공(성공(있음({last})))", state(0, last)
    yield "logic", ship("ok(some(logic.unknown_value))", "option<logic>"), "성공(성공(있음(모름)))", state(0, 2)
    yield "scope", ship("ok(confirmed(none))", "observation<option<integer>>", scope=True), \
        "성공(성공(확인(없음)))", state(2)
    yield "symbol-zero", ship('ok(unknown_value("E_RANGE"))', "observation<integer>"), \
        '성공(성공(미확인("E_RANGE")))', lambda info: state(1, symbol(info, "E_RANGE"))
    yield "relay", ship("ok(some(none))", "option<option<integer>>", relay=True), \
        "성공(성공(있음(없음)))", state(2)
    yield "failure", ship('err("사유")', relay=True), '성공(실패(실행실패(실행실패("사유"))))', \
        lambda info: f'FAIL 12 EXEC EXEC TEXT {symbol(info, "사유"):016x}'
    yield "number", ship("err(0)", error="integer"), \
        "성공(실패(실행실패(0)))", "FAIL 12 EXEC VALUE 0000000000000000"
    yield "limit", ship(budget=0, relay=True), "성공(실패(실행실패(작업중단(자원중단))))", \
        "FAIL 12 EXEC STOP resource"
    yield "start", ship(budget=-1), "실패(잘못된예산)", "FAIL 12 START bad_budget"
    yield "cancel", cancel_blocked(), "성공(실패(작업중단(취소)))", "FAIL 12 STOP cancelled"
    yield "unread", supervised("ok(none)"), "성공(성공(19))", ok(8, 19)
    yield "failed-child", supervised('err("문제")'), "성공(실패(작업중단(하위작업실패)))", "FAIL 08 STOP child_failed"
    yield "reuse", repeat_reads(), "성공(90)", ok(8, 90)


def compile_task(exe, doc, flags=FLAGS, image=None):
    image = image or doc.with_suffix(".elf")
    info = json.loads(run(exe, "build", doc, image, *flags, "--stats"))
    assert preview(exe, doc, *flags)["sha256"] == digest(image) == info["sha256"]
    return image, info


def isolated_entry(exe, work, qemu, previous=None):
    # The unrelated file task makes the front end use packed constructors.
    # Neither the board nor the scalar entry requires the file scheduler.
    grant = [("원본", "파일.읽기권한")]
    unrelated = fn(2, "idle", grant, "result<integer,text>", ["return ok(1)"])
    unrelated += fn(3, "other", grant, "result<result<integer,task_reason<text>>,task.start_error>",
                    ["const h value:propagate(task.scope(idle(원본:원본)))", "return ok(task.wait(h))"])
    u64 = (1 << 64) - 1
    cases = [
        ("result<integer,text>", "ok(41)", "성공(41)", ok(8, 41)),
        ("result<unsigned<64>,text>", f"ok(unsigned<64>.of({u64}))", f"성공({u64})", ok(9, u64)),
        ("result<integer,text>", 'err("x")', '실패("x")', lambda i: f'FAIL 08 TEXT {symbol(i, "x"):016x}'),
        ("option<integer>", "none", "없음", state(1)),
        ("result<option<integer>,text>", "ok(none)", "성공(없음)", state(1)),
        ("result<option<integer>,text>", "ok(some(0))", "성공(있음(0))", state(0)),
        ("observation<integer>", 'unknown_value("why")', '미확인("why")', lambda i: state(1, symbol(i, "why"))),
    ]
    for j, (kind, expr, expected, task) in enumerate(cases):
        for packed, suffix in enumerate(("", unrelated)):
            program = fn(1, "main", [], kind, ["return " + expr]) + suffix
            src, doc, code = forms(exe, work, f"state{j}-{packed}", program)
            for source in (src, doc, code):
                assert run(exe, "run", source, "main") == expected
            board = doc.with_suffix(".rv64.elf")
            run(exe, "build", doc, board, "--rv64", "main")
            report = preview(exe, doc, "--rv64", "main")
            assert digest(board) == report["sha256"]
            assert run(exe, "verify-rv64", board, doc, "main") == expected
            image, info = compile_task(exe, doc)
            if "option<integer>" in kind:
                outcome = dict(kind="ok" if kind.startswith("result") else "value", type="option<integer>",
                               value="some(0)" if expr == "ok(some(0))" else "none")
                assert report["valueChecks"]["outcomes"] == [outcome]
                assert preview(exe, doc, *FLAGS)["valueChecks"]["outcomes"] == [dict(outcome, task=1)]
            if previous:
                # 70bd828 had the packed handler only on the channel path.
                # The first two results use the scalar virt path.
                for flags, target in [(("--rv64", "main"), board), (FLAGS, image)]:
                    if packed and (target == board or j < 2):
                        prior = preview(previous, doc, *flags, error="E_RV_OP")
                        assert prior["error"]["operation"] == "make.variant"
                    else:
                        assert preview(previous, doc, *flags)["sha256"] == digest(target)
            if qemu:
                result, _ = guest(qemu, image, ICOUNT)
                assert result == (task(info) if callable(task) else task), (kind, expr, packed, result)
    print("독립 시작점 · 호출하지 않는 파일 작업 추가 전후 7종, 일반 실행과 보드 일치, 가상 기기 부팅", 14 if qemu else 0)


def nested_options(exe, work, qemu):
    # An absent innermost payload at the type depth limit needs bit 31.
    # A known logical unknown is an actual value, not a gap in the walk.
    kind = "option<"*32 + "integer" + ">"*32
    deep = "some("*31 + "none" + ")"*31
    korean = "있음("*31 + "없음" + ")"*31
    cases = [
        (kind, deep, deep, korean, state(1 << 31)),
        ("option<logic>", "some(logic.unknown_value)", "some(unknown)", "있음(모름)", state(0, 2)),
        ("option<option<integer>>", "some(none)", "some(none)", "있음(없음)", state(2)),
        ("option<integer>", "some(0)", "some(0)", "있음(0)", state(0, 0)),
        ("option<unsigned<64>>", f"some(unsigned<64>.of({2**64-1}))", f"some({2**64-1})",
         f"있음({2**64-1})", state(0, 2**64-1)),
    ]
    names = [f"choice{i}" for i in range(len(cases))]
    text = "".join(fn(i+1, names[i], [], ty, ["return " + expr]) for i, (ty, expr, *_) in enumerate(cases))
    src, doc, code = forms(exe, work, "deep-options", text)
    flags = [TARGET, *request(names)]
    image, _ = compile_task(exe, doc, flags)
    expected = [dict(kind="value", task=i, type=ty, value=value)
                for i, (ty, _, value, _, _) in enumerate(cases, 1)]
    for path in (src, doc):
        checks = preview(exe, path, *flags)["valueChecks"]
        assert checks["outcomes"] == expected and not checks["partial"]
    plain = run(exe, "check-target", doc, *flags).splitlines()
    for name, (_, _, _, value, _) in zip(names, cases, strict=True):
        assert run(exe, "run", code, name) == value
        assert any(line.endswith("값 반환 " + value) for line in plain)
    if qemu:
        lines = boot(qemu, image, b"", 0, options=ICOUNT, max_output=1024).decode().splitlines()
        assert lines == [f"OMNIS TASK {i:02x} " + row[-1] for i, row in enumerate(cases, 1)]
    print("선택 반환 · 32단계·있음(모름)·있음(없음)·0·부호 없는 64비트 최댓값 대조")


def mixed(exe, work, qemu):
    # Same raw discriminant (2) under two declarations. The second is an
    # inner failure, not a missing option. Keep the plain task format.
    program = (fn(1, "main", [], "result<option<integer>,text>", ["return ok(none)"]) +
               fn(2, "inner", [], "result<result<option<integer>,text>,text>", ['return ok(err("E_RANGE"))']) +
               fn(3, "plain", [], "integer", ["return 0"]))
    doc = host(exe, work, "mixed", program, "성공(없음)")
    flags = [TARGET, *request(["main", "inner", "plain"]), TRACE]
    image, info = compile_task(exe, doc, flags)
    assert [t.get("stateTag") for t in info["tasks"]] == [18, 18, None]
    # A literal error string carries no proven arithmetic failure site.
    checks = preview(exe, doc, *flags)["valueChecks"]
    assert checks["incompleteTasks"] == [2] and checks["outcomes"] == [
        dict(task=1, kind="ok", type="option<integer>", value="none"),
        dict(task=2, kind="unknown"), dict(task=3, kind="value", type="integer", value="0")]
    if qemu:
        lines = boot(qemu, image, b"", 0, options=ICOUNT, max_output=4096).decode().splitlines()
        assert [line for line in lines if line.startswith("OMNIS TASK ")] == [
            "OMNIS TASK 01 " + state(1), "OMNIS TASK 02 FAIL 12 INNER E_RANGE",
            "OMNIS TASK 03 " + ok(0, 0)], lines


def compare_images(exe, previous, work):
    # Use identical inputs on old and new compilers. Only compare the
    # *reserved* areas of programs that return different result types.
    programs = [
        ("scalar", fn(1, "main", [], "integer", ["return 7"]), ["--task"]),
        ("ordinary", ship("ok(0)", "integer"), ["--task"]),
        ("mapped", byte(0), [FILE, DISK]),
        ("optional", with_reader([match("file.byte_at(r,0)", ERROR, ["return ok(v)"])],
                                 "option<integer>"), [FILE, DISK]),
    ]
    def statements(info):
        return sum(r["end"] - r["start"] for r in info["ranges"] if r["kind"] == "statement")

    layouts = {}
    for name, program, targets in programs:
        src, doc, image = forms(exe, work, "control-" + name, program)
        old = src.with_suffix(".old.obc")
        run(previous, "build", doc, old)
        assert old.read_bytes() == image.read_bytes()
        for target in targets:
            flags = TARGET, target, "main", TRACE
            output = work / (name + target + ".elf")
            info = json.loads(run(exe, "build", doc, output, *flags, "--stats"))
            if name == "optional":
                preview(previous, doc, *flags, error="E_VIRT_CHANNEL")
                old_info = layouts[target]
                for key in ("contextBytes", "stackBytes", "tickets"):
                    assert info[key] == old_info[key], (key, info[key], old_info[key])
                print(target, "기기 파일 바이트", old_info["bytes"], info["bytes"],
                      "문장 바이트", statements(old_info), statements(info),
                      "작업 보관 영역", info["contextBytes"], info["stackBytes"], info["tickets"]["bytes"])
            else:
                before = output.with_suffix(".old.elf")
                run(previous, "build", doc, before, *flags)
                assert before.read_bytes() == output.read_bytes(), name
                if name == "mapped":
                    layouts[target] = info
    print("직전판과 일반 실행 파일 4건, 기존 기기 파일 4건 바이트 일치")


def suite(exe, work, qemu, previous, previous_entries=None):
    if previous:
        compare_images(exe, previous, work)
    count = rejected = 0
    for name, program, value, expected in cases():
        doc = host(exe, work, name, program, value)
        if previous:
            preview(previous, doc, *FLAGS, error="E_VIRT_CHANNEL")
            rejected += 1
        image, info = compile_task(exe, doc)
        want = expected(info) if callable(expected) else expected
        task, = info["tasks"]
        if want.split()[1] == "12":
            assert (task["stateEncoding"], task["stateTag"]) == ("tag-word/1", 18)
        else:
            assert "stateEncoding" not in task and "stateTag" not in task
        if qemu:
            result, lines = guest(qemu, image, ICOUNT)
            assert result == want, (name, result, want)
            if name == "reuse":
                waits, = [line for line in lines if line.startswith("OMNIS WAIT ")]
                assert int(waits.split()[2], 16) == 92
            if name == "cancel":
                cancel, = [line for line in lines if line.startswith("OMNIS CANCEL ")]
                assert [int(x, 16) for x in cancel.split()[2:]] == [1, 1, 1]
        count += 1
    mixed(exe, work, qemu)
    nested_options(exe, work, qemu)
    isolated_entry(exe, work, qemu, previous_entries)
    print(f"작업 상태 · 단일 시작점 {count}개, 혼합 시작점 3개 검사, "
          + (f"기기 부팅 {count+1}건" if qemu else "기기 실행 미검증")
          + (f", 직전판 거절 {rejected}건" if previous else ""))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--previous-entries", type=Path, help="독립 시작점의 직전판 70bd828 실행기")
    parser.add_argument("--qemu", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        suite(args.exe.resolve(strict=True), Path(tmp), args.qemu.resolve(strict=True) if args.qemu else None,
              args.previous.resolve(strict=True) if args.previous else None,
              args.previous_entries.resolve(strict=True) if args.previous_entries else None)
