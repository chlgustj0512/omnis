"""Reconstruct scope lifetimes independently of physical slot reuse."""
from test_cleanups import CLOSE, REGISTER, SAMPLE, SLOW, WAIT, group, main_program
from test_task_scopes import EXAMPLE, ISSUES, START, WORK, func, handle_wait

ADMIT, REGISTERED, CLOSE_BODY, RUN, PUBLISH = range(1, 6)
WORKER, SCOPE, CLEANUP = range(3)
DONE, FAILED, LIMIT, CANCELLED, CHILD_FAILED = 1, 2, 3, 6, 9


def read_scope_trace(lines, info, roots):
    """Verify counts, publication ordering, LIFO, and reachable diagnostics."""
    live, closed, known, deferred, events, issues = set(), set(), {}, {}, [], {}
    history = []
    by_type = {}
    if "issues" in info:
        table = info["issues"]
        tickets = info["tickets"]
        assert table["base"] == tickets["base"] + tickets["bytes"]
        assert table["reuse"] == "reachable/1"
        assert table["capacity"] == 256 and table["bytes"] == 256*64+16*8
        assert table["base"] + table["bytes"] <= info["stackBase"]
        by_type = {t["id"]: t["name"] for t in table["types"]}
        assert len(by_type) == len(table["types"]) and info["textSymbols"][0] == "E_RANGE"
    literals = {t["symbol"]: t["text"] for t in info["channels"]["literals"]}
    keep = []
    for line in lines:
        if line.startswith("OMNIS HISTORY "):
            retained, pending = (int(x, 16) for x in line.split()[2:])
            waiting = sum(len(stack) for stack in deferred.values())
            assert pending == waiting + sum(known[s][0] != 0 for s in live)
            assert retained + pending <= table["capacity"]
            history.append((retained, pending))
            continue
        if line.startswith("OMNIS ISSUE "):
            root, index, number, cleanup, typ, flag, value, nested, peer = (
                int(x, 16) for x in line.split()[2:])
            assert 1 <= root <= roots and 1 <= index <= 256 and index not in issues
            assert cleanup in (0, 1) and flag & 1 and nested <= 256 and peer <= 256
            if flag == 1 and by_type[typ] in ("글자", "text"):
                value = literals[value] if value in literals else info["textSymbols"][value]
            issues[index] = root, number, cleanup, by_type[typ], flag, value, nested, peer
            continue
        if not line.startswith("OMNIS GROUP "):
            keep.append(line)
            continue
        event, serial, parent, kind, status, count, errors = (int(x, 16) for x in line.split()[2:])
        if parent:
            assert parent in live and known[parent][1] in (SCOPE, CLEANUP)
        if event in (ADMIT, REGISTERED):
            assert serial == roots + len(known) + 1
            known[serial] = parent, kind
            if event == REGISTERED:
                assert kind == CLEANUP and status == 8
                deferred.setdefault(parent, []).append(serial)
            else:
                assert kind != CLEANUP and not status
                live.add(serial)
        else:
            assert known[serial] == (parent, kind)
            if event == RUN:
                assert parent in closed and deferred[parent].pop() == serial
                assert not any(known[j][0] == parent for j in live)
                assert not status
                live.add(serial)
            elif event == CLOSE_BODY:
                assert serial in live and serial not in closed and kind != WORKER
                assert count == sum(known[j][0] == serial for j in live)
                closed.add(serial)
            else:
                assert event == PUBLISH and status in (DONE, FAILED, LIMIT, CANCELLED, CHILD_FAILED)
                assert not deferred.get(serial) and not count and (kind == WORKER or serial in closed)
                assert not any(known[j][0] == serial for j in live)
                if status == DONE:
                    assert not errors
                if status == CHILD_FAILED:
                    assert errors
                live.remove(serial)
        events.append((event, serial, parent, status, errors))
    assert not live and not any(deferred.values())
    # Reused indices need not be increasing. Reconstruct the entire
    # ordered tree, rejecting missing, repeated and cross-root links.
    seen = set()
    for root in range(1, roots+1):
        keys = [key for key, record in issues.items() if record[0] == root]
        pending = keys[:1]
        for key in keys:
            assert pending.pop() == key and key not in seen
            seen.add(key)
            nested, peer = issues[key][-2:]
            pending.extend(link for link in (peer, nested) if link)
        assert not pending
    assert len(seen) == len(issues)
    lines[:] = keep
    return events, issues, history


