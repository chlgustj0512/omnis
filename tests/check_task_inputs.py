"""Check named task arguments against independent values and the host VM."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from check_common_semantics import (DISK, FILE, ICOUNT, MAX, TARGET, TRACE, device, digest,
                                    fn, forms, guest, host, match, options, pack, pack_disk,
                                    preview, run, some)
from check_task_states import FLAGS, cases as output_cases, compile_task, state, symbol
from check_virt_channels import ok
from source_fixture import fixed_id

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/rv64/선택전달.omni"


def identity(kind, value, *, mode="start", budget=None):
    extra = "" if budget is None else f",{budget}"
    return fn(1, "take0", [("n", kind)], f"result<{kind},text>", ["return ok(n)"]) + fn(
        2, "main", [], f"result<result<{kind},task_reason<text>>,task.start_error>", [
            f"const h value:propagate(task.{mode}(take0(n:{value}){extra}))", "return ok(task.wait(h))"])


def all_masks(order):
    # The caller encodes the mask through eight positions. The receiver
    # must verify each payload (including zero) to recover that same mask.
    assert sorted(order) == list(range(8))
    choose = fn(1, "pick", [("n", "integer"), ("w", "integer"), ("i", "integer")], "option<integer>", [
        "if ((n % (2*w)) < w)\n@-1 then\n@-1-1 return none\n@-2 else\n@-2-1 return some(i)"])
    check = fn(2, "score", [("v", "option<integer>"), ("i", "integer"), ("w", "integer")], "integer", [
        some("v", "if (item = i)\n@-1 then\n@-1-1 return w\n@-2 else\n@-2-1 return -1000", none="return 0")])
    params = [(f"p{j}", "option<integer>") for j in range(8)]
    total = " + ".join(f"score(v:p{j},i:{j},w:{1<<j})" for j in range(8))
    worker = fn(3, "merge0", params, "result<integer,text>", [
        "loop mode:times count:128\n@-1 const tick value:1", f"return ok({total})"])
    args = ",".join(f"p{j}:pick(n:mask,w:{1<<j},i:{j})" for j in order)
    step = match("task.wait(h)", ["return ok(-999)"], [
        "if (v != mask)\n@-1 then\n@-1-1 return ok(-1-mask)\n@-2 else\n@-2-1 set target:mask value:mask+1"])
    return choose + check + worker + fn(4, "main", [], "result<integer,task.start_error>", [
        "var mask type:integer value:0",
        f"loop mode:times count:256\n@-1 const h value:propagate(task.start(merge0({args}),10000))\n@-2 " +
        step.replace("@", "@-2"), "return ok(mask)"])


def forwarded(value, *, budget=None):
    # Keep the named input and inspect it on either submission path.
    # On success the returned value comes strictly from the other task.
    kind = "result<option<integer>,text>"
    body = fn(1, "forward", [("data", kind)], kind, ["return data"])
    extra = "" if budget is None else f",{budget}"
    denied = match("saved", ["return ok(some(-21))"], ["return ok(some(-22))"], "alt", "refused")
    admit = match("saved", ["return task.wait(h)"], ["return task.wait(h)"], "v0", "e0")
    return body + fn(2, "main", [], "result<option<integer>,task_reason<text>>", [
        f"const saved type:{kind} value:{value}",
        match(f"task.start(forward(data:saved){extra})", [denied], [admit], "h", "rejection")])


def cleanup(value):
    close = fn(1, "finish0", [("saved", "option<integer>")], "result<boolean,text>", [
        some("saved", "return ok(true)", none='return err("missing")')])
    parent = fn(2, "parent0", [], "result<integer,task.start_error>", [
        f"const accepted value:propagate(task.cleanup(finish0(saved:{value})))", "return ok(17)"])
    return close + parent + fn(3, "main", [], "result<result<integer,task_reason<task.start_error>>,task.start_error>", [
        "const g value:propagate(task.scope(parent0()))", "return ok(task.wait(g))"])


def mixed(value):
    pair = "1 record Pair0\n1-1 field lo type:unsigned<64>\n1-2 field hi type:unsigned<64>\n"
    first = fn(2, "emit0", [], "result<integer,text>", ["return ok(99)"])
    child = fn(3, "read0", [("n", "option<integer>"), ("h", "task<integer,text>"), ("w", "Pair0")],
               "result<integer,text>", [
                   match("task.wait(h)", ['return err("task")'], [
                       "const total value:integer.widen(w.lo) + integer.widen(w.hi) + v",
                       some("n", "return ok(total + item)", none="return ok(total - 10)")])])
    return pair + first + child + fn(
        4, "main", [], "result<result<integer,task_reason<text>>,task.start_error>", [
            "const t value:propagate(task.start(emit0()))",
            f"const h value:propagate(task.start(read0(w:Pair0(lo:11,hi:300),n:{value},h:t)))",
            "return ok(task.wait(h))"])


def failed_task(budget):
    # Pass a task reason by value and preserve its text or stop case.
    worker = fn(1, "fail0", [], "result<integer,text>", ['return err("기록")'])
    relay = fn(2, "relay", [("why", "task_reason<text>")],
               "result<integer,task_reason<text>>", ["return err(why)"])
    return worker + relay + fn(
        3, "main", [], "result<result<integer,task_reason<task_reason<text>>>,task.start_error>", [
            f"const source0 value:propagate(task.start(fail0(),{budget}))",
            match("task.wait(source0)", [
                "const h value:propagate(task.start(relay(why:e)))", "return ok(task.wait(h))"],
                ["return ok(ok(-1))"])])


def hidden_list(value):
    kind = "option<list<integer>>"
    return fn(1, "take0", [("data", kind)], "result<integer,text>", [
        some("data", "return ok(list.length(item))", none="return ok(-1)")]) + fn(
        2, "main", [], "result<result<integer,task_reason<text>>,task.start_error>", [
            f"const h value:propagate(task.start(take0(data:{value})))", "return ok(task.wait(h))"])


def cases():
    kind = "option<integer>"
    yield "argument", identity(kind, "none"), "성공(성공(없음))", state(1)
    yield "zero", identity(kind, "some(0)", mode="scope"), "성공(성공(있음(0)))", state(0)
    for name, n in [("min", -MAX-1), ("max", MAX)]:
        yield name, identity(kind, f"some({n})"), f"성공(성공(있음({n})))", state(0, n)
    last = (1 << 64) - 1
    yield "allbits", identity("option<unsigned<64>>", f"some(unsigned<64>.of({last}))"), \
        f"성공(성공(있음({last})))", state(0, last)
    yield "logic", identity("option<logic>", "some(logic.unknown_value)"), "성공(성공(있음(모름)))", state(0, 2)
    yield "nested", identity("observation<option<integer>>", "confirmed(none)"), \
        "성공(성공(확인(없음)))", state(2)
    yield "unknown", identity("observation<integer>", 'unknown_value("대기")', mode="scope"), \
        '성공(성공(미확인("대기")))', lambda info: state(1, symbol(info, "대기"))
    yield "unknown-zero", identity("option<observation<integer>>", 'some(unknown_value("E_RANGE"))'), \
        '성공(성공(있음(미확인("E_RANGE"))))', lambda info: state(2, symbol(info, "E_RANGE"))
    yield "limit", identity(kind, "none", budget=0), "성공(실패(작업중단(자원중단)))", "FAIL 12 STOP resource"
    yield "no-job", identity(kind, "some(1)", budget=-1), "실패(잘못된예산)", "FAIL 12 START bad_budget"
    yield "captured", forwarded("ok(none)"), "성공(없음)", state(1)
    yield "captured-zero", forwarded("ok(some(0))"), "성공(있음(0))", state(0)
    yield "captured-error", forwarded('err("실패내역")'), '실패(실행실패("실패내역"))', \
        lambda info: f'FAIL 12 EXEC TEXT {symbol(info, "실패내역"):016x}'
    yield "declined", forwarded('err("실패내역")', budget=-1), "성공(있음(-21))", state(0, -21)
    yield "declined-ok", forwarded("ok(none)", budget=-1), "성공(있음(-22))", state(0, -22)
    yield "cleanup", cleanup("none"), "성공(실패(작업중단(하위작업실패)))", "FAIL 08 STOP child_failed"
    yield "cleanup-zero", cleanup("some(0)"), "성공(성공(17))", ok(8, 17)
    yield "wide", mixed("none"), "성공(성공(400))", ok(8, 400)
    yield "wide-zero", mixed("some(0)"), "성공(성공(410))", ok(8, 410)
    yield "reason", failed_task(3000), '성공(실패(실행실패(실행실패("기록"))))', \
        lambda info: f'FAIL 08 EXEC EXEC TEXT {symbol(info, "기록"):016x}'
    yield "stopped", failed_task(0), "성공(실패(실행실패(작업중단(자원중단))))", "FAIL 08 EXEC STOP resource"


def exclusions(exe, work):
    # The serialized document can reorder functions by ID. Check the
    # actual statement across both views, not its displayed number.
    for name, arg, n in [("no-list", "none", -1), ("has-list", "some([7,8])", 2)]:
        paths = forms(exe, work, name, hidden_list(arg))
        for path in paths:
            assert run(exe, "run", path) == f"성공(성공({n}))"
        for path in paths[:2]:
            code = "E_VIRT_CHANNEL"
            issue = preview(exe, path, *FLAGS, error=code)["error"]
            assert issue["id"] == fixed_id(f"{name}/0/2-2") and "option<list<integer>>" in issue["message"]
            image = path.with_suffix(".elf")
            run(exe, "build", path, image, *FLAGS, error=code)
            assert not image.exists()

    # A refused task must not silently discharge an unhandled failure.
    program = forwarded("ok(none)").replace("data:saved", "data:ok(none)")
    source = work / "orphan.omni"
    source.write_text(program, encoding="utf8")
    run(exe, "run", source, error="E_UNHANDLED")
    issue = preview(exe, source, *FLAGS, error="E_UNHANDLED")["error"]
    assert "작업" in issue["message"] and issue["path"] == "2-3", issue


def files(exe, work, qemu, previous, exhaustive):
    normal = EXAMPLE.read_text(encoding="utf8")
    assert normal.count("위치:1") == 1
    rows = [(b"", "성공(성공(없음))", state(1)), (b"\x00", "성공(성공(있음(없음)))", state(2))]
    numbers = {0, 1, 255, 256, 0x1234, 0x8000, 0xffff}
    if exhaustive:
        numbers.update(range(256))
        numbers.update(n << 8 for n in range(256))
    for n in sorted(numbers):
        rows.append((n.to_bytes(2, "little"), f"성공(성공(있음(있음({n}))))", state(0, n)))
    boots = 0
    for name, program, inputs in [
        ("bytes", normal, rows),
        ("bad-offset", normal.replace("위치:1", "위치:-1"),
         [(b"\x00", "성공(실패(실행실패(파일위치범위밖)))", None)]),
    ]:
        paths = forms(exe, work, name, program)
        builds = {}
        for target in FILE, DISK:
            flags = TARGET, target, "주함수", TRACE
            if previous:
                preview(previous, paths[1], *flags, error="E_VIRT_CHANNEL")
            image, info = compile_task(exe, paths[1], flags, work / (name + target + ".elf"))
            builds[target] = image, info
        raw = work / (name + ".dat")
        for k, (payload, expected, result) in enumerate(inputs):
            raw.write_bytes(payload)
            for path in paths:
                assert run(exe, "run", path, "--read-file", raw) == expected, (name, path, k)
            if not qemu:
                continue
            for target, (image, info) in builds.items():
                blob = work / f"{name}{target}-{k}.bin"
                assert (pack if target == FILE else pack_disk)(raw, blob) == len(payload)
                opts = options(blob) if target == FILE else (*ICOUNT, *device(blob.name))
                want = result or f'FAIL 12 EXEC TEXT {symbol(info, "offset_range"):016x}'
                actual, _ = guest(qemu, image, opts)
                assert actual == want, (name, k, target, actual, want)
                assert digest(image) == info["sha256"] and raw.read_bytes() == payload
                boots += 1
    return boots


def compare_sizes(exe, work):
    # Three different signatures on the current compiler only. These
    # are static image and reservation sizes, never runtime peak usage.
    for name, kind, value in [
        ("plain", "integer", "0"), ("empty", "option<integer>", "none"),
        ("present", "option<integer>", "some(0)"),
    ]:
        folder = work / name
        folder.mkdir()
        _, doc, code = forms(exe, folder, "sample", identity(kind, value))
        image, info = compile_task(exe, doc)
        size = sum(r["end"] - r["start"] for r in info["ranges"] if r["kind"] == "statement")
        print(name, "일반 실행 파일", code.stat().st_size, "기기 파일", image.stat().st_size,
              "문장", size, "작업 상태·표·스택", info["contextBytes"], info["tickets"]["bytes"], info["stackBytes"])


def compare_legacy(exe, previous, work):
    # The same register helper also serves ordinary calls. Compare a
    # direct call on all three targets and the previous task result corpus.
    program = fn(1, "read0", [("x", "option<integer>"), ("k", "integer")], "integer", [
        some("x", "return item + k", none="return -1")]) + fn(
        2, "main", [], "integer", ["return read0(k:16,x:some(-7))"])
    doc = host(exe, work, "normal", program, "9")
    rows = [(doc, flags) for flags in [("--rv64",), (TARGET, "main"), FLAGS]]
    for name, source, _, _ in output_cases():
        doc = forms(exe, work, "prior-" + name, source)[1]
        rows.append((doc, FLAGS))
    for i, (doc, flags) in enumerate(rows):
        before, after = (work / f"compare-{i}-{j}.elf" for j in (0, 1))
        run(previous, "build", doc, before, *flags)
        run(exe, "build", doc, after, *flags)
        assert before.read_bytes() == after.read_bytes(), (doc, flags)
    print(f"기존 일반 호출과 작업 결과 기기 파일 {len(rows)}개 직전판 일치")


def suite(exe, work, qemu, previous, exhaustive):
    if previous:
        compare_legacy(exe, previous, work)
        compare_sizes(exe, work)
    count = 0
    for name, program, expected, answer in cases():
        doc = host(exe, work, name, program, expected)
        if previous:
            preview(previous, doc, *FLAGS, error="E_VIRT_CHANNEL")
            old = doc.with_suffix(".previous.obc")
            run(previous, "build", doc, old)
            assert old.read_bytes() == doc.with_suffix(".obc").read_bytes()
        image, info = compile_task(exe, doc)
        want = answer(info) if callable(answer) else answer
        if qemu:
            got, _ = guest(qemu, image, ICOUNT)
            assert got == want, (name, got, want)
        count += 1
    exclusions(exe, work)
    for n, order in enumerate([range(8), [4, 0, 7, 2, 5, 1, 3, 6]]):
        doc = host(exe, work, f"slots{n}", all_masks(order), "성공(256)")
        for us, sleeps in [(1000000, 0), (100, 256)]:
            flags = (*FLAGS, "--slice-us", us)
            image, _ = compile_task(exe, doc, flags, work / f"slots{n}-{us}.elf")
            if qemu:
                got, trace = guest(qemu, image, ICOUNT)
                assert got == ok(8, 256)
                wait, = [line for line in trace if line.startswith("OMNIS WAIT ")]
                assert [int(x, 16) for x in wait.split()[2:]] == [256, sleeps], wait
    boots = files(exe, work, qemu, previous, exhaustive)
    print(f"작업 입력 · 상태 {count}건, 인자 8개의 256조합 × 두 순서 × 두 전환 간격, 자원과 미처리 실패 거절, "
          + (f"기기 부팅 {count+4}건과 파일 {boots}건" if qemu else "기기 실행 미검증")
          + (f", 직전판 상태 입력 거절 및 일반 실행 파일 일치 {count}건" if previous else ""))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--qemu", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--byte-sweep", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        suite(args.exe.resolve(strict=True), Path(tmp), args.qemu.resolve(strict=True) if args.qemu else None,
              args.previous.resolve(strict=True) if args.previous else None, args.byte_sweep)
