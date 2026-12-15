"""Cross-check cancellation using original programs, the interpreter and guest events."""
from test_channels import RX, fn, match, choose
from test_tasks import BAD, COMBINED, TICKET, WORK, DINNER
from virt_ticket_cases import WATCHER, DOUBLE, SHARED

FIRST = DINNER.parents[1] / "systems/첫값만받기.omni"
BOOL = "result<boolean,task.start_error>"
CANCELLED = "성공(실패(작업중단(취소)))"
STOP = "FAIL 08 STOP cancelled"
ONCE = (1, 1, 1)


def plain_cancel():
    return WORK + fn(2, "main", [], BOOL, [
        "const h value:propagate(task.start(work(n:1000)))", "return ok(task.cancel(h))"])


def repeat():
    return WORK + fn(2, "main", [], COMBINED, [
        "const h value:propagate(task.start(work(n:3000)))",
        "const first value:task.cancel(h)", "const second value:task.cancel(h)",
        match("task.wait(h)", [choose("first 그리고 (second = false)", "return ok(task.wait(h))",
                                      "return ok(result<integer,task_reason<text>>.ok(-1))")],
              ["return ok(result<integer,task_reason<text>>.ok(-2))"])])


def late(call):
    # Completion was already observed. A late request must not replace
    # success, a user error or a resource stop with cancellation.
    reread = [choose("task.cancel(h)", "return ok(result<integer,task_reason<text>>.ok(-1))",
                     "return ok(task.wait(h))")]
    return WORK + BAD + fn(3, "main", [], COMBINED, [
        f"const h value:propagate(task.start({call}))", match("task.wait(h)", reread, reread)])


def readers(cancel_reader):
    start = ["const h value:propagate(task.start(work(n:6000)))",
             "const a value:propagate(task.start(watcher(h:h)))"]
    if cancel_reader:
        # Stopping a reader must not stop its producer. Delivery to the
        # cancelled reader must not revive it when its producer finishes.
        body = ["const accepted value:task.cancel(a)",
                match("task.wait(h)", ["return ok(result<integer,task_reason<task_reason<text>>>.ok(-1))"],
                      [choose("v = 6000", "return ok(task.wait(a))",
                              "return ok(result<integer,task_reason<task_reason<text>>>.ok(-2))")])]
    else:
        body = ["const b value:propagate(task.start(watcher(h:h)))",
                "const accepted value:task.cancel(h)",
                match("task.wait(b)", ["return ok(task.wait(a))"],
                      ["return ok(result<integer,task_reason<task_reason<text>>>.ok(-3))"])]
    return WORK + WATCHER + fn(3, "main", [], DOUBLE, start+body)


def contest():
    # Both children park on the same gate. When it opens they retry,
    # then issue two requests before the producer resumes its turn.
    return WORK + fn(2, "stopper", [("h", TICKET), ("gate", TICKET)], "result<boolean,text>", [
        match("task.wait(gate)", ['return err("gate")'], ["return ok(task.cancel(h))"])]) + fn(
        3, "main", [], BOOL, [
            "const h value:propagate(task.start(work(n:6000)))",
            "const gate value:propagate(task.start(work(n:600)))",
            "const a value:propagate(task.start(stopper(h:h,gate:gate)))",
            "const b value:propagate(task.start(stopper(gate:gate,h:h)))",
            match("task.wait(a)", ["return ok(false)"], [
                match("task.wait(b)", ["return ok(false)"], ["return ok(x != y)"], "y", "e2")
            ], "x", "e1")])


def waiting_receiver(direct):
    mode = "direct" if direct else "open"
    return fn(1, "reader", [("rx", RX)], "result<unsigned<8>,channel.error>", [
        "return channel.receive(rx)"]) + fn(2, "main", [], "result<boolean,channel.error>", [
        f"const rx value:propagate(channel.{mode}<unsigned<8>>())",
        match("task.start(reader(rx:rx))", ["return ok(false)"], [
            "loop mode:times count:64\n@-1 const k value:0",
            "const accepted value:task.cancel(h)",
            "return channel.send(channel.sender(rx),unsigned<8>.of(29))"], "h")])


def reuse(n):
    # Keep the first cancelled ticket past both physical capacities.
    # If a stale request is taken, the final worker will not return 17.
    loop = ["const h value:propagate(task.start(work(n:1000)))",
            "const accepted value:task.cancel(h)",
            match("task.wait(h)", ["set target:k value:k+1"], ["return ok(-1)"])]
    return WORK + fn(2, "main", [], "result<integer,task.start_error>", [
        "const saved value:propagate(task.start(work(n:1000)))",
        "const first value:task.cancel(saved)", "var k type:integer value:0",
        f"loop mode:times count:{n}" + "".join(f"\n@-{i} " + s.replace("@", f"@-{i}")
                                               for i, s in enumerate(loop, 1)),
        "const last value:propagate(task.start(work(n:17)))",
        "const stale value:task.cancel(saved)",
        match("task.wait(saved)", [
            match("task.wait(last)", ["return ok(-2)"],
                  [choose("stale", "return ok(-3)", "return ok(k+x)")], "x", "e2")
        ], ["return ok(-4)"])])


