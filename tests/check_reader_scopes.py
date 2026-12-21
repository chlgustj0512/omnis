"""Compare scoped reader evidence with actual reads after task completion."""
import argparse
import json
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from check_reader_lifetime import reopen, review
from check_refactor import ROOT, digest, run
from check_virt import TARGET
from source_fixture import fixed_id, pin
from test_file_handoff import DATA, DST, SRC, branches, fn, programs, root, start_wait

READER = "file.reader"
REPLY = "result<file.reader,file.error>"
BOX = "4 record Box\n4-1 field first type:file.reader\n4-2 field second type:file.reader\n"
FLAG = fn(5, "isA", [("v", "option<integer>")], "boolean", [
    "match v\n@-1 case pattern:없음\n@-1-1 return false\n@-2 case pattern:있음(b)\n@-2-1 return b = 65"])
CALL = "pick(dst:dst,parent:kept,src:src)"
ARGS = [*SRC, ("parent", READER), DST]
UNDER = ["const local value:propagate(file.open_read(src))"]
MOVE = "const sent value:propagate(file.move_read(local,dst))"
FAIL = ("실패(problem)", ['return err("setup")'])


def read_value(expr, *, chunk=False):
    op = "read_chunk" if chunk else "byte_at"
    return branches(f"file.{op}({expr},0)", ("실패(e)", ["return ok(file.error_code(e))"]),
                    ("성공(value)", ['return ok("read")']))


def host(stmts):
    opened = branches("file.open_read(src)", FAIL, ("성공(kept)", stmts))
    ready = branches("file.receive_here()", FAIL, ("성공(dst)", [opened]))
    return fn(7, "outer", SRC, "result<text,text>", [ready]) + root()


def program(body, use="answer", *, result=REPLY, extra="", member=False, chunk=False):
    launch = start_wait(CALL, [read_value(use, chunk=chunk)])
    if member:
        launch = launch.replace("task.scope(", "task.start(")
    return fn(1, "pick", ARGS, result, body) + extra + host([launch])


