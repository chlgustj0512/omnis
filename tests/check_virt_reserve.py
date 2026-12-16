"""Check admission and release of real RV64 list capacity, including refusals."""
import argparse
from itertools import accumulate
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import digest, run
from check_virt import EX, TARGET, boot
from check_virt_channels import ok
from check_virt_file import some
from check_virt_input import ICOUNT as SERIAL_CLOCK
from check_virt_latency import build, cancelled_copy, compared, gaps, parallel, tasks_only
from check_virt_lists import (INTS, PACKET, counts, denied_resource, exhausted, main,
                              pressure, replace, root, waited)
from check_virt_scan import distinct, expected, peer
from check_virt_tasks import ICOUNT, TRACE, request
from test_channels import RX, fn, match
from virt_scope_cases import read_scope_trace

WAVE = EX / "systems/파형차이.omni"
RESERVE = "--list-reserve"


def crowd(n):
    # A child cannot use the parent's guaranteed last slot.
    work = [f"const a{i} value:[{i}]" for i in range(n)]
    used = "+".join(f"list.length(a{i})" for i in range(n))
    child = fn(1, "crowd", [], "result<integer,text>", work + [f"return ok({used})"])
    return child + fn(2, "main", [], "result<list<integer>,task.start_error>", [
        "const h value:propagate(task.start(crowd()))",
        match("task.wait(h)", ["return ok([41,42])"], ["return ok([v,42])"])])


def gate(n, garbage=0):
    # Keep n distinct lists until AFTER the start and wait. The negative
    # results distinguish rejection from a child that started and failed.
    prefix = [f"const a{i} value:[{i}]" for i in range(n)]
    if garbage:
        prefix.append(f"loop mode:times count:{garbage}\n@-1 const d value:[11]")
    used = "+".join(f"list.length(a{i})" for i in range(n))
    child = fn(1, "writer", [("arg0", INTS)], "result<integer,text>", [
        "const xs value:list.append([1],list.length(arg0))", "return ok(list.length(xs))"])
    return child + fn(2, "main", [], "integer", prefix + [
        match(f"task.start(writer(arg0:a{n-1}))", [f"return -({used})"], [
            match("task.wait(h)", ["return -999"], [f"return v+{used}"])], "h", "bad")])


def sleeping():
    return fn(1, "hold0", [("wire", RX)], "result<integer,channel.error>", [
        "const b value:propagate(channel.receive(wire))", "return ok(list.length([b]))"])


def revoke(n):
    give = fn(2, "give0", [], "result<integer,text>", ["return ok(list.length([33]))"])
    step = match("task.start(hold0(wire:pipe))", ["return ok(-1)"], [
        match("task.start(give0())", [
            "const stop0 value:task.cancel(h)",
            match("task.wait(h)", ["set target:total value:total+1"], ["return ok(-3)"], "yes", "no0")],
            ["const quit0 value:task.cancel(h)", "return ok(-2)"], "g", "no1")], "h", "no2")
    body = (f"loop mode:times count:{n}\n@-1 const pipe value:propagate(channel.direct<unsigned<8>>())"
            "\n@-2 " + step.replace("@", "@-2"))
    return sleeping() + give + fn(3, "main", [], "result<integer,channel.error>", [
        "var total type:integer value:0", body, match("task.start(give0())", ["return ok(-4)"], [
            match("task.wait(done0)", ["return ok(-5)"], ["return ok(total+v)"])], "done0", "no3")])


def cancel_without_wait(op):
    worker = fn(2, "join0", [], "result<integer,text>", ["return ok(list.length([1,2]))"])
    return sleeping() + worker + fn(3, "main", [], "result<integer,channel.error>", [
        "const pipe value:propagate(channel.direct<unsigned<8>>())",
        match(f"task.{op}(hold0(wire:pipe))", ["return ok(-1)"], [
            "const stop0 value:task.cancel(h)", "const twice value:task.cancel(h)",
            match("task.start(join0())", ["return ok(-2)"], [
                match("task.wait(done0)", ["return ok(-3)"], ["return ok(v)"])], "done0", "bad0")
        ], "h", "bad1")])


def deferred():
    commit = fn(1, "flush0", [("a", INTS)], "result<integer,text>", [
        "const b value:list.append([9],list.length(a))", "return ok(list.length(b))"])
    body = fn(2, "body", [], "result<integer,task.start_error>", [
        "const a value:[11,12]", "const h value:propagate(task.cleanup(flush0(a:a)))",
        "return ok(7)"])
    return commit + body + fn(3, "main", [], "result<integer,task.start_error>", [
        "const h value:propagate(task.scope(body()))",
        match("task.wait(h)", ["return ok(-3)"], ["return ok(v)"])])


