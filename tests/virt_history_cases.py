"""Retention and pressure tests for the virt task error history."""
from pathlib import Path

from test_channels import fn
from virt_scope_cases import (CLOSE, FAIL, ISSUES, NESTED, REGISTER, REPORT, RETURN,
                              START, func, group, handle_wait, scope_checker)

EXAMPLE = Path(__file__).resolve().parents[1] / "examples/systems/문제기록재사용.omni"

COUNT = f"result<integer,{START}>"
PULSE = func(11, "pulse", COUNT, [FAIL.replace('"A"', '"discarded"'), RETURN])


def churn(n):
    step = ("대조 값:task.issues(t)\n@-1 경우 패턴:없음\n@-1-1 return ok(-2)\n"
            "@-2 경우 패턴:있음(items)\n@-2-1 set target:total value:total+list.length(items)")
    return (f"loop mode:times count:{n}\n@-1 const t value:propagate(task.scope(pulse()))"
            "\n@-2 대조 값:task.wait(t)\n@-2-1 경우 패턴:실패(err0)\n@-2-1-1 "
            + step.replace("@", "@-2-1-1") + "\n@-2-2 경우 패턴:성공(other)\n@-2-2-1 return ok(-1)")


def series(n, name="main"):
    return CLOSE + PULSE + func(12, name, COUNT, [
        "var total type:integer value:0", churn(n), "return ok(total)"])


def hold(mode, n=600):
    """Keep an old result through a synchronous call, even if its ticket dies."""
    work = func(12, "runmany", COUNT, [
        "var total type:integer value:0", churn(n), "return ok(total)"])
    read = "const total value:propagate(runmany())"
    history = "const old value:task.issues(first)"
    if mode == "ticket":
        rows = [read, history]
    elif mode == "option":
        rows = [history, read]
    else:
        rows = [history]
    inspect = ["return ok(total+list.length(saved))"]
    if mode == "list":
        inspect.insert(0, read)
    if mode == "operand":
        # Only an evaluated argument carries the list during runmany().
        work += fn(14, "join", [("saved", "list<task.issue>"), ("n", "integer")],
                   "integer", ["return n+list.length(saved)"])
        inspect = ["return ok(join(saved:saved,n:propagate(runmany())))"]
    if mode in ("item", "both"):
        term = "total+task.issue_id(problem)+list.length(causes)"
        if mode == "both":
            term += "+list.length(saved)"
        inspect = ["대조 값:list.at(saved,1)\n@-1 경우 패턴:없음\n@-1-1 return ok(-3)\n"
                   "@-2 경우 패턴:있음(problem)\n@-2-1 " + read +
                   "\n@-2-2 대조 값:task.issues(problem)\n@-2-2-1 경우 패턴:없음\n"
                   "@-2-2-1-1 return ok(-4)\n@-2-2-2 경우 패턴:있음(causes)\n"
                   "@-2-2-2-1 return ok(" + term + ")"]
    pick = ("대조 값:old\n@-1 경우 패턴:없음\n@-1-1 return ok(-5)\n@-2 경우 패턴:있음(saved)" +
            "".join(f"\n@-2-{k} " + s.replace("@", f"@-2-{k}") for k, s in enumerate(inspect, 1)))
    body = ["const first value:propagate(task.scope(body()))",
            "대조 값:task.wait(first)\n@-1 경우 패턴:실패(e)\n@-1-1 const ignored value:1\n"
            "@-2 경우 패턴:성공(v)\n@-2-1 return ok(-6)", *rows, pick]
    return NESTED + PULSE + work + func(13, "main", COUNT, body)


def wrap(first, call="body()"):
    return func(13, "main", f"result<{ISSUES},{START}>", [
        *first, f"const g value:propagate(task.scope({call}))",
        handle_wait("g", "ok(task.issues(g))")])


