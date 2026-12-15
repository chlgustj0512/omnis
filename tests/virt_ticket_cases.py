"""Language-level task ticket fixtures for the single-hart virt board."""
from test_channels import fn, match
from test_tasks import BAD, COMBINED, DINNER, TICKET, WAIT, WORK, entry

SHARED = DINNER.parents[1] / 'systems/작업표공유.omni'

WATCHER = fn(2, "watcher", [("h", TICKET)], WAIT, ["return task.wait(h)"])
DOUBLE = "result<result<integer,task_reason<task_reason<text>>>,task.start_error>"


def work(n=50, budget=None):
    arg = "" if budget is None else f",{budget}"
    return WORK + entry(COMBINED, [
        f"const h value:propagate(task.start(work(n:{n}){arg}))", "return ok(task.wait(h))"])


def shared():
    # Both children read one producer. A repeated read by main must not
    # consume another result, rerun the producer, or depend on reader order.
    return WORK + WATCHER + fn(3, "main", [], "result<integer,task.start_error>", [
        "const h value:propagate(task.start(work(n:3000)))",
        "const a value:propagate(task.start(watcher(h:h)))",
        "const b value:propagate(task.start(watcher(h:h)))",
        match("task.wait(a)", ["return ok(-1)"], [
            match("task.wait(b)", ["return ok(-2)"], [
                match("task.wait(h)", ["return ok(-3)"], ["return ok(x+y+z)"], "z", "e3")
            ], "y", "e2")
        ], "x", "e1")])


def relayed(fail=False, budget=None):
    child = BAD.replace("2 ", "1 ", 1).replace("\n2-", "\n1-") if fail else WORK
    call = "bad()" if fail else "work(n:600)"
    arg = "" if budget is None else f",{budget}"
    return child + WATCHER + entry(DOUBLE, [
        f"const h value:propagate(task.start({call}{arg}))",
        "const a value:propagate(task.start(watcher(h:h)))", "return ok(task.wait(a))"])


def reuse(n=256):
    # Keep the earliest completed ticket while reusing child contexts and
    # cycling through many more tickets than fit at once.
    return WORK + fn(2, "main", [], "result<integer,task.start_error>", [
        "const first0 value:propagate(task.start(work(n:17)))",
        "var count0 type:integer value:0",
        f"loop mode:times count:{n}\n@-1 const h value:propagate(task.start(work(n:count0)))\n@-2 " +
        match("task.wait(h)", ["return ok(-1)"], [
            "if (count0 != v)\n@-1 then\n@-1-1 return ok(-2)\n@-2 else\n@-2-1 set target:count0 value:count0 + 1"]).replace("@", "@-2"),
        match("task.wait(first0)", ["return ok(-3)"], ["return ok(x+count0)"], "x", "e2")])


def full():
    # Eight ordinary frames hold eight distinct tickets each. All 64
    # results remain readable after the 65th start is refused.
    result = "result<integer,task.start_error>"
    body = WORK + fn(2, "overflow0", [], result, [
        match("task.start(work(n:1))", ["return ok(0)"], ["return ok(-5000)"])])
    callee = "overflow0"
    for level in range(8):
        name = f"group{level}"
        live = [f"const item{i} value:propagate(task.start(work(n:{8*level+i})))" for i in range(8)]
        uses = [match(f"task.wait(item{i})", ["return ok(-10000)"], [
            f"set target:sum0 value:sum0 + v{i}"], f"v{i}", f"e{i}") for i in range(8)]
        body += fn(3+level, name, [], result, [
            *live, f"var sum0 type:integer value:propagate({callee}())", *uses, "return ok(sum0)"])
        callee = name
    return body + fn(11, "main", [], result, [
        "const kept value:propagate(group7())", "const h value:propagate(task.start(work(n:11)))",
        match("task.wait(h)", ["return ok(-50000)"], ["return ok(kept + v)"])])


def typed(kind, value):
    return fn(1, "work", [], f"result<{kind},text>", [f"return ok({value})"]) + fn(
        2, "main", [], f"result<result<{kind},task_reason<text>>,task.start_error>", [
            "const h value:propagate(task.start(work()))", "return ok(task.wait(h))"])