def cases():
    # The expected outcomes use x for expired and r for a successful read.
    # Both tasks access the very same file. The returned capability can
    # originate in either scope, regardless of the file's identity.
    for name, expr in [("opened", "local"), ("borrowed", "parent")]:
        for member in (False, True):
            yield name + ("-member" if member else "-scope"), program(
                UNDER + [f"return ok({expr})"], member=member), "r" if member or expr == "parent" else "x"
    yield "direct-open", program(["return file.open_read(src)"]), "x"
    yield "plain-call", program(["return openHere(src:src)"], extra=fn(
        2, "openHere", SRC, REPLY, ["return file.open_read(src)"])), "x"
    yield "chunk", program(UNDER + ["return ok(local)"], chunk=True), "x"
    yield "moved", program(UNDER + [MOVE, "return ok(sent)"]), "r"
    yield "unmoved-copy", program(UNDER + ["const saved value:local", MOVE, "return ok(saved)"]), "x"
    yield "same-file", program(UNDER + [MOVE, "return file.open_read(src)"]), "x"
    for field, flag in [("first", "x"), ("second", "r")]:
        yield "record-" + field, program(UNDER + ["return ok(Box(first:local,second:parent))"],
                                         "answer." + field, result="result<Box,file.error>", extra=BOX), flag
    for index, flag in [(0, "r"), (1, "x")]:
        pair = "array<file.reader,2>"
        yield "array-" + str(index), program(UNDER + ["return ok(" + pair + ".of(parent,local))"],
                                              f"array.get(answer,{index})", result=f"result<{pair},file.error>"), flag
    for yes, no, flags in [("local", "parent", "xr"), ("parent", "local", "rx"),
                           ("local", "other", "xx"), ("parent", "parent", "rr")]:
        choose = ("if isA(propagate(file.byte_at(parent,0)))\n@-1 then\n@-1-1 return ok(" + yes
                  + ")\n@-2 else\n@-2-1 return ok(" + no + ")")
        yield f"choose-{yes}-{no}", program(UNDER + [
            "const other value:propagate(file.open_read(src))", choose], extra=FLAG), flags
    # The error payload is different from the success payload. A stop
    # reason is never an execution_failed payload.
    for item, flag in [("parent", "r"), ("local", "x")]:
        fail = branches("why", ("실행실패(returned)", [read_value("returned")]),
                        ("작업중단(stop)", ['return err("stopped")']))
        waited = branches("task.wait(job)", ("실패(why)", [fail]), ("성공(v)", ['return err("ok")']))
        launch = branches("task.scope(" + CALL + ")", FAIL, ("성공(job)", [waited]))
        body = branches("file.open_read(src)", ("실패(e)", ["return ok(0)"]),
                        ("성공(local)", [f"return err({item})"]))
        source = fn(1, "pick", ARGS, "result<integer,file.reader>", [body])
        yield "failed-" + item, source + host([launch]), flag
    # A ticket can be forwarded/passed into another function before waiting.
    work = fn(1, "pick", ARGS, REPLY, UNDER + ["return ok(local)"])
    ticket = "task<file.reader,file.error>"
    wrapper = fn(3, "readLater", [("t", ticket)], "result<text,text>",
                 [branches("task.wait(t)", FAIL, ("성공(v)", [read_value("v")]))])
    launch = branches("task.scope(" + CALL + ")", FAIL,
                      ("성공(job)", ["return readLater(t:job)"]))
    yield "passed-ticket", work + wrapper + host([launch]), "x"
    again = branches("task.wait(ticket)", FAIL, ("성공(second)", [read_value("second")]))
    yield "second-wait", work + host([start_wait(CALL, [again])]), "x"
    both = branches("task.start(" + CALL + ")", FAIL, ("성공(secondJob)", [
        branches("task.wait(secondJob)", FAIL, ("성공(current)", [read_value("TARGET")]))]))
    for value, flag in [("current", "r"), ("answer", "x")]:
        yield "same-body-" + value, work + host([start_wait(CALL, [both.replace("TARGET", value)])]), flag
    # A nested scope cannot move a reader borrowed from its parent.
    # A rejected transfer leaves the borrowed reader usable.
    refuse = branches("file.move_read(parent,dst)", ("실패(e)", ["return ok(parent)"]),
                      ("성공(v)", ["return ok(v)"]))
    yield "borrowed-refused", program([refuse]), "r"

    member = fn(2, "inside", SRC, REPLY, ["return file.open_read(src)"])
    for tag in ("start", "scope"):
        body = start_wait("inside(src:src)", ["return ok(answer)"]).replace("task.scope(", f"task.{tag}(")
        yield "nested-" + tag, program([body], result="result<file.reader,text>", extra=member), "x"

    # The owner that accepted a move can itself close before the final read.
    legacy = {name: src for name, src, _ in programs()}
    yield "destination", legacy["after-destination"], "x"
    forward = fn(2, "handoff", [DST, ("item", READER)], REPLY, ["return file.move_read(item,dst)"])
    forward += fn(3, "passOn", [("item", READER), DST], REPLY,
                  ["return handoff(item:item,dst:dst)"])
    source = legacy["after-destination"].replace("file.move_read(r,dst)", "passOn(dst:dst,item:r)")
    yield "destination-forward", source + forward, "x"
    yield "destination-live", program(UNDER + ["return passOn(dst:dst,item:local)"], extra=forward), "r"
    yield "reopen", reopen(), "x"
    yield "expired-move", program(UNDER + ["return ok(local)"]).replace(
        "file.byte_at(answer,0)", "file.move_read(answer,dst)"), "x"
    yield "korean", DATA.with_name("구역만료.omni").read_text(encoding="utf8"), "x"
    yield from shared_cases()