WORKER_FN = WORK.replace("1-", "7-").replace("1 function", "7 function")
NORMAL = CLOSE.replace("return err(marker)", "return ok(true)")
RETURN = "return ok(9)"
FAIL = 'const h value:propagate(task.start(close(marker:"A")))'
CANCEL = "const accepted value:task.cancel(g)"
REPORT = main_program(ISSUES, final=handle_wait("g", "ok(task.issues(g))"))
BOTH = CLOSE + group([REGISTER, 'const x value:propagate(task.start(close(marker:"unused"),-1))', RETURN])
NESTED = CLOSE + WORKER_FN + func(5, "nested", "result<integer,task.start_error>", [
    "const w value:propagate(task.start(work(n:20)))", REGISTER, "return ok(6)"]) + group([
        REGISTER, "const later value:propagate(task.cleanup(nested()))", RETURN])


def query(statement, index=1):
    from test_channels import fn
    picker = fn(8, "lookup", [("found", ISSUES)], "integer", [
        "대조 값:found\n@-1 경우 패턴:없음\n@-1-1 return -1\n@-2 경우 패턴:있음(items)\n@-2-1 "
        + (f"대조 값:list.at(items,{index})\n@-2-1-1 경우 패턴:없음\n@-2-1-1-1 return -2\n"
           "@-2-1-2 경우 패턴:있음(c)\n@-2-1-2-1 " + statement.replace("@", "@-2-1-2-1")
           if index is not None else statement)])
    return picker + main_program("integer", final=handle_wait("g", "ok(lookup(found:task.issues(g)))"))


def reason(typ):
    return (f"대조 값:task.reason<{typ}>(c)\n@-1 경우 패턴:없음\n@-1-1 return 0\n"
            "@-2 경우 패턴:있음(작업중단(s))\n@-2-1 return 1\n"
            "@-3 경우 패턴:있음(실행실패(user))\n@-3-1 return " + ("user" if typ == "integer" else "2"))


def many(count, success=False):
    return (NORMAL if success else CLOSE) + group([
        f"loop mode:times count:{count}\n@-1 " + FAIL +
        "\n@-2 대조 값:task.wait(h)\n@-2-1 경우 패턴:성공(x)\n@-2-1-1 continue\n"
        "@-2-2 경우 패턴:실패(e)\n@-2-2-1 continue", RETURN])


def handshake(cleanup, mode):
    """Cancel only after a descendant proves that it started. A second
    transfer proves whether cancellation crossed the cleanup boundary."""
    from test_channels import fn, match
    args = [("tx", "channel.send_end<boolean>")]
    worker = fn(1, "push", args, "result<boolean,channel.error>", [
        "const sent value:propagate(channel.send(tx,true))",
        "var left type:integer value:5000",
        "loop mode:while test:(left > 0)\n@-1 set target:left value:left - 1",
        "return channel.send(tx,true)"])
    delegate = fn(2, "nested", args, "result<integer,task.start_error>", [
        "const p value:propagate(task.start(push(tx:tx)))", RETURN])
    op = "cleanup" if cleanup else "scope"
    body = fn(3, "body", args, "result<integer,task.start_error>", [
        f"const h value:propagate(task.{op}(nested(tx:tx)))", RETURN])
    return worker + delegate + body + fn(4, "main", [], "result<boolean,channel.error>", [
        f"const rx value:propagate(channel.{mode}<boolean>())",
        match("task.scope(body(tx:channel.sender(rx)))", ["return ok(false)"], [
            "const first value:propagate(channel.receive(rx))", "const accepted value:task.cancel(g)",
            "return channel.receive(rx)"], ok="g")])


def watch(own):
    """Read a sibling failure twice from this group or a separate scope."""
    from test_channels import fn, match
    child = fn(2, "readtwice", [("failed", "task<boolean,text>")], "result<integer,text>", [
        match("task.wait(failed)", [handle_wait("failed", "ok(3)")], ["return ok(0)"])])
    op = "start" if own else "scope"
    return CLOSE + child + group([
        FAIL, f"const reader value:propagate(task.{op}(readtwice(failed:h)))", RETURN]) + main_program()


def keep_ticket():
    from test_channels import fn
    consume = fn(8, "consume", [("saved", "task<boolean,text>")], "result<integer,text>", [
        handle_wait("saved", 'err("bad")', "ok(9)")])
    return NORMAL + consume + group([
        FAIL, "const reserved value:propagate(task.cleanup(consume(saved:h)))",
        'loop mode:times count:90\n@-1 const z value:propagate(task.start(close(marker:"B")))\n'
        '@-2 대조 값:task.wait(z)\n@-2-1 경우 패턴:성공(x)\n@-2-1-1 continue\n'
        '@-2-2 경우 패턴:실패(e)\n@-2-2-1 return ok(-1)', RETURN]) + main_program()