def inspect(budget=None, bad=False):
    call = "bad()" if bad else "work(n:100)"
    arg = "" if budget is None else f",{budget}"
    return WORK + BAD + entry("result<integer,task.start_error>", [
        f"const h value:propagate(task.start({call}{arg}))",
        """대조 값:task.wait(h)
3-3-1 경우 패턴:실패(실행실패(e))
3-3-1-1 if (e = "잘못된 양")
3-3-1-1-1 then
3-3-1-1-1-1 return ok(101)
3-3-1-1-2 else
3-3-1-1-2-1 return ok(-1)
3-3-2 경우 패턴:실패(작업중단(why))
3-3-2-1 if task.cancelled(why)
3-3-2-1-1 then
3-3-2-1-1-1 return ok(-2)
3-3-2-1-2 else
3-3-2-1-2-1 return ok(102)
3-3-3 경우 패턴:성공(v)
3-3-3-1 return ok(v)"""])


def channel_wait(cycle=False):
    # A direct send parks until the parent receives. Waiting before receiving
    # instead must report the real cycle, not a fabricated failure or zero.
    worker = fn(1, "worker", [("tx", "channel.send_end<unsigned<8>>")],
                "result<boolean,channel.error>", ["return channel.send(tx,unsigned<8>.of(41))"])
    recv = "const value0 value:propagate(channel.receive(rx))"
    done = match("task.wait(h)", ["return ok(unsigned<8>.of(0))"],
                 ([recv] if cycle else []) + ["return ok(value0)"], "done0", "err0")
    return worker + fn(2, "main", [], "result<unsigned<8>,channel.error>", [
        "const rx value:propagate(channel.direct<unsigned<8>>())",
        match("task.start(worker(tx:channel.sender(rx)))", ["return ok(unsigned<8>.of(1))"],
              ([] if cycle else [recv]) + [done], "h")])


def blocked_producer():
    # While the producer is parked on a receive, other contexts are recycled.
    # Only an explicit ticket and channel grant reach the reader.
    worker = fn(2, "block0", [("rx", "channel.receive_end<unsigned<8>>")],
                "result<unsigned<8>,channel.error>", ["return channel.receive(rx)"])
    sender = fn(3, "wake0", [("h", "task<unsigned<8>,channel.error>"),
                              ("tx", "channel.send_end<unsigned<8>>")],
                "result<unsigned<8>,channel.error>", [
        "const sent0 value:propagate(channel.send(tx,unsigned<8>.of(37)))",
        match("task.wait(h)", ["return ok(unsigned<8>.of(0))"], ["return ok(v)"])])
    return WORK + worker + sender + fn(4, "main", [], "result<unsigned<8>,channel.error>", [
        "const rx value:propagate(channel.direct<unsigned<8>>())",
        match("task.start(block0(rx:rx))", ["return ok(unsigned<8>.of(1))"], [
            "loop mode:times count:150\n@-1 " +
            match("task.start(work(n:1))", ["return ok(unsigned<8>.of(2))"], [
                match("task.wait(tmp0)", ["return ok(unsigned<8>.of(3))"], [
                    "const verified0 value:(v = 1)"], "v", "e3")], "tmp0", "e2").replace("@", "@-1"),
            match("task.start(wake0(tx:channel.sender(rx),h:h))", ["return ok(unsigned<8>.of(4))"], [
                match("task.wait(other0)", ["return ok(unsigned<8>.of(5))"],
                      ["return ok(answer0)"], "answer0", "e5")], "other0", "e4")], "h")])


def reason_channel():
    return fn(1, "child", [], "result<boolean,channel.error>", [
        "const rx value:propagate(channel.open<boolean>())", "return channel.recover(rx)"]) + fn(
        2, "main", [], "result<result<boolean,task_reason<channel.error>>,task.start_error>", [
            "const h value:propagate(task.start(child()))", "return ok(task.wait(h))"])