def shared_cases():
    # The worker can move the caller's generation only when both belong
    # to the same scope. Wait failure alone proves nothing about a move.
    top = fn(7, "outer", SRC, "result<text,text>", [
        branches("file.receive_here()", FAIL, ("성공(dst)", [
            start_wait("middle(src:src,dst:dst)", ["return ok(answer)"])]))])
    for name, flags in [("move", "x"), ("refused", "r"), ("borrow", "r"), ("early", "r"),
                        ("choose", "xr"), ("repeated", "x"), ("sync", "x"), ("two", "x")]:
        move = "file.move_read(r,dst)"
        worker = ["return " + move]
        actual = "r"
        if name == "choose":
            worker = ["if isA(propagate(file.byte_at(r,0)))\n@-1 then\n@-1-1 return " + move
                      + "\n@-2 else\n@-2-1 return ok(r)"]
        if name == "early":
            worker = [f"const delay{i} value:{i}" for i in range(24)] + worker
        if name in ("sync", "two"):
            worker = ["const sent value:propagate(" + move + ")", "return ok(sent)"]
        if name == "two":
            worker.insert(1, "const next value:propagate(file.move_read(another,dst))")
            actual = "another"
        inputs = [("r", READER), DST] + ([("another", READER)] if name == "two" else [])
        child = fn(1, "give", inputs, REPLY, worker)
        target = "same" if name == "refused" else "dst"
        call = "give(r:r,dst:" + target + (",another:another" if name == "two" else "") + ")"
        read = read_value(actual)
        if name == "sync":
            launch = branches(call, FAIL, ("성공(v)", [read]))
        else:
            mode = "scope" if name == "borrow" else "start"
            failed = name in ("refused", "borrow")
            again = branches("task.wait(job)", FAIL, ("성공(second)", [read]))
            wait = branches("task.wait(job)", ("실패(why)", [read]) if failed else FAIL,
                            ("성공(v)", [again if name == "repeated" else read]) if not failed
                            else ("성공(v)", ['return err("unexpected move")']))
            if name == "early":
                done = branches("task.wait(job)", FAIL, ("성공(received)", ['return ok("read")']))
                wait = branches("file.byte_at(r,0)", FAIL, ("성공(before)", [done]))
            launch = branches(f"task.{mode}({call})", FAIL, ("성공(job)", [wait]))
        if name == "refused":
            launch = branches("file.receive_here()", FAIL, ("성공(same)", [launch]))
        if name == "two":
            launch = branches("file.open_read(src)", FAIL, ("성공(another)", [launch]))
        mid = fn(4, "middle", [*SRC, DST], "result<text,text>", [
            branches("file.open_read(src)", FAIL, ("성공(r)", [launch]))])
        yield "shared-" + name, child + mid + top + root() + (FLAG if name == "choose" else ""), flags


def trace_result(exe, image, args, name, expired, hit):
    rows = [json.loads(line) for line in run(exe, "trace-files", image, "--effects", *args).splitlines()]
    assert rows[0]["artifactSha256"] == digest(image) and rows[-1]["event"] == "result"
    sites = {row["site"]: row["id"] for row in rows if row["event"] == "site"}
    issued, invalid, closed, live = {}, {}, set(), {}
    use = None
    for row in rows:
        event = row["event"]
        if event in ("file-open", "file-move") and row["state"] == "ok":
            ticket, reader = row["ticket"], row["nextReader"]
            assert reader not in issued and ticket not in closed
            if event == "file-move":
                assert live[ticket] == (row["reader"], row["owner"])
                invalid[row["reader"]] = ("move", sites[row["site"]])
            else:
                assert ticket not in live
            live[ticket] = (reader, row.get("to", row["owner"]))
            issued[reader] = sites[row["site"]]
        if event == "file-close":
            assert row["state"] == "ok"
            assert live.pop(row["ticket"]) == (row["reader"], row["owner"])
            invalid[row["reader"]] = ("close", issued[row["reader"]])
            closed.add(row["ticket"])
        if event == ("file-move" if name == "expired-move" else "file-read"):
            code = row.get("code", "read")
            reader = row["reader"]
            if code == "expired":
                assert expired and reader in invalid and reader not in [v[0] for v in live.values()]
                cause, at = invalid[reader]
                assert hit["use"]["id"] == sites[row["site"]]
                if cause == "close":
                    assert not hit["transfers"]
                    assert at in {s["acquire"]["id"] for s in hit["scopeExits"]}
                else:
                    assert at in {s["site"]["id"] for s in hit["transfers"]}
            else:
                assert row["state"] == "data" and live[row["ticket"]][0] == reader
            use = (reader, code)
    if name.startswith("shared-"):
        moves = [r for r in rows if r["event"] == "file-move"]
        assert len(moves) == (2 if name == "shared-two" else 0 if name == "shared-choose" and not expired else 1)
        if name == "shared-early":
            assert moves[0]["state"] == "ok" and next(i for i, e in enumerate(rows) if e["event"] == "file-read") < rows.index(moves[0])
        elif name in ("shared-refused", "shared-borrow"):
            assert moves[0]["code"] == ("not_owner" if name == "shared-borrow" else "receiver_unavailable")
        else:
            assert all(m["state"] == "ok" for m in moves)
            if expired:
                assert (moves[-1]["actor"] == moves[-1]["owner"]) == (name == "shared-sync")
    assert not live and use is not None
    assert use[1] == ("expired" if expired else "read")
    return list(use)