def reader():
    worker = fn(1, "read0", [("a", INTS)], "result<integer,text>", [
        some("list.at(a,2)", "return ok(item)", none="return ok(-1)")])
    return worker + fn(2, "main", [], "result<integer,task.start_error>", [
        "const h value:propagate(task.start(read0(a:[11,22])))",
        match("task.wait(h)", ["return ok(-3)"], ["return ok(v)"])])


def sole_argument():
    # At admission only the outgoing argument names [42]. A sweep which
    # misses the argument will recycle its slot for the child's [7].
    child = fn(1, "read0", [("a", INTS)], "result<integer,text>", [
        "const b value:[7]",
        some("list.at(a,1)", "return ok(item+list.length(b))", none="return ok(-1)")])
    return child + fn(2, "main", [], "result<integer,task.start_error>", [
        "const a value:[42]", "loop mode:times count:63\n@-1 const d value:[11]",
        "const h value:propagate(task.start(read0(a:a)))",
        match("task.wait(h)", ["return ok(-3)"], ["return ok(v)"])])


def indirect():
    # Only the recursive helper allocates. Its task entry calls it normally.
    return fn(1, "create0", [("size0", "integer")], "integer", [
        "var x type:integer value:0",
        "if (size0 > 0)\n@-1 then\n@-1-1 set target:x value:create0(size0:size0-1)"
        "\n@-2 else\n@-2-1 set target:x value:list.length([size0])", "return x+1"
    ]) + fn(2, "run0", [], "result<integer,text>", ["return ok(create0(size0:9))"]) + fn(
        3, "main", [], "result<integer,task.start_error>", [
            "const h value:propagate(task.start(run0()))",
            match("task.wait(h)", ["return ok(-1)"], ["return ok(v)"])])


def fault():
    return fn(1, "bad0", [], "result<integer,text>", [
        "const buf value:[1,2]", "return ok(19%(list.length(buf)-2))"
    ]) + fn(2, "main", [], "result<integer,task.start_error>", [
        "const a value:[1,2]", "const h value:propagate(task.start(bad0()))",
        match("task.wait(h)", ["return ok(-3)"], ["return ok(v)"])])


def counters(rows, name):
    row, = [s for s in rows if s.startswith(f"OMNIS {name} ")]
    return tuple(int(x, 16) for x in row.split()[2:])


def rejected(exe, folder):
    writer = main(["return list.length([1])"])
    basic = ["--task", "main"]
    cases = [(writer, basic, [n]) for n in ("0", "-1", "65", "1.1", "", "4"*500)]
    cases.extend([(writer, [], [2]), (writer, basic, [1, RESERVE, 2]), (writer, basic*2, [33]),
                  (main(["return 7"]), basic, [1]),
                  (main(["var a type:list<integer> value:[]", "return list.length(a)"]), basic, [1])])
    for body, flags, option in cases:
        src, dst = folder/"bad.omni", folder/"bad.elf"
        src.write_bytes(body.encode())
        run(exe, "build", src, dst, TARGET, *flags, RESERVE, *option, error="E_ARGUMENT")
        assert not dst.exists() and src.read_bytes() == body.encode()
    return len(cases)