def boundary(prefix, queued=False):
    # The first live entry may be at the high end, then the next one in
    # slot 1. A queued cleanup reserves a slot even before it can run.
    earlier = func(12, "runmany", COUNT, ["var total type:integer value:0", churn(prefix),
                                          "return ok(total)"])
    body = group(([REGISTER] if queued else []) + [
        FAIL, FAIL.replace("const h", "const j").replace('"A"', '"B"'), RETURN])
    return CLOSE + PULSE + earlier + body + wrap(["const previous value:propagate(runmany())"])


def capture():
    # Only the deferred call retains the old ticket. The inner scope
    # recovers its child failure, so no outer list can keep it alive.
    saved = func(1, "saved", COUNT, [FAIL, handle_wait("h", "ok(5)")])
    consume = fn(2, "consume", [("h", f"task<integer,{START}>")], "result<integer,integer>", [
        "대조 값:task.issues(h)\n@-1 경우 패턴:없음\n@-1-1 return err(-1)\n@-2 경우 패턴:있음(items)\n"
        "@-2-1 대조 값:list.at(items,1)\n@-2-1-1 경우 패턴:없음\n@-2-1-1-1 return err(-2)\n"
        "@-2-1-2 경우 패턴:있음(c)\n@-2-1-2-1 return err(task.issue_id(c))"])
    body = group([
        "const original value:propagate(task.scope(saved()))",
        "대조 값:task.wait(original)\n@-1 경우 패턴:실패(bad)\n@-1-1 return ok(-4)\n"
        "@-2 경우 패턴:성공(unused)\n@-2-1 const ready value:true",
        "const held value:propagate(task.cleanup(consume(h:original)))",
        "loop mode:times count:300\n@-1 const t value:propagate(task.scope(saved()))\n"
        "@-2 대조 값:task.wait(t)\n@-2-1 경우 패턴:실패(r)\n@-2-1-1 return ok(-3)\n"
        "@-2-2 경우 패턴:성공(v)\n@-2-2-1 continue", RETURN])
    return CLOSE.replace("1-", "7-").replace("1 function", "7 function") + saved + consume + body + REPORT


def owner_limit():
    # No garbage. Protect the last outstanding reservation even when
    # the current body attempts to admit a 257th owned task.
    return CLOSE + group([REGISTER, "loop mode:times count:256\n@-1 " + FAIL +
        "\n@-2 대조 값:task.wait(h)\n@-2-1 경우 패턴:성공(x)\n@-2-1-1 continue\n"
        "@-2-2 경우 패턴:실패(e)\n@-2-2-1 continue", RETURN]) + REPORT


def completed_root():
    return NESTED + REPORT + series(600, "later").removeprefix(CLOSE)


def collision():
    # Slot 1 with child serial 2 has exactly this list token. An ordinary
    # integer live across the requests has no right to pin the record.
    return CLOSE + PULSE + func(12, "main", COUNT, [
        "var total type:integer value:0", "var same type:integer value:-9223372036854775296",
        churn(300), "return ok(total+same)"])


def interrupted():
    # The first root keeps a list in an ordinary function while a second
    # root forces collection. At a timer PC there may be no typed map.
    spin = fn(14, "spin", [("kept", "list<task.issue>")], "integer", [
        "var i type:integer value:80000",
        "loop mode:while test:(i > 0)\n@-1 set target:i value:i-1",
        "대조 값:list.at(kept,1)\n@-1 경우 패턴:없음\n@-1-1 return -1\n"
        "@-2 경우 패턴:있음(k)\n@-2-1 return task.issue_id(k)"])
    watch = func(15, "main", COUNT, [
        "const h value:propagate(task.scope(body()))",
        "대조 값:task.wait(h)\n@-1 경우 패턴:성공(v)\n@-1-1 return ok(-2)\n"
        "@-2 경우 패턴:실패(e)\n@-2-1 대조 값:task.issues(h)\n"
        "@-2-1-1 경우 패턴:없음\n@-2-1-1-1 return ok(-3)\n"
        "@-2-1-2 경우 패턴:있음(saved)\n@-2-1-2-1 return ok(spin(kept:saved))"])
    return CLOSE + group([FAIL, RETURN]) + spin + watch + series(300, "later").removeprefix(CLOSE)