def diagnosis(report):
    assert "unexpandedCalls" not in report
    assert len(report["findings"]) + len(report["conditional"]) <= 1
    if report["findings"]:
        return "definite"
    return "conditional" if report["conditional"] else "clear"


def compare(exe, previous, home, name, source, flags):
    home.mkdir()
    raw, pkg, image = [home / ("case." + suffix) for suffix in ("omni", "ons", "obc")]
    raw.write_bytes(pin(source, "scope/" + name, 1, True).encode())
    first = digest(raw)
    run(exe, "pack", pkg, raw)
    run(exe, "build", raw, image)
    reports = [review(exe, "review-readers", path) for path in (raw, pkg)]
    report = reports[0]
    for group in ("findings", "conditional"):
        def facts(h):
            return (h["use"]["id"], h["operation"],
                    [(m["site"]["id"], m["acquire"]["id"]) for m in h.get("scopeExits", [])],
                    [m["site"]["id"] for m in h["transfers"]])
        assert list(map(facts, report[group])) == list(map(facts, reports[1][group]))
    want = "definite" if set(flags) == {"x"} else "conditional" if "x" in flags else "clear"
    # This execution reads first, but the program has no ordering edge
    # from its read to the parallel handoff. Keep the trace assertion above.
    if name == "shared-early":
        want = "conditional"
        assert all(r["conditional"][0]["concurrent"] is True for r in reports)
    assert all(diagnosis(r) == want for r in reports), (name, reports)
    item = dict(name=name, source=first, image=digest(image), diagnosis=want)
    if previous:
        base = home / "previous.obc"
        run(previous, "build", raw, base)
        assert base.read_bytes() == image.read_bytes()
        item["previous"] = diagnosis(review(previous, "review-readers", raw))
    hit = next(iter(report["findings"] + report["conditional"]), None)
    if hit:
        item["use"] = hit["use"]["id"]
        item["transfers"] = [s["site"]["id"] for s in hit["transfers"]]
        item["origins"] = [s["acquire"]["id"] for s in hit.get("scopeExits", [])]
        expected = "file.move_read" if name == "expired-move" else "file.read_chunk" if name == "chunk" else "file.byte_at"
        assert hit["operation"] == expected
        for witness in hit.get("scopeExits", []):
            assert witness["site"]["id"] == fixed_id("scope/" + name + "/1/" + witness["site"]["path"])
            line, = [s for s in source.splitlines() if s.startswith(witness["site"]["path"] + " ")]
            assert "task.scope(" in line or "작업.구역(" in line
        if name == "destination-forward":
            origin, = hit["scopeExits"]
            assert [v["path"] for v in origin["route"]] == ["3-4", "2-4"]
            assert origin["operation"] == "file.move_read" and origin["body"]["name"] == "outer"
        if name == "korean":
            assert raw.read_bytes()[hit["startByte"]:hit["endByte"]].decode() == "옛표"
        if name == "passed-ticket":
            assert hit["function"]["name"] == "readLater" and len(hit["via"]) == 1
        if name == "choose-local-other":
            assert len(set(item["origins"])) == 2
    observations = []
    data = home / "source.bin"
    for byte, mark in zip(b"AB", flags):
        data.write_bytes(bytes([byte]))
        args = ["--read-file", data]
        answer = '성공(성공("expired"))' if mark == "x" else '성공(성공("read"))'
        if name == "reopen":
            other = home / "new.bin"
            other.write_bytes(b"z")
            args += ["--read-file", other]
            answer = "성공(실패(실행실패(읽기표만료)))"
        elif name.startswith("destination") and name != "destination-live":
            answer = '성공("expired")'
        elif name == "korean":
            answer = '실패("expired")'
        for path in (raw, pkg, image):
            assert run(exe, "run", path, *args) == answer, (name, path)
        if previous:
            assert run(previous, "run", base, *args) == answer
        observations.append(trace_result(exe, image, args, name, mark == "x", hit))
        assert data.read_bytes() == bytes([byte])
    assert first == digest(raw)
    item["observations"] = observations
    return item