def twice():
    # Read once, consume the result, and read the same ticket again.
    return WORK + fn(2, "main", [], COMBINED, [
        "const h value:propagate(task.start(work(n:1000)))",
        match("task.wait(h)", ["return ok(result<integer,task_reason<text>>.err(e))"],
              ["return ok(task.wait(h))"])])


def capacity():
    return WORK + entry(COMBINED, [
        *[f"const t{k} value:propagate(task.start(work(n:12000)))" for k in range(16)],
        "return ok(task.wait(t15))"])


def depth():
    return fn(1, "recur", [("n", "integer")], "result<integer,text>", [
        "return recur(n:n+1)"]) + entry(COMBINED, [
        "const h value:propagate(task.start(recur(n:0)))", "return ok(task.wait(h))"])


def list_ticket(nested=False):
    kind, value = ("list<list<integer>>", "[[1],[2]]") if nested else ("list<integer>", "[1,2]")
    return fn(1, "items", [], f"result<{kind},text>", [f"return ok({value})"]) + entry(
        COMBINED.replace("integer", kind), [
            "const h value:propagate(task.start(items()))", "return ok(task.wait(h))"])


def rejected():
    # Invalid ticket, an unsupported request, and a shape which would
    # require passing discriminants in a child's argument registers.
    bad_handle = entry(WAIT, ["return task.wait(1)"])
    scope = entry("integer", ["return task.scope(2)"])
    compound = WORK + fn(2, "child", [("ticket", "result<task<integer,text>,task.start_error>")],
                         "result<boolean,text>", [
        match("ticket", ["return ok(false)"], ["return ok(true)"])]) + fn(
        3, "main", [], "boolean", [
            "const saved value:task.start(work(n:10))",
            match("task.start(child(ticket:saved))", [
                match("saved", ["return false"], ["return false"], "h0", "e0")
            ], [match("saved", ["return false"], ["return true"], "h1", "e1")])])
    # A scalar list now survives task.wait. A list of lists still requires
    # a different storage layout and must be rejected on this target.
    array = list_ticket(nested=True)
    return [(bad_handle, "E_TASK_TYPE"), (scope, "E_TASK_TYPE"),
            (compound, "E_VIRT_CHANNEL"), (array, "E_VIRT_CHANNEL")]


def watcher_budget(b):
    return relayed().replace("task.start(watcher(h:h))", f"task.start(watcher(h:h),{b})")