def check_history(check, ok):
    test = scope_checker(check)
    tree = "OK 0f LIST"
    test(EXAMPLE, "성공(600)", ok(8, 600), names=("주함수",), reads=600, tasks=1200,
         scans=[(0, 0)]*2, us=100)
    for count in (256, 257, 600):
        test(series(count), f"성공({count})", ok(8, count), reads=count, tasks=2*count,
             scans=[(0, 0)]*((count-1)//256))
    test(series(600), "성공(600)", ok(8, 600), trace=False)
    for mode, add, kept in [("ticket", 2, 3), ("option", 2, 3), ("list", 2, 3),
                             ("item", 4, 2), ("both", 6, 3), ("operand", 2, 3)]:
        test(hold(mode), f"성공({600+add})", ok(8, 600+add), reads=601, tasks=1205,
             scans=[(kept, 0)]*2, us=100)
    test(hold("both", 320), "성공(326)", ok(8, 326), names=("main",)*3,
         reads=963, tasks=1935, scans=[(9, 1)]*3, us=1000)
    test(boundary(255), '성공(있음([작업문제(512, 실행실패("A")), 작업문제(513, 실행실패("B"))]))',
         tree, reads=256, scans=[(1, 0)], records={
             256: (1, 512, 0, "text", 1, "A", 0, 1), 1: (1, 513, 0, "text", 1, "B", 0, 0)})
    test(boundary(254, True), '성공(있음([작업문제(511, 실행실패("A")), 작업문제(512, 실행실패("B")), '
         '정리문제(510, 실행실패("A"))]))', tree, reads=255, scans=[(1, 1)], records={
             255: (1, 511, 0, "text", 1, "A", 0, 1), 1: (1, 512, 0, "text", 1, "B", 0, 2),
             2: (1, 510, 1, "text", 1, "A", 0, 0)})
    test(capture(), "성공(있음([정리문제(4, 실행실패(3))]))", tree, reads=603, tasks=604,
         scans=[(1, 2)], records={49: (1, 4, 1, "integer", 1, 3, 0, 0)})
    # The cleanup was accepted before the body filled the other slots.
    expected = {n: (1, n+2, 0, "text", 1, "A", 0, n+1) for n in range(1, 256)}
    expected[256] = (1, 2, 1, "text", 1, "A", 0, 0)
    test(owner_limit(), None, tree, reads=256, tasks=257, scans=[(255, 1)], records=expected)
    test(completed_root(), '성공(있음([정리문제(3, 작업중단(하위작업실패)), 정리문제(2, 실행실패("A"))]))',
         [tree, ok(8, 600)], names=("main", "later"), reads=601, tasks=1205, scans=[(3, 0)]*2,
         records={3: (1, 3, 1, START, 3, 2, 2, 5), 2: (1, 5, 1, "text", 1, "A", 0, 0),
                  5: (1, 2, 1, "text", 1, "A", 0, 0)})
    test(collision(), "성공(-9223372036854774996)", ok(8, -9223372036854774996),
         reads=300, tasks=600, scans=[(0, 0)])

    def suspended(info, events):
        frames = [r for r in info["ranges"] if r.get("function") == "spin"]
        starts = {s["pc"] for s in info["channels"]["sites"] if s["operation"] == "start"}
        requests = [j for j, (irq, _, pc) in enumerate(events) if not irq and pc in starts]
        timers = [j for j, (irq, _, pc) in enumerate(events) if irq and
                  any(r["start"] <= pc < r["end"] for r in frames)]
        assert len(requests) == 301 and timers[0] < requests[256] < timers[-1]

    test(interrupted(), "성공(2)", [ok(8, 2), ok(8, 300)], names=("main", "later"), reads=301,
         tasks=602, scans=[(1, 0)], witness=suspended, us=100)