def after_failure(fuel, relays=0):
    delay = [f"const step{i} value:{i}" for i in range(35)]
    worker = fn(1, "give", [("r", READER), DST], "result<text,file.error>", [
        "const fresh value:propagate(file.move_read(r,dst))", *delay, 'return ok("done")'])
    waited = branches("task.wait(job)", ("실패(why)", [read_value("r")]),
                      ("성공(value)", ['return err("unexpected success")']))
    name = "give"
    for i in range(10, 10+relays):
        worker += fn(i, f"pass{i}", [("r", READER), DST], "result<text,file.error>",
                     [f"return {name}(dst:dst,r:r)"])
        name = f"pass{i}"
    launched = branches(f"task.start({name}(r:r,dst:dst),{fuel})", FAIL, ("성공(job)", [waited]))
    mid = fn(4, "middle", [*SRC, DST], "result<text,text>", [
        branches("file.open_read(src)", FAIL, ("성공(r)", [launched]))])
    top = fn(7, "outer", SRC, "result<text,text>", [
        branches("file.receive_here()", FAIL, ("성공(dst)", [
            start_wait("middle(src:src,dst:dst)", ["return ok(answer)"])]))])
    return worker + mid + top + root()


def interrupted(exe, previous, work, relays=0):
    # Keep observable effects independent of static coverage. A failed wait
    # alone cannot tell us whether execution stopped before or after a move.
    work.mkdir()
    results = {}
    # Each forwarding prefix costs one statement, one call expression,
    # two reference expressions and loads, then one call. The original
    # transfer is instruction 8. No return has executed at that point.
    edge = 7*relays+8
    for fuel in ((edge-1, edge) if relays else (0, 2, 32)):
        source = work / f"interrupted-{fuel}.omni"
        source.write_bytes(pin(after_failure(fuel, relays), f"interrupted/{fuel}", 1, True).encode())
        image = source.with_suffix(".obc")
        run(exe, "build", source, image)
        answer = '성공(성공("expired"))' if fuel >= edge else '성공(성공("read"))'
        args = ["--read-file", DATA]
        assert run(exe, "run", image, *args) == run(exe, "run", source, *args) == answer
        rows = [json.loads(s) for s in run(exe, "trace-files", image, "--effects", *args).splitlines()]
        sites = {r["site"]: r["id"] for r in rows if r["event"] == "site"}
        opened, = [r for r in rows if r["event"] == "file-open"]
        closed, = [r for r in rows if r["event"] == "file-close"]
        use, = [r for r in rows if r["event"] == "file-read"]
        moves = [r for r in rows if r["event"] == "file-move"]
        assert opened["ticket"] == closed["ticket"] and opened["nextReader"] == use["reader"]
        assert opened["state"] == closed["state"] == "ok"
        if fuel >= edge:
            move, = moves
            assert move["state"] == "ok" and move["owner"] == opened["owner"] != move["actor"]
            assert move["to"] == closed["owner"] and move["nextReader"] == closed["reader"]
            assert rows.index(move) < rows.index(use) < rows.index(closed)
            assert move["reader"] == use["reader"] and use["code"] == "expired"
        else:
            assert not moves and use["state"] == "data" and use["reader"] == closed["reader"]
        report = review(exe, "review-readers", source)
        item = dict(result=answer, diagnosis=diagnosis(report), use=sites[use["site"]],
                    oldReader=use["reader"], closedReader=closed["reader"],
                    successfulMoves=[sites[m["site"]] for m in moves])
        if previous:
            old = work / f"previous-{fuel}.obc"
            run(previous, "build", source, old)
            assert old.read_bytes() == image.read_bytes() and run(previous, "run", old, *args) == answer
            item["previous"] = diagnosis(review(previous, "review-readers", source))
        results[str(fuel)] = item
    return results