def suite(exe, folder, qemu):
    total = 0

    def check(source, n, host, values, stats=None, *, tasks=("main",), writers=None,
              children=(), us=100, trace=True, error=None, scans=None, starts=None):
        nonlocal total
        total += 1
        if writers is None:
            writers = [n] * len(tasks)
        src, image, info = build(exe, folder, str(total), source, tasks, us, trace,
                                 devices=(RESERVE, n))
        assert info["lists"]["reservation"] == {"perWriter": n, "initial": sum(writers)}
        assert [t["reservedLists"] for t in info["tasks"]] == writers
        sites = info["channels"]["sites"]
        assert [s["reservedLists"] for s in sites if s["operation"] in
                ("start", "scope", "cleanup")] == list(children)
        # Instrumentation of source ranges must have no effect on the guest.
        again = image.with_suffix(".again.elf")
        opts = [*request(tasks), RESERVE, n, "--slice-us", us] + ([TRACE] if trace else [])
        report = json.loads(run(exe, "build", src, again, TARGET, *opts))
        assert report == {k: v for k, v in info.items() if k != "ranges"}
        assert digest(again) == info["sha256"] and src.read_bytes() == source.encode()
        if host.startswith("E_"):
            run(exe, "run", src, tasks[0], error=host)
        else:
            assert run(exe, "run", src, tasks[0]) == host
        if not qemu:
            return
        rows = boot(qemu, image, b"", 6 if error else 0, options=ICOUNT, max_output=32768).decode().splitlines()
        assert digest(image) == info["sha256"]
        got = tasks_only(rows)
        if error:
            failure = got.pop(0)
            assert failure.startswith(f"OMNIS TASK 01 ERR {error} ")
            pc = int(failure.split()[-1], 16)
            if error == "05":
                assert any(s["operation"] == "list.make" and pc == s["pc"] for s in sites)
            else:
                assert any(r.get("function") == "bad0" and r["start"] <= pc < r["end"]
                           for r in info["ranges"])
        assert got == expected(values), (total, rows)
        if not trace:
            assert not any(r.startswith("OMNIS RESERVE") for r in rows)
            return
        budget = counters(rows, "RESERVE")
        issued, spent, returned, refused, remaining = budget
        assert issued == spent + returned and not remaining and spent <= counts(rows)[0]
        assert budget == stats, (total, stats, budget, rows)
        if scans is not None:
            assert counts(rows)[3] == scans, (total, counts(rows))
        if starts is not None:
            assert counters(rows, "CHANNEL")[1] == starts
        if any(r.startswith("OMNIS GROUP ") for r in rows):
            read_scope_trace(rows, info, len(tasks))
        return rows

    bad = rejected(exe, folder)
    wave = WAVE.read_text(encoding="utf8")
    delta = [0, 120, 180, -200, -150, 50]
    for n in (1, 32, 33, 64):
        started = 2 if n <= 32 else 1
        check(wave, n, f"성공({delta})", [root(delta)], (n*started, 2, n*started-2, 2-started, 0),
              children=[n], tasks=["주함수"], starts=started, scans=0)
    check(wave, 33, f"성공({delta})", [root(delta)], tasks=["주함수"], children=[33], trace=False)
    check(reader(), 64, "성공(22)", [ok(8, 22)], (64, 1, 63, 0, 0), children=[0], scans=0)
    check(sole_argument(), 2, "성공(43)", [ok(8, 43)], (4, 3, 1, 0, 0), children=[2], scans=1)
    check(indirect(), 64, "성공(11)", [ok(8, 11)], (64, 1, 63, 0, 0), writers=[0], children=[64], scans=0)
    # Space is reclaimable but no task context can be granted. Admission
    # must not leave credits behind or misreport the cause of the refusal.
    check(gate(2, 62) + peer(100, 3), 2, "4", [ok(0, -2)] + [ok(0, 100)]*15,
          (2, 2, 0, 0, 0), tasks=["main"] + ["peer"]*15, writers=[2] + [0]*15,
          children=[2], scans=1, starts=16)
    check(distinct(), 2, "1711", [ok(0, 1711)], (2, 2, 0, 0, 0), scans=19)
    check(pressure(200), 64, "[42, 43, 200]", [root([42, 43, 200])], (64, 64, 0, 0, 0), scans=3)
    check(exhausted(65), 64, "65", [], (64, 64, 0, 0, 0), error="05", scans=1)
    check(fault(), 32, "E_ZERO_DIVIDE", [], (64, 2, 62, 0, 0), children=[32], error="0a")
    check(denied_resource(), 64, "성공(-2)", [ok(8, 42)], (64, 1, 63, 0, 0), writers=[0], children=[64])
    for index in (0, 1, 3):
        value = [9, 7] if index == 1 else [5, 7]
        spent = 1 + int(index == 1)
        check(replace(index), 2, str(value), [root(value)], (2, spent, 2-spent, 0, 0))
    # Unrestricted host results are recorded separately in pressure cases.
    for live in (63, 64):
        value = [63 if live == 63 else 41, 42]
        check(crowd(live), 1, f"성공([{live}, 42])", [root(value)], (2, 2, 0, 0, 0),
              children=[1], scans=live-63)
    for live, dead, n in [(8, 53, 8), (8, 56, 8), (62, 2, 2), (63, 0, 2), (63, 1, 2), (64, 0, 1)]:
        admitted = live+n <= 64
        spent = min(live, n) + admitted
        granted = n*(1+admitted)
        check(gate(live, dead), n, str(live+2), [ok(0, live+2 if admitted else -live)],
              (granted, spent, granted-spent, int(not admitted), 0), children=[n], scans=1, starts=1+admitted)
    for n in (32, 33):
        check(deferred(), n, "성공(7)", [ok(8, 7 if n == 32 else -3)],
              (64, 2, 62, 0, 0) if n == 32 else (33, 1, 32, 1, 0),
              writers=[0], children=[n, n], starts=3 if n == 32 else 2, scans=0)
    for us in (100, 1000000):
        for op in ("start", "scope"):
            rows = check(cancel_without_wait(op), 64, "성공(2)", [ok(8, 2)], (128, 1, 127, 0, 0),
                         writers=[0], children=[64, 64], us=us, scans=0)
            if qemu:
                assert counters(rows, "CANCEL") == (2, 1, 1)
        rows = check(revoke(70), 64, "성공(-2)", [ok(8, 71)], (4544, 1, 4543, 70, 0),
                     writers=[0], children=[64]*3, us=us, scans=0, starts=72)
        if qemu:
            assert counters(rows, "CANCEL") == (70, 70, 70)
        check(waited(200), 16, "성공([11, 22, 99])", [root([11, 22, 99])],
              (32, 17, 15, 0, 0), children=[16], us=us, scans=3)
        rows = check(compared(), 64, "참", [ok(1, 1)], (64, 2, 62, 0, 0), us=us, scans=0)
        if qemu:
            assert counts(rows) == (2, 4095, 1, 0, 4096)
    rows = check(cancelled_copy(), 32, "성공(4096)", [ok(8, 4096)], (64, 33, 31, 0, 0), children=[32])
    if qemu:
        assert 0 < counts(rows)[4] < 4096 and counters(rows, "PAUSE")[0] > 0
    check(parallel(), 8, "11253", [ok(0, 11253)]*8, (64, 64, 0, 0, 0), tasks=["main"]*8)
    check(main(["return list.length([1])"]), 4, "1", [ok(0, 1)]*16, (64, 16, 48, 0, 0), tasks=["main"]*16)
    print(f"목록 예약 검사 · 잘못된 설정 {bad}건 거절, 일반 실행 {total}건, " +
          (f"QEMU 부팅 {total}건" if qemu else "기기 미지정"))