def orphan():
    # The outer result succeeds. A nested failure cannot discard a parked
    # sibling, even though the monitor reports that failure on the console.
    return fn(1, "park", [], "result<boolean,channel.error>", [
        "const rx value:propagate(channel.direct<boolean>())",
        "return channel.send(channel.sender(rx),true)"]) + BAD + fn(3, "main", [], COMBINED, [
        "const untouched value:propagate(task.start(park()))",
        "const f value:propagate(task.start(bad()))", "return ok(task.wait(f))"])


def text_result(word):
    return fn(1, "reply", [("word", "text")], "result<text,text>", ["return ok(word)"]) + fn(
        2, "main", [], "result<result<text,task_reason<text>>,task.start_error>", [
            f'const h value:propagate(task.start(reply(word:"{word}")))',
            "return ok(task.wait(h))"])


def nested(budget):
    extra = "" if budget is None else f",{budget}"
    return WORK + fn(2, "drive", [], COMBINED, [
        f"const h value:propagate(task.start(work(n:6000){extra}))",
        "const accepted value:task.cancel(h)", "return ok(task.wait(h))"]) + fn(
        3, "main", [], f"result<{COMBINED},channel.error>", [
            "const rx value:propagate(channel.open<boolean>())", "return ok(drive())"])


def observed(expected):
    """Check the external interrupt log, independently of monitor counters."""
    def verify(info, events):
        labels = {s["pc"]: s["operation"] for s in info["channels"]["sites"]}
        labels[info["userBase"]] = "end"
        sequence = [labels[pc] for irq, _, pc in events if not irq]
        assert sequence == expected.split(), (sequence, expected)
    return verify


def layers(n, fail):
    result = "result<integer,text>"
    expr = 'err("내부")' if fail else "ok(127)"
    for _ in range(n-1):
        expr = f"ok({result}.{expr})"
        result = f"result<{result},text>"
    return fn(1, "main", [], result, [
        "const rx value:channel.open<boolean>()", match("rx", ["return "+expr], ["return "+expr])])