def limits(exe, previous, work):
    work.mkdir()
    source = work / "limit.omni"
    code = program(UNDER + ["return ok(local)"])
    results = {}
    for k, value in enumerate(("-1", "4294967296", "0", "1", "4294967295")):
        refused = k < 2
        live = k == 4
        body = code.replace("task.scope(" + CALL + ")", f"task.scope({CALL},{value})")
        source.write_bytes(pin(body, "budget/" + value, 1, True).encode())
        answer = ('성공(성공("expired"))' if live else
                  '성공(실패(실행실패("start failed")))' if refused else '성공(실패(실행실패("child failed")))')
        image = work / f"case-{k}.obc"
        run(exe, "build", source, image)
        assert run(exe, "run", image, "--read-file", DATA) == answer
        events = [json.loads(s) for s in run(exe, "trace-files", image, "--effects", "--read-file", DATA).splitlines()]
        assert sum(e["event"] == "file-read" for e in events) == int(live)
        assert sum(e["event"] == "file-open" for e in events) == 1 + int(live)
        assert sum(e["event"] == "file-close" for e in events) == 1 + int(live)
        now = diagnosis(review(exe, "review-readers", source))
        assert now == ("definite" if live else "clear")
        results[value] = dict(result=answer, diagnosis=now)
        if previous:
            old = work / f"old-{k}.obc"
            run(previous, "build", source, old)
            assert old.read_bytes() == image.read_bytes()
            assert run(previous, "run", old, "--read-file", DATA) == answer
            results[value]["previous"] = diagnosis(review(previous, "review-readers", source))
    return results


def forwarding_examples(exe, work):
    # Same inputs, reordered calls, different reader owners. The outer grant
    # survives a nested scope. A successful move to the outer scope also survives.
    tail = "".join(fn(i, f"via{i}", ARGS, REPLY, [
        f"return via{i+1}(dst:dst,src:src,parent:parent)"]) for i in range(10, 25))
    call = ["return via10(parent:parent,dst:dst,src:src)"]
    choose = ("if isA(propagate(file.byte_at(parent,0)))\n@-1 then\n@-1-1 return ok(local)"
              "\n@-2 else\n@-2-1 return ok(parent)")
    for name, body, states in [
        ("local", ["return ok(local)"], "x"),
        ("parent", ["return ok(parent)"], "r"),
        ("move", [MOVE, "return ok(sent)"], "r"),
        ("choice", [choose], "xr"),
    ]:
        leaf = fn(25, "via25", ARGS, REPLY, UNDER+body)
        source = program(call, extra=FLAG)+tail+leaf
        compare(exe, None, work/("via-"+name), name, source, states)
    stops = interrupted(exe, None, work/"delegated-stops", relays=15)
    assert {k: v["diagnosis"] for k,v in stops.items()} == {"112":"clear", "113":"conditional"}
    print("전달 함수 · 구역 만료·빌린 표·인계·조건부 사용, 112명령에서 정상 읽기와 113명령에서 인계 후 만료 확인")