def check_tickets(check, ok, home, exe, run):
    def test(body, vm, want, tasks, reads, *, names=("main",), us=1000, blocked=None, counts=None, exhausted=0):
        return check(body, vm, want, names, counters=counts or (0, tasks, 0, 0, 0),
                     us=us, waits=(reads, blocked, exhausted))

    dinner = ("주함수",)
    report = test(DINNER, "성공(성공(13))", ok(8, 13), 3, 2, names=dinner)
    assert report["tasks"][0]["result"] == COMBINED
    test(DINNER, "성공(성공(13))", ok(8, 13), 15, 10, names=dinner*5, us=100)
    check(DINNER, "성공(성공(13))", ok(8, 13), dinner, trace=False)
    pack = home / "dinner.ons"
    run(exe, "pack", pack, DINNER)
    packed = test(pack, "성공(성공(13))", ok(8, 13), 3, 2, names=dinner)
    assert all(s["id"] for s in packed["channels"]["sites"])
    for lang in ("ko", "en", "both"):
        view = home / f"dinner-{lang}.omni"
        run(exe, "unpack", pack, view, "--lang", lang, "--compact")
        test(view, "성공(성공(13))", ok(8, 13), 3, 2, names=dinner)

    # Derive the expected result independently of the Omnis program.
    expected = sum(range(1, 1001)) * (2+3)
    for us, parks in ((100, 3), (1000000, 0)):
        info = test(SHARED, f"성공(성공({expected}))", ok(8, expected), 4, 4, names=dinner, us=us, blocked=parks)
        assert info["tasks"][0]["result"] == DOUBLE

    # Exercise the same request under forced and absent preemption. The
    # interrupt log must account for reads, parks and any interrupted retry.
    test(shared(), "성공(9000)", ok(8, 9000), 4, 5, us=100, blocked=3)
    test(shared(), "성공(9000)", ok(8, 9000), 4, 5, us=1000000, blocked=0)
    test(shared(), "성공(9000)", ok(8, 9000), 16, 20, names=("main",)*4, us=100, blocked=12)
    test(twice(), "성공(성공(1000))", ok(8, 1000), 2, 2, us=100, blocked=1)
    test(relayed(), "성공(성공(600))", ok(8, 600), 3, 2, us=100)
    test(relayed(True), '성공(실패(실행실패(실행실패("잘못된 양"))))', "FAIL 08 EXEC EXEC TEXT 잘못된 양", 3, 2)
    test(relayed(budget=0), "성공(실패(실행실패(작업중단(자원중단))))", "FAIL 08 EXEC STOP resource", 3, 2)
    test(WORK + BAD + entry(COMBINED, [
        "const h value:propagate(task.start(bad()))", "return ok(task.wait(h))"]),
        '성공(실패(실행실패("잘못된 양")))', "FAIL 08 EXEC TEXT 잘못된 양", 2, 1)
    test(reason_channel(), "성공(실패(실행실패(still_open)))", "FAIL 01 EXEC still_open",
         2, 1, counts=(1, 2, 0, 0, 0))
    for body, value in [(inspect(), 100), (inspect(bad=True), 101), (inspect(budget=0), 102)]:
        test(body, f"성공({value})", ok(8, value), 2, 1)
    for kind, value, rendered, tag, bits in [
        ("boolean", "false", "거짓", 1, 0),
        ("logic", "logic.unknown_value", "모름", 2, 2),
        ("bits<5>", "0b10001", "0b10001", 132, 17),
        ("signed<64>", "signed<64>.of(-9223372036854775808)", str(-(1 << 63)), 8, -(1 << 63)),
        ("unsigned<64>", "unsigned<64>.of(18446744073709551615)", str((1 << 64)-1), 9, (1 << 64)-1),
    ]:
        test(typed(kind, value), f"성공(성공({rendered}))", ok(tag, bits), 2, 1)

    for value in (-1, 1 << 32):
        test(work(budget=value), "실패(잘못된예산)", "FAIL 08 START bad_budget", 1, 0)
    for body in (depth(), work(budget=0), work(budget=12)):
        test(body, "성공(실패(작업중단(자원중단)))", "FAIL 08 STOP resource", 2, 1)
    test(work(budget=(1 << 32)-1), "성공(성공(50))", ok(8, 50), 2, 1)
    # A parked wait needs one more charged dispatch to read the result.
    # At 5 the reader cannot resume, at 6 it can read but cannot return.
    for budget, reads, parks, missed in ((4, 1, 0, 0), (5, 1, 2, 1), (6, 2, 2, 0)):
        test(watcher_budget(budget), "성공(실패(작업중단(자원중단)))", "FAIL 08 STOP resource",
             3, reads, us=100, blocked=parks, exhausted=missed)
    test(watcher_budget(7), "성공(성공(600))", ok(8, 600), 3, 2, us=100, blocked=2)
    test(capacity(), "성공(성공(12000))", "FAIL 08 START no_space", 16, 0, us=100)
    test(full(), "성공(-2973)", ok(8, sum(range(64))+11), 66, 65)
    test(reuse(), "성공(273)", ok(8, 273), 258, 257, us=100)
    test(reuse(140), "성공(157)", ok(8, 157), 568, 564, names=("main",)*4, us=100)
    test(blocked_producer(), "성공(37)", ok(9, 37), 459, 456, names=("main",)*3,
         counts=(3, 459, 0, 3, 3), us=100)
    test(channel_wait(), "성공(41)", ok(9, 41), 2, 1, counts=(1, 2, 0, 1, 1))
    check(channel_wait(True), "E_TASK_CYCLE", "E_TASK_CYCLE", cycle={1: "wait", 2: "send"})