def scope_checker(check):
    def test(source, vm, answer, *, reads=1, cancels=None, ends=None, records=None, names=("main",),
             us=1000000, trace=True, order=(), tasks=None, witness=None, scans=()):
        def verify(events, issues, history):
            assert history == list(scans), (history, scans)
            if trace:
                actual = {s: status for event, s, _, status, _ in events if event == PUBLISH}
                if ends is not None:
                    assert actual == ends, (actual, ends)
                else:
                    assert actual or not reads
                if tasks is not None:
                    assert len(actual) == tasks
                seq = [(event, s) for event, s, *_ in events]
                positions = [seq.index(x) for x in order]
                assert positions == sorted(positions), (events, order)
            else:
                assert not events
            if callable(records):
                records(issues)
            else:
                assert issues == (records or {}), (issues, records)
                assert list(issues) == list(records or {})

        return check(source, vm, answer, names, groups=verify, us=us, trace=trace, witness=witness,
                     waits=(reads, None, 0), cancels=cancels)

    return test


def check_scopes(check, ok, home, exe, run):
    from test_channels import choose
    test = scope_checker(check)
    root = ("주함수",)
    success = "성공(성공(9))"
    child = "성공(실패(작업중단(하위작업실패)))"
    stop = "FAIL 08 STOP child_failed"
    denied = "성공(실패(실행실패(잘못된예산)))"
    symbol = "FAIL 08 EXEC START bad_budget"
    tree = "OK 0f LIST"
    first = '성공(있음([정리문제(2, 실행실패("A"))]))'
    single = {1: (1, 2, 1, "text", 1, "A", 0, 0)}
    screen = EXAMPLE.read_text(encoding="utf8")
    test(EXAMPLE, '성공(실패(실행실패("화면 닫힘")))', "FAIL 08 EXEC TEXT 화면 닫힘",
         names=root, ends={2: DONE, 3: FAILED, 4: CANCELLED}, us=100)
    test(screen.replace("닫힘:참", "닫힘:거짓"), success, ok(8, 9),
         names=root, ends={2: DONE, 3: DONE, 4: DONE}, us=100)
    sample = '성공(있음([정리문제(3, 실행실패("나중에 받은 자원")), 정리문제(2, 실행실패("먼저 받은 자원"))]))'

    def sample_records(count):
        def verify(issues):
            assert len(issues) == 2*count
            for number in range(1, count+1):
                (a, x), (b, y) = [(k, r) for k, r in issues.items() if r[0] == number]
                assert a < b and x[1:] == (3, 1, "text", 1, "나중에 받은 자원", 0, b)
                assert y[1:] == (2, 1, "text", 1, "먼저 받은 자원", 0, 0)
        return verify

    test(SAMPLE, sample, tree, records=sample_records(1), names=root, us=100,
         ends={2: CHILD_FAILED, 3: FAILED, 4: FAILED})
    test(SAMPLE, sample, tree, records=sample_records(2), names=root*2, reads=2, us=101)
    test(SAMPLE, sample, tree, records=sample_records(1), names=root, trace=False)
    pack = home / "cleanup.ons"
    run(exe, "pack", pack, SAMPLE)
    info = test(pack, sample, tree, names=root, records=sample_records(1))
    assert all(s["id"] for s in info["channels"]["sites"])
    for lang in ("ko", "en", "both"):
        view = home / f"cleanup-{lang}.omni"
        run(exe, "unpack", pack, view, "--lang", lang, "--compact")
        test(view, sample, tree, names=root, records=sample_records(1))

    test(CLOSE + group([FAIL, RETURN]) + main_program(), child, stop)
    test(CLOSE + group([FAIL, "const seen value:task.issues(h)", RETURN]) + main_program(), child, stop)
    test(CLOSE + group([FAIL, handle_wait("h", "ok(9)")]) + main_program(), success, ok(8, 9), reads=2)
    test(watch(True), success, ok(8, 9), reads=3)
    test(watch(False), child, stop, reads=3)
    test(keep_ticket(), success, ok(8, 9), reads=92, tasks=93, us=100)
    test(BOTH + main_program(), denied, symbol, ends={2: FAILED, 3: FAILED})
    test(BOTH + REPORT, first, tree, records=single)
    test(NORMAL + group([REGISTER, RETURN]) + main_program(), success, ok(8, 9))
    test(CLOSE + group([REGISTER, RETURN]) + main_program(), child, stop)
    test(CLOSE + group([REGISTER, RETURN]) + main_program(extra=[CANCEL]),
         "성공(실패(작업중단(취소)))", "FAIL 08 STOP cancelled", ends={2: CANCELLED, 3: FAILED},
         cancels=(1, 1, 1))
    test(CLOSE + group([REGISTER, *SLOW, RETURN]) + main_program(fuel=",32"),
         "성공(실패(작업중단(자원중단)))", "FAIL 08 STOP resource", ends={2: LIMIT, 3: FAILED})
    test(CLOSE + group([REGISTER, *SLOW, RETURN]) + REPORT.replace("scope(body())", "scope(body(),32)"),
         first, tree, records=single, ends={2: LIMIT, 3: FAILED})
    test(CLOSE + group([REGISTER.replace('"))', '"),0)'), RETURN]) + REPORT,
         "성공(있음([정리문제(2, 작업중단(자원중단))]))", tree,
         records={1: (1, 2, 1, "text", 3, 0, 0, 0)})
    test(CLOSE + group([REGISTER.replace('"))', '"),-1)'), RETURN]) + main_program(),
         denied, symbol, ends={2: FAILED})
    for fuel, vm, reason_code in [("", "정리구역없음", "no_scope"), (",-1", "잘못된예산", "bad_budget")]:
        test(CLOSE + func(4, "main", "result<boolean,task.start_error>",
                          [f'return task.cleanup(close(marker:"unused"){fuel})']),
             f"실패({vm})", "FAIL 01 START " + reason_code, reads=0, ends={})
    test(CLOSE + group([REGISTER, RETURN]) + main_program(ISSUES, final="return ok(task.issues(g))"),
         "성공(없음)", "OK 0f NONE", reads=0)
    test(CLOSE + group([REGISTER, RETURN]) + REPORT.replace("scope(body())", "scope(body(),-1)"),
         "실패(잘못된예산)", "FAIL 0f START bad_budget", reads=0, ends={})
    test(group([RETURN]) + REPORT, "성공(있음([]))", tree)
    test(NESTED + REPORT, '성공(있음([정리문제(3, 작업중단(하위작업실패)), 정리문제(2, 실행실패("A"))]))',
         tree, records={2: (1, 3, 1, START, 3, 2, 1, 3), 1: (1, 5, 1, "text", 1, "A", 0, 0),
                        3: (1, 2, 1, "text", 1, "A", 0, 0)},
         order=[(PUBLISH, 5), (RUN, 6), (PUBLISH, 4), (RUN, 3), (PUBLISH, 2)])
    capture = group(['var marker type:text value:"A"', REGISTER.replace('"A"', "marker"),
                     'set target:marker value:"B"', RETURN])
    test(CLOSE + capture + REPORT, first, tree, records=single)
    test(NORMAL + group(["loop mode:times count:80\n@-1 " + REGISTER, RETURN]) + main_program(),
         "성공(실패(실행실패(시작공간부족)))", "FAIL 08 EXEC START no_space", tasks=15)

    def interrupted(info, interrupts):
        # The timer must actually have interrupted the protected worker.
        blocks = [r for r in info["ranges"] if r.get("function") == "push"]
        assert any(irq and any(r["start"] <= pc < r["end"] for r in blocks)
                   for irq, _, pc in interrupts)

    for mode in ("direct", "open"):
        for us in (100, 1000000):
            test(handshake(True, mode), "성공(참)", ok(1, 1), us=us, reads=0, cancels=(1, 1, 1),
                 ends={2: CANCELLED, 3: DONE, 4: DONE}, witness=interrupted if us == 100 else None)
            test(handshake(False, mode), "실패(peer_cancelled)", "FAIL 01 peer_cancelled",
                 us=us, reads=0, cancels=(1, 1, 1), ends={2: CANCELLED, 3: CANCELLED, 4: CANCELLED})

    # Admission by a still-running worker is legal after its owner's body
    # closes. Registration must attach to that same owner.
    helper = func(5, "helper", "result<integer,task.start_error>", [
        "const w value:propagate(task.start(work(n:20)))", *SLOW, REGISTER, RETURN])
    test(CLOSE + WORKER_FN + helper + group(["const h value:propagate(task.start(helper()))", RETURN]) + REPORT,
         '성공(있음([정리문제(4, 실행실패("A"))]))', tree,
         records={1: (1, 4, 1, "text", 1, "A", 0, 0)},
         order=[(CLOSE_BODY, 2), (REGISTERED, 5), (PUBLISH, 3), (RUN, 5), (PUBLISH, 2)])
    late = handshake(True, "direct").replace("3-4 return ok(9)",
        "3-4 const refuse value:propagate(task.start(push(tx:tx),-1))\n3-5 return ok(9)")
    test(late, "성공(참)", ok(1, 1), us=100, reads=0, cancels=(1, 0, 0),
         ends={2: FAILED, 3: DONE, 4: DONE})
    budget = group([REGISTER, "const h value:propagate(task.start(work(n:50000)))", *SLOW, RETURN])
    test(CLOSE + WORKER_FN + budget + REPORT.replace("scope(body())", "scope(body(),32)"),
         '성공(있음([작업문제(3, 작업중단(취소)), 정리문제(2, 실행실패("A"))]))', tree, us=100,
         records={1: (1, 3, 0, "text", 3, 1, 0, 2), 2: single[1]},
         order=[(CLOSE_BODY, 2), (PUBLISH, 4), (RUN, 3), (PUBLISH, 2)],
         ends={2: LIMIT, 3: FAILED, 4: CANCELLED})
    num = func(1, "badnum", "result<integer,integer>", ["return err(-13)"])
    test(num + func(4, "main", "result<result<integer,task_reason<integer>>,task.start_error>", [
        "const h value:propagate(task.scope(badnum()))", "return ok(task.wait(h))"]),
        "성공(실패(실행실패(-13)))", "FAIL 08 EXEC VALUE fffffffffffffff3")

    classify = choose("task.is_cleanup(c)", "return 1", "return 0")
    inner = ("대조 값:task.issues(c)\n@-1 경우 패턴:없음\n@-1-1 return -3\n"
             "@-2 경우 패턴:있음(more)\n@-2-1 return list.length(more)")
    numeric = CLOSE.replace("result<boolean,text>", "result<boolean,integer>").replace("err(marker)", "err(31)")
    regular = CLOSE + group([REGISTER, RETURN])
    for body, statement, index, expected in [
            (regular, "return task.issue_id(c)", 0, -2), (regular, "return task.issue_id(c)", -1, -2),
            (regular, "return task.issue_id(c)", 1, 2), (regular, "return task.issue_id(c)", 2, -2),
            (regular, reason("text"), 1, 2), (regular, reason("integer"), 1, 0),
            (numeric + group([REGISTER, RETURN]), reason("integer"), 1, 31),
            (regular, classify, 1, 1), (CLOSE + group([FAIL, RETURN]), classify, 1, 0),
            (NESTED, reason("integer"), 1, 1), (NESTED, inner, 1, 1), (NESTED, inner, 2, 0)]:
        test(body + query(statement, index), f"성공({expected})", ok(8, expected))

    # Fill every physical context with a nested scope. One more request
    # must fail at admission, with the exact innermost cause still visible.
    from test_channels import fn
    branch = fn(1, "branch", [("n", "integer")], "result<integer,task.start_error>", [
        "if (n > 0)\n@-1 then\n@-1-1 const h value:propagate(task.scope(branch(n:n-1)))\n"
        "@-1-2 return ok(9)\n@-2 else\n@-2-1 const z value:propagate(task.start(branch(n:0),-1))\n"
        "@-2-2 return ok(0)"])
    for depth, expected in [(1, "성공(있음([작업문제(2, 실행실패(잘못된예산))]))"),
                            (14, "성공(있음([작업문제(2, 작업중단(하위작업실패))]))"), (15, None)]:
        n = min(depth, 14)
        rows = {k: (1, n+2-k, 0, START, 3, 2, k-1, 0) for k in range(n, 1, -1)}
        rows[1] = (1, n+1, 0, START, 1, int(depth < 15), 0, 0)
        test(branch + REPORT.replace("body()", f"branch(n:{depth})"), expected, tree,
             records=rows, us=100, tasks=n+1)

    for count, healthy in [(90, False), (256, False), (257, True)]:
        expected = 0 if healthy else count
        test(many(count, healthy) + query("return list.length(items)", None),
             f"성공({expected})", ok(8, expected), reads=count+1, tasks=count+1)
    # Board-only bound. Confirm refusal *and* the retained prefix, without
    # claiming the interpreter has the same history capacity.
    test(many(257) + main_program(extra=["const seen value:task.issues(g)"]), None,
         "FAIL 08 EXEC START no_space", reads=257, tasks=257, scans=[(256, 0)])
    test(many(257) + query("return list.length(items)", None), None, ok(8, 256), reads=257, tasks=257, scans=[(256, 0)])