def context(exe, work):
    work.mkdir()
    source = work / "caller.omni"
    child = fn(1, "pick", ARGS, REPLY, UNDER + ["return ok(local)"])
    caller = fn(7, "outer", ARGS, "result<text,text>", [
        start_wait(CALL.replace("parent:kept", "parent:parent"), [read_value("answer")])])
    wrapper = fn(8, "wrapper", ARGS, "result<text,text>", ["return outer(src:src,dst:dst,parent:parent)"])
    source.write_bytes(pin(child + caller + wrapper, "context", 1, True).encode())
    for selector in [(), ("7",), (fixed_id("context/1/8"),)]:
        report = review(exe, "review-readers", source, *selector)
        hit, = report["findings"]
        assert not report["conditional"]
        assert hit["function"]["id"] == fixed_id("context/1/7")
        assert [s["path"] for s in hit["via"]] == (["8-5"] if selector and selector != ("7",) else [])
    # The short view must keep the same route and reject a stale row selection.
    saved = work / "report.json"
    client = [sys.executable, "-B", "-X", "utf8", ROOT / "experiments/ai_view/reader_view.py", saved]
    saved.write_bytes(json.dumps(report, ensure_ascii=False).encode())
    key = json.loads(run(*client))["report"]
    assert json.loads(run(*client, "--detail", key, "findings", "0")) == hit
    # A cut edge must be visible to callers. Never execute this recursion.
    recursive = fn(1, "recur", SRC, REPLY, ["return recur(src:src)"])
    source.write_bytes(recursive.encode())
    report = review(exe, "review-readers", source)
    assert report["unexpandedCalls"] == 1 and not report["findings"] and not report["conditional"]
    saved.write_bytes(json.dumps(report).encode())
    assert json.loads(run(*client))["unexpandedCalls"] == 1
    run(*client, "--detail", key, "findings", "0", error="report changed")
    chain = [fn(i, "fetch" + str(i), SRC, REPLY, [f"return fetch{i+1}(src:src)"]) for i in range(1, 16)]
    source.write_bytes(("".join(chain) + fn(16, "fetch16", SRC, REPLY, ["return file.open_read(src)"])).encode())
    report = review(exe, "review-readers", source, "1")
    # Opening the file through delegates alone does not use an expired grant.
    assert diagnosis(report) == "clear" and not report.get("limits")
    # Keep every forwarding site in diagnostics that arise in the callee.
    steps = [fn(i, f"layer{i}", ARGS, "result<text,text>", [
        f"return {('outer' if i == 23 else 'layer'+str(i+1))}(parent:parent,src:src,dst:dst)"])
             for i in range(8, 24)]
    source.write_bytes(pin(child + caller + "".join(steps), "deep", 1, True).encode())
    report = review(exe, "review-readers", source, "8")
    assert diagnosis(report) == "definite"
    hit, = report["findings"]
    assert hit["function"]["id"] == fixed_id("deep/1/7")
    assert [s["id"] for s in hit["via"]] == [fixed_id(f"deep/1/{i}-5") for i in range(8,24)]


def target_check(exe, work, fixtures=(("구역만료", "2-3"), ("읽기인계", "1-2"))):
    # Do not count a target refusal as evidence about guest runtime behavior.
    work.mkdir()
    result = {}
    for name, path in fixtures:
        sample = DATA.with_name(name + ".omni")
        image = work / (name + ".elf")
        flags = [TARGET, "--file-in", "주함수"]
        preflight = subprocess.run([exe, "check-target", sample, *flags, "--json"], capture_output=True, timeout=60)
        report = json.loads(preflight.stdout)
        assert not report["executed"] and not report["published"]
        if report["buildable"]:
            assert preflight.returncode == 0
            run(exe, "build", sample, image, *flags)
            assert digest(image) == report["sha256"]
            result[name] = {"compiled": True, "executed": False}
        else:
            fault = report["error"]
            assert preflight.returncode == 2 and (fault["code"], fault["path"]) == ("E_VIRT_CHANNEL", path)
            run(exe, "build", sample, image, *flags, error=fault["code"])
            assert not image.exists()
            result[name] = {"compiled": False, "executed": False, "error": fault["code"], "path": path}
    return result