def check_cancel(check, ok, home, exe, run, cases):
    root = ("주함수",)

    def test(src, vm, answer, *, names=("main",), us=100, tasks=2, reads=0, parks=0,
             requests=ONCE, counts=None, witness=None):
        return check(src, vm, answer, names, counters=counts or (0, tasks, 0, 0, 0),
                     us=us, waits=(reads, parks, 0), cancels=requests, witness=witness)

    def first(src, copies=1, us=100):
        # The second send must not commit. A genuine direct delivery is
        # counted at both ends even when the second operation was parked.
        return test(src, "성공(성공(37))", ok(8, 37), names=root*copies, us=us,
                    reads=copies, requests=(copies,)*3, counts=(copies, 2*copies, 0, copies, copies))

    first(FIRST)
    first(FIRST, us=1000000)
    first(FIRST, copies=8)
    check(FIRST, "성공(성공(37))", ok(8, 37), root, trace=False)
    pack = home / "cancel.ons"
    run(exe, "pack", pack, FIRST)
    report = first(pack)
    cancel, = [s for s in report["channels"]["sites"] if s["operation"] == "cancel"]
    assert cancel["id"] and cancel["path"].endswith("-2-1-2-1")
    for lang in ("ko", "en", "both"):
        view = home / f"cancel-{lang}.omni"
        run(exe, "unpack", pack, view, "--lang", lang, "--compact")
        first(view)

    # These fixtures predate the board support. Use the original outer
    # return types, including the error of opening a channel.
    for key in ("parked-cancel", "direct-parked-cancel"):
        test(*cases[key], ok(8, 77), counts=(1, 2, 0, 0, 0))
    test(*cases["buffered-cancel"], ok(8, 37), counts=(1, 2, 1, 0, 1),
         witness=observed("open start arm send cancel recover recover end"))
    handoff = test(*cases["direct-committed-cancel"], ok(13, 10), counts=(1, 2, 0, 1, 1),
                   witness=observed("direct start receive send cancel recover end"))
    assert handoff["textSymbols"][10] == "empty"
    for direct in (False, True):
        test(waiting_receiver(direct), "실패(peer_cancelled)", "FAIL 01 peer_cancelled",
             counts=(1, 2, 0, 0, 0))

    # The interpreter can issue the request within its first quantum. The
    # board yields on start. In the long slice the child has already finished.
    test(plain_cancel(), "성공(참)", ok(1, 1), witness=observed("start cancel end"))
    test(plain_cancel(), "성공(참)", ok(1, 0), us=1000000, requests=(1, 0, 0),
         witness=observed("start end cancel end"))
    test(repeat(), CANCELLED, STOP, reads=2, requests=(2, 1, 1))
    for call, vm, answer in [
        ("work(n:10)", "성공(성공(10))", ok(8, 10)),
        ("bad()", '성공(실패(실행실패("잘못된 양")))', "FAIL 08 EXEC TEXT 잘못된 양"),
        ("work(n:30),0", "성공(실패(작업중단(자원중단)))", "FAIL 08 STOP resource"),
    ]:
        test(late(call), vm, answer, requests=(1, 0, 0), reads=2)

    test(readers(True), CANCELLED, STOP, tasks=3, reads=2, parks=2)
    test(readers(False), "성공(실패(실행실패(작업중단(취소))))", "FAIL 08 EXEC STOP cancelled",
         tasks=4, reads=4, parks=3)
    test(contest(), "성공(참)", ok(1, 1), tasks=5, reads=4, parks=3, requests=(2, 1, 1),
         witness=observed("start start start wait start wait wait end wait wait cancel cancel end end wait wait end"))
    for n, copies in ((150, 1), (140, 4)):
        test(reuse(n), f"성공({n+17})", ok(8, n+17), tasks=copies*(n+3), names=("main",)*copies,
             reads=copies*(n+2), requests=(copies*(n+2), copies*(n+1), copies*(n+1)))

    # Report the precise level and preserve a sibling if the OUTER value
    # succeeded. The older monitor hid the cycle by cancelling the family.
    check(orphan(), "E_TASK_CYCLE", "E_TASK_CYCLE", cycle={2: "send"})
    test(nested(None), "성공(성공(실패(작업중단(취소))))", "FAIL 08 INNER STOP cancelled",
         counts=(1, 2, 0, 0, 0), reads=1)
    test(nested(-1), "성공(실패(잘못된예산))", "FAIL 08 INNER START bad_budget",
         counts=(1, 1, 0, 0, 0), requests=(0, 0, 0))
    for key in ("peer-failed", "peer-limited"):
        check(*cases[key], "FAIL 09 INNER INNER " + key.replace("-", "_"))
    other = check(*cases["other-receiver"], ok(13, 6), waits=(1, None, 0))
    assert other["textSymbols"][6] == "wrong_owner"
    check(layers(16, True), "성공("*15 + '실패("내부")' + ")"*15, "FAIL 08 " + "INNER "*15 + "TEXT 내부")
    check(layers(16, False), "성공("*16 + "127" + ")"*16, ok(8, 127))
    for word, symbol in (("E_RANGE", 0), ("empty", 10), ("완료", 11)):
        info = check(text_result(word), f'성공(성공("{word}"))', ok(13, symbol), waits=(1, None, 0))
        table = dict(enumerate(info["textSymbols"]))
        table.update({v["symbol"]: v["text"] for v in info["channels"]["literals"]})
        assert table[symbol] == word


def check_cancel_slices(check, ok):
    # Neither the slice duration nor the interpreter is the oracle for
    # a data race between two different schedules. The child is the only
    # task that can reach the user return site before main calls cancel.
    wins = []

    def outcome(info, events):
        calls = [pc for irq, _, pc in events if not irq]
        start, = [s["pc"] for s in info["channels"]["sites"] if s["operation"] == "start"]
        cancel, = [s["pc"] for s in info["channels"]["sites"] if s["operation"] == "cancel"]
        end = info["userBase"]
        assert calls in ([start, cancel, end], [start, end, cancel, end]), calls
        early = int(calls[1] == cancel)
        wins.append(early)
        return ok(1, early), (1, early, early)

    root = ("주함수",)
    for us in (100, 120, 150, 200, 300, 500, 825, 1000, 1500, 2500, 3000, 5000,
               7500, 12000, 20000, 40000, 60000, 100000, 250000, 1000000):
        check(FIRST, "성공(성공(37))", ok(8, 37), root, us=us, counters=(1, 2, 0, 1, 1),
              waits=(1, None, 0), cancels=ONCE)
        check(DINNER, "성공(성공(13))", ok(8, 13), root, us=us, waits=(2, None, 0))
        check(SHARED, "성공(성공(2502500))", ok(8, 2502500), root, us=us, waits=(4, None, 0))
        check(plain_cancel(), "성공(참)", outcome, us=us, waits=(0, 0, 0), counters=(0, 2, 0, 0, 0))
    assert set(wins) == {0, 1}
    return sum(wins), len(wins)-sum(wins)
