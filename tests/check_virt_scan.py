"""Measure and verify list root scans across suspended RV64 tasks."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import digest, run
from check_target import inspect
from check_virt import EX, TARGET, boot
from check_virt_channels import ok
from check_virt_file import ARG, FILE, options, pack, some
from check_virt_input import ICOUNT as SERIAL_CLOCK, stream
from check_virt_latency import build, gaps, tasks_only
from check_virt_lists import counts, exhausted, root
from check_virt_tasks import ICOUNT, TRACE
from test_channels import choose, fn, match


def churn(n, start=1):
    return fn(start, "make0", [], "integer", [
        f"loop mode:times count:{n}\n@-1 const tmp value:[9,8]", "return 0"])


def recursive(descents, extra=0, n=128, *, start=1):
    # Alias a single live buffer in each caller. None of the references
    # can be dropped before the nested call returns.
    saved = [f"const hold{i} value:a" for i in range(extra)]
    used = "+".join([f"list.length(hold{i})" for i in range(extra)] or ["0"])
    step = fn(start+1, "step0", [("n", "integer"), ("a", "list<integer>")], "integer", [
        *saved, "var x type:integer value:0",
        choose("n > 0", "set target:x value:step0(n:n-1,a:a)", "set target:x value:make0()"),
        "return x+list.length(a)+" + used])
    return churn(n, start) + step + fn(start+2, "main", [], "integer", [f"return step0(n:{descents},a:[7])"])


def distinct(descents=58, n=100):
    # Every frame has a different list in the same slot at the same PC.
    step = fn(2, "step0", [("n", "integer")], "integer", [
        "const a value:[n,n+1]", "var x type:integer value:0",
        choose("n > 0", "set target:x value:step0(n:n-1)", "set target:x value:make0()"),
        some("list.at(a,1)", "return item+x", none="return -1")])
    return churn(n) + step + fn(3, "main", [], "integer", [f"return step0(n:{descents})"])


def peer(n=15000, number=4):
    return fn(number, "peer", [], "integer", ["var x type:integer value:0",
              f"loop mode:times count:{n}\n@-1 set target:x value:x+1", "return x"])


def allocating(n):
    return fn(4, "peer", [], "integer", ["var t type:integer value:0",
              f"loop mode:times count:{n}\n@-1 set target:t value:t+1\n@-2 const temp value:[t,1]", "return t"])


def family(cancel):
    child = fn(4, "child0", [("a", "list<integer>")], "result<list<integer>,text>", [
        "var x type:integer value:0", "loop mode:times count:8000\n@-1 set target:x value:x+1",
        "return ok(list.append(a,x))"])
    parent = fn(5, "parent0", [], "result<list<integer>,task.start_error>", [
        "const h value:propagate(task.start(child0(a:[11,22]),4000000))",
        "const y value:main()",
        *(["const cancelled value:task.cancel(h)"] if cancel else []),
        match("task.wait(h)", ["return ok([y])"], ["return ok(v)"])])
    return recursive(54, 16) + child + parent


def suspended(links, padding):
    # The peer collects while this stack is paused at a timer PC. With a
    # ticket, no completed list has yet been read into the parent at all.
    worker = fn(1, "worker", [], "result<list<integer>,text>", ["return ok([62,63,64])"])
    if links:
        keep = "const h value:propagate(task.start(worker()))"
        end = match("task.wait(h)", ["return ok([-2])"], ["return ok(v)"])
    else:
        keep = "const saved value:[11,22,33]"
        end = "return ok(saved)"
    expr = "+".join(["i"] + [f"pad{j}" for j in range(padding)])
    pads = [f"const pad{j} value:{j}" for j in range(padding)]
    parent = fn(2, "main", [], "result<list<integer>,task.start_error>", [
        keep, *pads, "var i type:integer value:0",
        f"loop mode:times count:9000\n@-1 set target:i value:{expr}", end])
    other = fn(3, "peer", [], "integer", [
        "loop mode:times count:600\n@-1 const tmp value:[77,88]", "return 42"])
    return worker + parent + other


def scan_count(rows):
    line, = (r for r in rows if r.startswith("OMNIS SCAN "))
    return int(line.split()[2], 16)


def expected(values):
    return [f"OMNIS TASK {i+1:02x} {v}" for i, v in enumerate(values)]


def faulty(n=2000):
    return fn(4, "peer", [], "integer", ["var x type:integer value:0",
        f"loop mode:times count:{n}\n@-1 set target:x value:x+1", f"return 10%(x-{n})"])


def corrected():
    # Run the real example unchanged as an ordinary function. Its value is
    # the first operand while a later argument forces collection in a callee.
    source = (EX / "collections/득점정정.omni").read_text("utf8")
    consume = fn(4, "verify0", [("k", "integer"), ("pair0", "득점기록")], "boolean", [
        "const changed value:record.copy(pair0,정정:없음)",
        "return (k=0) and (pair0.원본=[5,7]) and (pair0.정정=있음([5,8]))"
        " and (changed.원본=[5,7]) and (changed.정정=없음)"])
    return source + churn(300, 3) + consume + fn(5, "main", [], "boolean", [
        "return verify0(pair0:주함수(),k:make0())"])


def nested_lists():
    # A flag precedes the handles. Neither padding nor the option tag
    # may split a handle across two collector words.
    return ("1 record Pair0\n1-1 field src type:list<integer>\n1-2 field dst type:option<list<integer>>\n"
            "2 record Outer0\n2-1 field valid type:boolean\n2-2 field row0 type:Pair0\n"
            "2-3 field tail type:signed<16>\n" +
            fn(3, "change0", [("x", "Outer0")], "option<Outer0>", [
                "loop mode:times count:300\n@-1 const tmp value:[9,8]",
                "return some(record.copy(x,row0:record.copy(x.row0,dst:some([5,9]))))"]) +
            fn(4, "main", [], "boolean", [
                "const old0 value:Outer0(tail:-21,row0:Pair0(dst:some([]),src:[5,7]),valid:true)",
                "const y value:change0(x:old0)",
                "loop mode:times count:300\n@-1 const tmp value:[9,8]",
                some("y", "return (old0.row0.dst=some([])) and (item.row0.dst=some([5,9]))"
                     " and (item.row0.src=[5,7]) and item.valid and (integer.widen(item.tail)=-21)",
                     none="return false")]))


def checked_score(pos):
    # The first argument is temporarily the only owner of both lists.
    # Force collections in another argument, the callee and the caller.
    source = (EX / "collections/득점정정.omni").read_text("utf8")
    kind = "result<득점기록,text>"
    pressure = "loop mode:times count:300\n@-1 const tmp value:[9,8]"
    correct = fn(3, "정정하기", [("위치", "integer")], kind, [
        "const 점수 value:[5,7]",
        some("list.replace(점수,위치,8)", "return ok(득점기록(원본:점수,정정:some(item)))",
             none='return err("범위")')])
    forward = fn(4, "forward0", [("k", "integer"), ("prior0", kind)], kind, [
        pressure, "const p value:propagate(prior0)", "return ok(p)"])
    success = "(v.원본=[5,7]) and (v.정정=some([5,8]))" if pos == 2 else "false"
    failure = 'e="범위"' if pos != 2 else "false"
    return source + correct + forward + churn(180, 5) + fn(6, "main", [], "boolean", [
        f"const z value:forward0(prior0:정정하기(위치:{pos}),k:make0())",
        pressure, match("z", ["return "+failure], ["return "+success])])


def failed_score():
    # A failure can itself carry a record through an early return.
    source = (EX / "collections/득점정정.omni").read_text("utf8")
    return (source + fn(3, "fail0", [], "result<integer,득점기록>", ["return err(주함수())"]) +
            fn(4, "forward0", [], "result<boolean,득점기록>", [
                "const n value:propagate(fail0())", "return ok(n=3)"]) +
            fn(5, "main", [], "boolean", [
                "const z value:forward0()", "loop mode:times count:300\n@-1 const tmp value:[9,8]",
                match("z", ["return (e.원본=[5,7]) and (e.정정=some([5,8]))"], ["return false"])]))


def lookup(kind, case, file):
    source = (EX / "collections/득점정정.omni").read_text("utf8")
    t = f"result<option<득점기록>,{kind}>"
    read = case == "failed" and kind == "file.error"
    body = ["return ok(some(주함수()))"]
    if case == "missing":
        body = ["return ok(none)"]
    elif case == "failed":
        if read:
            body.insert(0, "const r value:propagate(file.open_read(inputFile))")
        elif kind == "channel.error":
            body[:0] = ["const rx value:propagate(channel.open<boolean>())",
                        "const v value:propagate(channel.recover(rx))"]
        else:
            body = ['return err("실패")' if kind == "text" else "return err(77)"]
    get = fn(3, "find0", ARG if read else [], t, body)
    forward = fn(4, "pass0", [("x", t)], t, ["const y value:propagate(x)", "return ok(y)"])
    # Even the inactive error arm must compile without a file device.
    failure = {"text": 'e="실패"', "integer": "e=77",
               "channel.error": 'channel.error_code(e)="still_open"',
               "file.error": 'file.error_code(e)="scope_required"'}[kind]
    failed = choose(failure, "return 3", "return -1")
    if kind == "file.error":
        failed = some("file.os_code(e)", "return -2", none=failed.replace("@", "@-1-1"))
    found = choose("(item.원본=[5,7]) and (item.정정=some([5,8]))", "return 1", "return -3")
    arg = "inputFile:inputFile" if read else ""
    return source + get + forward + fn(5, "main", ARG if file else [], "integer", [
        f"const answer value:pass0(x:find0({arg}))",
        "loop mode:times count:300\n@-1 const tmp value:[9,8]",
        match("answer", [failed], [some("v", found, none="return 2")])])


def returning_lists(width, repeat, *, checked=False, optional=False):
    # On the way out of the recursion, high words can be live only in
    # private return storage at the exact instant a peer starts a scan.
    fields = "".join(f"1-{j+1} field f{j} type:list<integer>\n" for j in range(width))
    args = ",".join(f"f{j}:[{j+1}]" for j in range(width))
    valid = " and ".join(f"(p.f{j}=[{j+1}])" for j in range(width))
    value = f"Batch0({args})"
    verify = f"set target:good value:good and {valid}"
    kind = "Batch0"
    if optional:
        kind, value = f"option<{kind}>", f"some({value})"
        verify = some("v", verify, name="p", none="return false")
    if checked or optional:
        kind, value = f"result<{kind},text>", f"ok({value})"
        step = match("make0(depth0:24)", ["return false"], [verify], ok="v" if optional else "p").replace("@", "@-1")
    else:
        step = "const p value:make0(depth0:24)\n@-2 "+verify
    make = fn(2, "make0", [("depth0", "integer")], kind, [
        choose("depth0=0", "return "+value, "return make0(depth0:depth0-1)")])
    body = fn(3, "main", [], "boolean", ["var good type:boolean value:true",
        f"loop mode:times count:{repeat}\n@-1 "+step, "return good"])
    return "1 record Batch0\n" + fields + make + body + fn(4, "churn", [], "integer", [
        "loop mode:times count:1600\n@-1 const tmp value:[9,8]", "return 42"])


def grouped_limit(reuse=False):
    decl = "1 record Pool0\n" + "".join(f"1-{j+1} field f{j} type:list<integer>\n" for j in range(16))
    vals = ",".join(f"f{j}:[{j+1}]" for j in range(16))
    lines = [f"const p{i} value:Pool0({vals})" for i in range(4)]
    expr = "+".join(f"list.length(p.f{j})" for j in range(16))
    size = fn(2, "size0", [("p", "Pool0")], "integer", ["return " + expr])
    used = "+".join(f"size0(p:p{i})" for i in range(4))
    if reuse:
        # A short failure now occupies the slot of a wide success. Keep
        # it live while filling all 64 cells. No old handle may survive.
        make = fn(3, "make0", [], "result<Pool0,text>", [f"return ok(Pool0({vals}))"])
        before = ["const former value:make0()", match("former", ["return -10"], [
            "조건 값:size0(p:v)!=16\n@-1 참일때\n@-1-1 return -11\n@-2 거짓일때"]),
            'const short0 value:result<Pool0,text>.err("skip")']
        after = match("short0", [choose('e="skip"', "return "+used, "return -2")], ["return -1"])
        return decl + size + make + fn(4, "main", [], "integer", before + lines + [after])
    return decl + size + fn(3, "main", [], "integer", lines + [
        "const extra value:[42]", f"return list.length(extra)+{used}"])


def suite(exe, folder, qemu):
    total = 0
    raw, blob = folder / "data.bin", folder / "device.bin"
    raw.write_bytes(b"abc")
    pack(raw, blob)

    def check(program, tasks, host, values, *, us=100, trace=True, fault=False, file=False):
        nonlocal total
        total += 1
        flags, clock, devices = (), ICOUNT, ()
        if file:
            flags, clock, devices = ("--read-file", raw), options(blob), (FILE, tasks[0])
        src, image, info = build(exe, folder, str(total), program, tasks[1:] if file else tasks,
                                 us, trace, devices=devices)
        assert run(exe, "run", src, tasks[0], *flags) == host
        if tasks == ["main"] and trace:
            target = inspect(exe, src, TARGET, FILE if file else "--task", "main", "--slice-us", us, TRACE)
            assert target["sha256"] == info["sha256"]
        if not qemu:
            return
        rows = boot(qemu, image, b"", 6 if fault else 0, options=clock, max_output=16384).decode().splitlines()
        got = tasks_only(rows)
        if fault:
            failed = got.pop()
            assert failed.startswith("OMNIS TASK 02 ERR 0a ")
            pc = int(failed.split()[-1], 16)
            assert any(r.get("function") == "peer" and r["start"] <= pc < r["end"] and
                       r.get("path") == "4-4" for r in info["ranges"])
        assert got == expected(values), got
        assert digest(image) == info["sha256"] and src.read_bytes() == program.encode()
        if not trace:
            assert not any(r.startswith("OMNIS SCAN ") for r in rows)
            return
        return scan_count(rows), counts(rows), rows

    for program in (corrected(), nested_lists(), returning_lists(16, 3)):
        result = check(program, ["main"], "참", [ok(1, 1)])
        if qemu:
            assert result[1][3] > 0
    for pos in (0, 2, 3):
        result = check(checked_score(pos), ["main"], "참", [ok(1, 1)])
        if qemu:
            # 780 scratch lists, the input and only on success the
            # replacement and two literal lists used for verification.
            assert result[1] == ((784, 0, 1, 12, 2) if pos == 2 else (781, 0, 0, 12, 0))
    result = check(failed_score(), ["main"], "참", [ok(1, 1)])
    if qemu:
        assert result[1] == (304, 0, 1, 4, 2)
    for kind in ("text", "integer", "channel.error", "file.error"):
        for case, value, file in (("found", 1, False), ("found", 1, True), ("missing", 2, False),
                                  ("failed", 3, kind == "file.error")):
            result = check(lookup(kind, case, file), ["main"], str(value), [ok(0, value)], file=file)
            if qemu:
                assert result[1] == ((304, 0, 1, 4, 2) if value == 1 else (300, 0, 0, 4, 0))
    get = fn(1, "find0", [], "result<option<list<integer>>,text>", ["return ok(some([5,7]))"])
    check(get + fn(2, "main", [], "boolean", [
        "const z value:find0()", "loop mode:times count:300\n@-1 const tmp value:[7,2]",
        match("z", ["return false"], [some("v", "return item=[5,7]", none="return false")])]),
        ["main"], "참", [ok(1, 1)])
    result = check(grouped_limit(reuse=True), ["main"], "64", [ok(0, 64)])
    if qemu:
        assert result[1] == (80, 0, 0, 1, 0)
    for optional in (False, True):
        result = check(returning_lists(8, 75, checked=True, optional=optional), ["main"] + ["churn"]*9, "참",
                       [ok(1, 1)] + [ok(0, 42)]*9, us=137)
        if qemu:
            assert result[1][0] == 9*1600 + 2*8*75 and result[1][3] > 0
            counters = [row.split()[3:] for row in result[2] if row.startswith("OMNIS SCHED ")]
            assert len(counters) == 10
            assert all(len(pair) == 2 and min(int(n, 16) for n in pair) > 0 for pair in counters)
    for us in (103, 137, 251):
        result = check(returning_lists(8, 75), ["main"] + ["churn"]*9, "참",
                       [ok(1, 1)] + [ok(0, 42)]*9, us=us)
        if qemu:
            assert result[1][0] == 9*1600 + 2*8*75 and result[1][3] > 0
    for depth, extra in [(0, 0), (16, 0), (60, 0), (60, 8), (54, 32)]:
        value = (depth + 1) * (extra + 1)
        result = check(recursive(depth, extra) + peer(), ["main", "peer"], str(value),
                       [ok(0, value), ok(0, 15000)])
        if qemu:
            assert result[1] == (129, 0, 0, 2, 0)
            if depth >= 54:
                assert result[0] > 0
    # Every task must keep its own result, including after a wrap at the
    # end of the physical task table and after returning from the last peer.
    for copies, reversed_order in [(1, False), (1, True), (4, False), (15, True)]:
        tasks = ["main"] + ["peer"] * copies
        answers = [ok(0, 1711)] + [ok(0, 15000)] * copies
        if reversed_order:
            tasks.reverse()
            answers.reverse()
        result = check(distinct() + peer(), tasks, "15000" if reversed_order else "1711", answers)
        if qemu:
            assert result[0] and result[1] == (159, 0, 0, 19, 0)
    for us in (100, 250, 1000, 1000000):
        work = recursive(54, 32) + peer()
        result = check(work, ["main", "peer"], "1815", [ok(0, 1815), ok(0, 15000)], us=us)
        if qemu:
            assert (result[0] > 0) == (us < 1000000)
        # A loan can hit a request for another allocation. It must not
        # run that operation twice, even under repeated collection.
        result = check(distinct() + allocating(320), ["main", "peer"], "1711",
                       [ok(0, 1711), ok(0, 320)], us=us)
        if qemu:
            assert result[1][0] == 479 and result[1][3] > 0
            if us == 100:
                assert result[0] > 0
    alone = check(distinct(), ["main"], "1711", [ok(0, 1711)])
    if qemu:
        assert alone[0] == 0
    check(distinct() + peer(), ["main", "peer"], "1711", [ok(0, 1711), ok(0, 15000)], trace=False)
    for cancel in (False, True):
        items = [935] if cancel else [11, 22, 8000]
        result = check(family(cancel), ["parent0"], f"성공({items})", [root(items)])
        if qemu:
            assert result[0] > 0
            if cancel:
                assert "OMNIS CANCEL" + " 0000000000000001" * 3 in result[2]
    result = check(recursive(54, 16) + faulty(), ["main", "peer"], "935", [ok(0, 935)], fault=True)
    if qemu:
        assert result[0] > 0
    for links in (False, True):
        items = [62, 63, 64] if links else [11, 22, 33]
        for padding in (0, 1, 3, 5, 12, 31):
            result = check(suspended(links, padding), ["main", "peer"], f"성공({items})",
                           [root(items), ok(0, 42)])
            if qemu:
                assert result[1] == (601, 0, 0, 9, 0)
    # All 64 live cells must still fail at the 65th make, even after
    # temporarily giving another task its private memory window.
    for name, code, start in (("full", exhausted(65), 2), ("grouped", grouped_limit(), 4)):
        total += 1
        src, image, info = build(exe, folder, name, code + peer(5000, start), ["main", "peer"])
        assert run(exe, "run", src, "main") == "65"
        if qemu:
            rows = boot(qemu, image, b"", 6, options=ICOUNT, max_output=16384).decode().splitlines()
            failed, other = tasks_only(rows)
            assert failed.startswith("OMNIS TASK 01 ERR 05 ") and other == f"OMNIS TASK 02 {ok(0, 5000)}"
            site = info["channels"]["sites"][-1]
            assert int(failed.split()[-1], 16) == site["pc"] and site["operation"] == "list.make"
            if name == "grouped":
                assert "const extra value:[42]" in code.splitlines()[site["line"]-1]
            assert counts(rows) == (64, 0, 0, 1, 0) and scan_count(rows) > 0
    print(f"목록 회수 검사 · 일반 실행 {total}건, " +
          (f"QEMU 부팅 {total}건, 재귀·자리 재사용·취소·오류 위치 확인" if qemu else "기기 미지정"))


def stress(exe, folder, qemu):
    # Saturate the task ring, then vary the relative position of timer
    # interrupts against the same list operations. Validate results even
    # where different interleavings legitimately change scan counts.
    total = 0
    for us in (100, 137, 509, 1000000):
        for size in (1, 2, 4, 8, 16):
            depth = 48 // size - 1
            workload = distinct(depth, 96)
            _, image, info = build(exe, folder, f"ring{total}", workload, ["main"] * size, us)
            answers = expected([ok(0, depth*(depth+1)//2)] * size)
            for shift in (4, 6, 8):
                options = ("-icount", f"shift={shift},align=off,sleep=off")
                rows = boot(qemu, image, b"", 0, options=options, max_output=16384).decode().splitlines()
                assert tasks_only(rows) == answers, (size, us, shift)
                assert counts(rows)[0] == 48 + 96 * size and counts(rows)[3] > 0
                assert digest(image) == info["sha256"]
                total += 1
    assert total == 60
    # Same byte order check used in the UART suite, with two other tasks.
    # No claim about which instruction received an external interrupt.
    payload = bytes(range(256)) * 4
    program = stream(len(payload)) + recursive(54, 16, start=3)
    for us in (100, 137, 250, 509, 1000):
        _, image, info = build(exe, folder, f"wire{us}", program, ["main", "sumall"], us,
                               devices=("--uart-in", "readone"))
        rows = boot(qemu, image, payload, 0, options=SERIAL_CLOCK, max_output=16384).decode().splitlines()
        assert tasks_only(rows) == expected([ok(0, 935), ok(0, 500500), ok(8, len(payload))])
        uart, = (r for r in rows if r.startswith("OMNIS UART ") and not r.endswith("IDLE"))
        size, _, _, errors = (int(x, 16) for x in uart.split()[2:])
        assert (size, errors) == (len(payload), 0) and scan_count(rows) > 0
        assert digest(image) == info["sha256"]
    print(f"회수 추가 검사 · 작업 수 5종, 전환 간격 4종, 가상 시계 3종 · 부팅 {total}건, 직렬 입력 1,024바이트 5건")


def measure(exe, folder, qemu, before, us):
    workloads = [(f"d{d}x{x}", recursive(d, x), (d+1)*(x+1), peer(), 15000)
                 for d, x in ((0, 0), (16, 0), (60, 0), (60, 8), (54, 32))]
    workloads.extend([("live", distinct(), 1711, peer(), 15000),
                      ("contended", distinct(), 1711, allocating(800), 800)])
    for name, program, value, other, other_value in workloads:
        answers = expected([ok(0, value), ok(0, other_value)])
        cases = {}
        for key, runner in (("before", before), ("after", exe)):
            if not runner:
                continue
            src, image, info = build(runner, folder, name+key, program+other, ["main", "peer"], us)
            assert run(runner, "run", src, "main") == str(value)
            cases[key] = gaps(qemu, image, info, answers, skip_requests=True)
        if before:
            left, right = cases["before"]["lists"], cases["after"]["lists"]
            # Interleaved allocation can change how often the pool fills.
            assert left[:3] == right[:3] and left[4] == right[4]
            if name != "contended":
                assert left == right
        print(json.dumps(dict(case=name, us=us, **cases)), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--qemu", type=Path)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--measure", action="store_true")
    mode.add_argument("--stress", action="store_true")
    cli.add_argument("--baseline", type=Path)
    cli.add_argument("--slice-us", type=int)
    args = cli.parse_args()
    if (args.measure or args.stress) and not args.qemu:
        cli.error("명령 수 측정과 추가 검사에는 --qemu가 필요합니다.")
    if (args.baseline or args.slice_us is not None) and not args.measure:
        cli.error("비교할 실행기와 전환 간격은 --measure와 함께 지정하세요.")
    runner = args.exe.resolve(strict=True)
    machine = args.qemu.resolve(strict=True) if args.qemu else None
    with TemporaryDirectory() as home:
        if args.measure:
            before = args.baseline.resolve(strict=True) if args.baseline else None
            measure(runner, Path(home).resolve(), machine, before,
                    100 if args.slice_us is None else args.slice_us)
        elif args.stress:
            stress(runner, Path(home).resolve(), machine)
        else:
            suite(runner, Path(home).resolve(), machine)