def linked(exe, previous, work):
    work.mkdir()
    raw, lib, lock, src = [work / p for p in ("open.omni", "open.ons", "open.lock", "consumer.omni")]
    fetch = fn(1, "fetch module:M visibility:public", SRC, REPLY, ["return file.open_read(src)"])
    raw.write_bytes(pin(fetch, "lib-scope", 1, True).encode())
    run(exe, "pack", lib, raw)
    run(exe, "lock", lock, lib, "M", "L")
    consumer = fn(9, "main", SRC, "result<text,text>", [start_wait("L::fetch(src:src)", [read_value("answer")])])
    src.write_bytes(pin(consumer, "client-scope", 1, True).encode())
    before = {p: digest(p) for p in (src, lib, lock)}
    report = review(exe, "review-readers-linked", "9", lock, src, lib)
    assert diagnosis(report) == "definite"
    hit, = report["findings"]
    origin, = hit["scopeExits"]
    assert origin["acquire"]["id"] == fixed_id("lib-scope/1/1-3")
    assert origin["site"]["id"] == fixed_id("client-scope/1/9-3")
    assert origin["acquire"]["unit"] != hit["use"]["unit"]
    for tool, name, extra in [(exe, "reuse", []), (exe, "full", ["--recheck-libraries"]), (previous, "old", [])]:
        if not tool:
            continue
        image = work / (name + ".obc")
        run(tool, "build", src, image, "--lock", lock, "--library", lib, *extra)
        assert image.read_bytes() == (work / "reuse.obc").read_bytes()
        assert run(tool, "run", image, "--read-file", DATA) == '성공("expired")'
        trace_result(tool, image, ["--read-file", DATA], "linked", True, hit)
    assert all(digest(p) == d for p, d in before.items())


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--report", type=Path)
    args = cli.parse_args()
    exe = args.exe.resolve(strict=True)
    previous = args.previous.resolve(strict=True) if args.previous else None
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        targets = target_check(exe, work / "targets")
        stops = interrupted(exe, previous, work / "interrupted")
        budgets = limits(exe, previous, work / "budgets")
        forwarding_examples(exe, work)
        context(exe, work / "context")
        linked(exe, previous, work / "linked")
        rows = [compare(exe, previous, work / name, name, src, flags) for name, src, flags in cases()]
    totals = {kind: sum(row["diagnosis"] == kind for row in rows)
              for kind in ("definite", "conditional", "clear")}
    observations = [v[1] for row in rows for v in row["observations"]]
    assert totals == dict(definite=24, conditional=4, clear=13) and len(rows) == 41
    assert observations.count("expired") == 28 and observations.count("read") == 18
    if args.report:
        obj = dict(format="omnis-reader-scopes/1", exe=digest(exe), totals=totals,
                   columns=["reader", "result"], limits=budgets, interrupted=stops, rv64Virt=targets)
        if previous:
            obj["previous"] = digest(previous)
        lines = ",\n".join("    " + json.dumps(c, ensure_ascii=False) for c in rows)
        text = json.dumps(obj, ensure_ascii=False, indent=2)[:-2] + ',\n  "cases": [\n' + lines + '\n  ]\n}\n'
        assert json.loads(text) == dict(obj, cases=rows)
        with args.report.open("xb") as out:
            out.write(text.encode())
    print(f"구역 종료 · {len(rows)}개 프로그램, {len(observations)}회 사용, 확정 {totals['definite']}개, "
          f"조건부 {totals['conditional']}개, 정상 {totals['clear']}개, 예산 {len(budgets)}개와 패키지 경계 확인")
    print("공유 작업 중단 별도 대조 · " + ", ".join(
        f"{fuel}단계 인계 {len(v['successfulMoves'])}회 진단 {v['diagnosis']}" for fuel, v in stops.items()))


if __name__ == "__main__":
    main()