def stress(exe, folder, qemu):
    # All 64 credits are committed. Each caller keeps 3/4 of its original
    # budget live through a callee which repeatedly allocates and drops data.
    total = 0
    for us in (100, 137, 509, 1000000):
        for size in (1, 2, 4, 8, 16):
            depth, n = 48//size-1, 64//size
            _, image, info = build(exe, folder, f"ring{total}", distinct(depth, 96), ["main"]*size,
                                   us, devices=(RESERVE, n))
            for shift in (4, 6, 8):
                clock = ("-icount", f"shift={shift},align=off,sleep=off")
                rows = boot(qemu, image, b"", 0, options=clock, max_output=16384).decode().splitlines()
                assert tasks_only(rows) == expected([ok(0, depth*(depth+1)//2)]*size)
                assert counters(rows, "RESERVE") == (64, 64, 0, 0, 0)
                assert counts(rows)[0] == 48+96*size and counts(rows)[3] > 0
                assert info["sha256"] == digest(image)
                total += 1
    # No trace text on the raw device. The first byte determines how much
    # data both tasks will consume and how many bytes must be returned.
    _, image, info = build(exe, folder, "serial", PACKET.read_text(encoding="utf8"), [],
                           devices=("--uart-io", "묶어응답", RESERVE, 32))
    for n in range(256):
        data = bytes((i*17+n) % 256 for i in range(n))
        msg = bytes([n])+data
        wanted = msg[:1]+bytes(x % 256 for x in accumulate(data))
        assert boot(qemu, image, msg, 0, options=SERIAL_CLOCK, max_output=1024) == wanted
        assert info["sha256"] == digest(image)
    print(f"목록 예약 추가 검사 · 동시 작업 {total}건, 직렬 입출력 256건")


def measure(exe, folder, qemu):
    # Compare identical workloads and outputs. For each case exactly one
    # list.make is in the child. Measure with and without diagnostics.
    for us in (100, 250, 1000):
        for live, garbage, n in ((8, 0, 8), (8, 53, 8), (8, 56, 8), (62, 2, 2)):
            source = gate(live, garbage) + peer(10000, 3)
            answers = expected([ok(0, live+2), ok(0, 10000)])
            for trace in (False, True):
                cases = {}
                for key, flags in (("shared", ()), ("reserved", (RESERVE, n))):
                    name = f"{key}_{us}_{live}_{garbage}_{trace}"
                    src, image, info = build(exe, folder, name, source, ["main", "peer"], us,
                                             trace=trace, devices=flags)
                    assert run(exe, "run", src, "main") == str(live+2)
                    cases[key] = gaps(qemu, image, info, answers, skip_requests=True, trace=trace)
                    if trace:
                        assert cases[key]["lists"][:3] == (live+garbage+1, 1, 0)
                print(json.dumps(dict(us=us, live=live, garbage=garbage, perWriter=n,
                                      trace=trace, **cases)), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--qemu", type=Path)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--measure", action="store_true")
    mode.add_argument("--stress", action="store_true")
    args = cli.parse_args()
    if (args.measure or args.stress) and not args.qemu:
        cli.error("기기 측정에는 --qemu가 필요합니다.")
    runner = args.exe.resolve(strict=True)
    machine = args.qemu.resolve(strict=True) if args.qemu else None
    with TemporaryDirectory() as home:
        if args.measure:
            measure(runner, Path(home).resolve(), machine)
        elif args.stress:
            stress(runner, Path(home).resolve(), machine)
        else:
            suite(runner, Path(home).resolve(), machine)
