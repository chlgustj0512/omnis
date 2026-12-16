"""Review overlapping reader uses, then independently check the actual event order."""
import argparse
from collections import Counter
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_reader_scopes import (DATA, DST, FAIL, READER, REPLY, SRC, branches, diagnosis,
                                 fn, read_value, review, root, start_wait)
from check_refactor import digest, run
from source_fixture import fixed_id, pin

EXAMPLE = DATA.with_name("인계순서.omni")
TEXT = "result<text,text>"


def parent(worker, body):
    mid = fn(4, "middle", [*SRC, DST], TEXT, [
        branches("file.open_read(src)", FAIL, ("성공(r)", [body]))])
    top = fn(7, "outer", SRC, TEXT, [
        branches("file.receive_here()", FAIL, ("성공(dst)", [
            start_wait("middle(src:src,dst:dst)", ["return ok(answer)"])]))])
    return worker + mid + top + root()


def pause(n):
    return [f"const delay{i} value:{i}" for i in range(n)]


def observer(delay=18, *, worker_delay=0, op="byte_at", fuel=None, scenario=""):
    worker = fn(1, "give", [("r", READER), DST], REPLY,
                pause(worker_delay) + ["return file.move_read(r,dst)"])
    read = branches("seen", ("실패(e)", ["return ok(file.error_code(e))"]),
                    ("성공(value)", ['return ok("read")']))
    # Store the read before looking at the job result. Consume both even on failure.
    handle = "copy" if scenario == "copy" else "r"
    steps = pause(delay)
    wait = "task.wait(job)"
    if scenario == "stored":
        steps.insert(0, "const status value:" + wait)
        wait = "status"
    if scenario == "cancel":
        steps.insert(0, "const quit value:task.cancel(job)")
    steps.append(f"const seen value:file.{op}({handle},0)")
    if scenario == "late-cancel":
        steps.append("const quit value:task.cancel(job)")
    steps.append(branches(wait, ("실패(why)", [read]), ("성공(received)", [read])))
    method = "scope" if scenario == "borrow" else "start"
    budget = "" if fuel is None else f",{fuel}"
    refused = ("실패(problem)", [read_value("r")]) if scenario == "refused" else FAIL
    launch = branches(f"task.{method}(give(r:r,dst:dst){budget})", refused, ("성공(job)", steps))
    if scenario == "copy":
        # Same source generation, separate local binding.
        launch = branches("some(r)", ("없음", ['return err("missing")']), ("있음(copy)", [launch]))
    return parent(worker, launch)


def peers(order, delay=18, *, scope=False, join=False, spare=False, helper=False):
    # Vary the launch order independently of the order of effects.
    workers = fn(1, "take", [("r", READER)], TEXT, pause(delay) + [read_value("r")])
    workers += fn(2, "send", [("r", READER), DST], REPLY, ["return file.move_read(r,dst)"])
    wait = "task.wait(job)"
    if helper:
        workers += fn(3, "awaitText", [("job", "task<text,text>")], TEXT, [
            branches(wait, FAIL, ("성공(a)", ["return ok(a)"]))])
        wait = "awaitText(job:job)"
    method, reader = ("scope" if scope else "start"), ("backup" if spare else "r")
    mover = "send(r:r,dst:dst)"

    def launch(body):
        return branches(f"task.{method}(take(r:{reader}))", FAIL, ("성공(job)", [body]))

    def finish(body):
        return branches(wait, FAIL, ("성공(answer)", [body]))

    def send(body):
        if order == "parent":
            return branches(mover, FAIL, ("성공(sent)", [body]))
        return branches("task.start(" + mover + ")", FAIL, ("성공(job2)", [body]))

    def done(body):
        if order == "parent":
            return body
        return branches("task.wait(job2)", FAIL, ("성공(sent)", [body]))

    last = "return ok(answer)"
    if order == "move-first":
        go = send(done(launch(finish(last))) if join else launch(done(finish(last))))
    else:
        go = launch(finish(send(done(last))) if join else send(done(finish(last))))
    if spare:
        go = branches("file.open_read(src)", FAIL, ("성공(backup)", [go]))
    return parent(workers, go)


def wait_on(name):
    # The same ticket under a different binding must still settle its
    # reads. A different ticket or a wait on just one arm must not.
    workers = fn(1, "take", [("r", READER)], TEXT, pause(45) + [read_value("r")])
    workers += fn(2, "send", [("r", READER), DST], REPLY, ["return file.move_read(r,dst)"])

    def move(body):
        return branches("send(r:r,dst:dst)", FAIL, ("성공(fresh)", [body]))

    def wait(ticket, binding, body):
        return branches("task.wait(" + ticket + ")", FAIL, (f"성공({binding})", [body]))

    if name in ("alias", "unrelated"):
        workers += fn(3, "other", [], TEXT, ['return ok("ok")'])
        first, second = ("copyJob", "unused") if name == "alias" else ("unused", "copyJob")
        a, b = ("answer", "x") if name == "alias" else ("x", "answer")
        step = wait(first, a, move(wait(second, b, "return ok(answer)")))
        body = ["const copyJob value:job", branches("task.start(other())", FAIL, ("성공(unused)", [step]))]
    else:
        workers += fn(3, "yes", [], "boolean", ["return " + name])
        step = wait("job", "answer", "const stash value:answer")
        choose = ("if yes()\n@-1 then\n@-1-1 " + step.replace("@", "@-1-1") +
                  "\n@-2 else\n@-2-1 const tmp value:0")
        body = [choose, move(wait("job", "answer2", "return ok(answer2)"))]
    return parent(workers, branches("task.start(take(r:r))", FAIL, ("성공(job)", body)))


def loop_wait(control, *, dynamic=None, stop=None):
    # A successful wait in a loop can complete a transfer before the
    # following read. Test zero visits, partial paths and repeated waits.
    worker = fn(1, "give", [("r", READER), DST], REPLY,
                pause(32) + ["return file.move_read(r,dst)"])
    if dynamic is not None:
        worker += fn(2, "visits", [], "integer", [f"return {dynamic}"])
    step = branches("task.wait(job)", FAIL, ("성공(moved)", ["const copy value:moved"]))
    steps = []
    if stop:
        steps.append(f"if yes()\n@-1 then\n@-1-1 {stop}\n@-2 else\n@-2-1 const nothing value:1")
        worker += fn(3, "yes", [], "boolean", ["return true"])
    steps.append(step)
    loop = "loop mode:" + control
    for i, line in enumerate(steps, 1):
        loop += f"\n@-{i} " + line.replace("@", f"@-{i}")
    read = branches("seen", ("실패(e)", ["return ok(file.error_code(e))"]),
                    ("성공(value)", ['return ok("read")']))
    wait = branches("task.wait(job)", ("실패(problem)", [read]), ("성공(checked)", [read]))
    body = [loop, "const seen value:file.byte_at(r,0)", wait]
    launch = branches("task.start(give(r:r,dst:dst))", FAIL, ("성공(job)", body))
    return parent(worker, launch)


def direct_loop(control, dynamic=None):
    extra = fn(2, "visits", [], "integer", [f"return {dynamic}"]) if dynamic is not None else ""
    move = branches("file.move_read(r,dst)", FAIL, ("성공(moved)", ["const saved value:moved"]))
    loop = "loop mode:" + control + "\n@-1 " + move.replace("@", "@-1")
    pair = branches("some(r)", ("없음", ['return err("missing")']), ("있음(kept)", [loop, read_value("kept")]))
    return parent(extra, pair)


def loop_cases():
    for n in (0, 1, 2, 8):
        yield (f"times-{n}", loop_wait(f"times count:{n}"),
               "definite" if n else "overlap", "expired" if n else "first")
    for n in (0, 2):
        yield (f"dynamic-{n}", loop_wait("times count:visits()", dynamic=n),
               "overlap", "expired" if n else "first")
    for n, seq in enumerate(("[1]", "[1,2]"), 1):
        yield f"each-{n}", loop_wait(f"each name:item items:{seq}"), "definite", "expired"
    for jump in ("break", "continue"):
        yield jump, loop_wait("times count:2", stop=jump), "overlap", "first"
    for n in (0, 1):
        yield (f"direct-{n}", direct_loop(f"times count:{n}"),
               "definite" if n else "clear", "expired" if n else "no-move")
        yield (f"maybe-{n}", direct_loop("times count:visits()", n),
               "conditional", "expired" if n else "no-move")


def examples():
    # The static verdict and actual observation are separate expectations.
    # 'overlap' means a conditional warning with no ordering proof.
    yield "parent-early", observer(0, worker_delay=24), "overlap", "first"
    yield "parent-late", observer(), "overlap", "expired"
    yield "copy", observer(scenario="copy"), "overlap", "expired"
    yield "chunk", observer(op="read_chunk"), "overlap", "expired"
    yield "cancel", observer(scenario="cancel"), "overlap", "no-move"
    yield "late-cancel", observer(scenario="late-cancel"), "overlap", "expired"
    yield "borrow", observer(scenario="borrow"), "clear", "denied"
    yield "refused", observer(scenario="refused", fuel=-1), "clear", "no-move"
    yield "budget-before", observer(fuel=6), "clear", "no-move"
    yield "budget-after", observer(fuel=7), "overlap", "expired"
    yield "unexamined", observer(scenario="stored"), "conditional", "expired"
    yield "parent-moves", peers("parent"), "overlap", "expired"
    yield "borrower-reads", peers("parent", scope=True), "overlap", "expired"
    yield "joined", peers("parent", join=True), "clear", "first"
    yield "helper", peers("parent", join=True, helper=True), "clear", "first"
    yield "reader-early", peers("read-first", 0), "overlap", "first"
    yield "reader-late", peers("read-first"), "overlap", "expired"
    yield "ordered-read", peers("read-first", join=True), "clear", "first"
    yield "mover-first", peers("move-first"), "overlap", "expired"
    yield "ordered-move", peers("move-first", join=True), "definite", "expired"
    yield "independent", peers("move-first", spare=True), "clear", "independent"
    yield "alias-wait", wait_on("alias"), "clear", "first"
    yield "unrelated-wait", wait_on("unrelated"), "overlap", "expired"
    yield "branch-wait", wait_on("true"), "overlap", "first"
    yield "branch-skips", wait_on("false"), "overlap", "expired"
    example = EXAMPLE.read_text("utf8")
    yield "ko-fast", example.replace("횟수:24", "횟수:0"), "overlap", "first"
    yield "ko-slow", example, "overlap", "expired"
    fixed = EXAMPLE.with_name("인계뒤읽기.omni").read_text("utf8")
    yield "ko-fixed", fixed, "clear", "fresh"
    yield from loop_cases()


def verdict(report):
    level = diagnosis(report)
    if level == "conditional" and report["conditional"][0].get("concurrent"):
        return "overlap"
    return level


def observe(exe, image, name, actual, hit, answer):
    args = ("--read-file", DATA)
    effects = run(exe, "trace-files", image, "--effects", *args)
    events = list(map(json.loads, effects.splitlines()))
    assert events[0]["artifactSha256"] == digest(image)
    ids = {row["site"]: row["id"] for row in events if row["event"] == "site"}

    def rows(event):
        return [row for row in events if row["event"] == event]

    opened, closed = rows("file-open"), rows("file-close")
    assert len(opened) == len(closed) == 1 + int(actual == "independent")
    live = {row["ticket"]: row["nextReader"] for row in opened}
    assert len(live) == len(opened)
    use, = rows("file-read")
    moves = rows("file-move")
    expired = actual == "expired"
    if hit:
        assert ids[use["site"]] == hit["use"]["id"], (name, hit, use)
        assert hit["operation"] == ("file.read_chunk" if name == "chunk" else "file.byte_at")
    if expired:
        assert use["state"] == "error" and use["code"] == "expired" and hit
    elif actual != "fresh":
        assert use["state"] == "data" and live[use["ticket"]] == use["reader"]
    if actual == "no-move":
        assert not moves
    elif actual == "denied":
        denial, = moves
        assert denial["state"] == "error" and denial["code"] == "not_owner"
    else:
        move, = moves
        assert move["state"] == "ok" and live[move["ticket"]] == move["reader"]
        assert move["nextReader"] not in live.values()
        live[move["ticket"]] = move["nextReader"]
        if hit:
            transfer, = hit["transfers"]
            # A synchronous forwarder records both the call and the
            # primitive inside it. The trace names the latter instruction.
            primitive = (transfer["route"] or [transfer["site"]])[-1]
            assert primitive["id"] == ids[move["site"]], (name, transfer, move)
        if actual == "fresh":
            assert events.index(move) < events.index(use) and use["state"] == "data"
            assert use["ticket"] == move["ticket"] and use["reader"] == move["nextReader"]
        elif actual == "independent":
            assert use["ticket"] != move["ticket"] and use["reader"] != move["reader"]
        else:
            assert move["reader"] == use["reader"]
            assert (events.index(move) < events.index(use)) == expired, name
    for close in closed:
        assert close["state"] == "ok" and live.pop(close["ticket"]) == close["reader"]
    assert not live
    audit = json.loads(run(exe, "audit-tasks", image, "--events", *args).splitlines()[-1])
    assert audit["value"] == answer and audit["fileClosers"] == len(closed) and not audit["unread"]
    assert audit["outcomes"]["cancelled"] == int(name == "cancel")
    assert audit["outcomes"]["resource"] == int(name.startswith("budget-"))


def check(exe, previous, base, work, name, code, expected, actual):
    work.mkdir()
    raw, packed, image = [work / ("probe." + s) for s in ("omni", "ons", "obc")]
    key = "window/" + name
    raw.write_bytes(pin(code, key, 1, True).encode())
    run(exe, "pack", packed, raw)
    run(exe, "build", raw, image)
    files = (raw, packed, image)
    before = [digest(p) for p in files]
    # A same-function handoff is reviewed at its own declaration. For
    # cross-task effects also check the route from the program entry.
    local = name.startswith(("direct-", "maybe-"))
    root_id = fixed_id(key + ("/1/4" if local or name.startswith("ko-") else "/1/9"))
    hit = None
    for path, selector in ((raw, ()), (packed, ()), (packed, (root_id,))):
        report = review(exe, "review-readers", path, *selector)
        assert verdict(report) == expected, (name, expected, report)
        if expected == "clear":
            continue
        finding, = report["findings"] + report["conditional"]
        transfer, = finding["transfers"]
        if not hit:
            hit = finding
            for site in (hit["use"], transfer["site"]):
                assert site["id"] == fixed_id(key + "/1/" + site["path"])
        assert finding["use"]["id"] == hit["use"]["id"]
        assert transfer["site"]["id"] == hit["transfers"][0]["site"]["id"]
        if selector and not local:
            assert finding["via"], (name, finding)
            if "taskStart" in transfer:
                assert transfer["taskStart"]["id"] == hit["transfers"][0]["taskStart"]["id"]
    if base:
        seed = review(base / "seed.exe", "review-readers", raw)
        assert verdict(seed) == expected
        if hit:
            assert (seed["findings"] + seed["conditional"]) == [hit]
    value = {"expired": "expired", "fresh": "새표로 읽었습니다."}.get(actual, "read")
    if name == "ko-fast":
        value = "먼저 읽었습니다."
    answer = f'성공(성공("{value}"))'
    for path in files:
        assert run(exe, "run", path, "--read-file", DATA) == answer, name
    observe(exe, image, name, actual, hit, answer)
    if actual == "fresh":
        empty = work / "empty.bin"
        empty.write_bytes(b"")
        assert run(exe, "run", image, "--read-file", empty) == '성공(성공("파일 끝입니다."))'
    row = dict(name=name, diagnosis=expected, observed=actual, image=before[-1])
    if previous:
        old = work / "old.obc"
        run(previous, "build", raw, old)
        assert old.read_bytes() == image.read_bytes()
        assert run(previous, "run", old, "--read-file", DATA) == answer
        row["previous"] = verdict(review(previous, "review-readers", raw))
    assert [digest(p) for p in files] == before
    return row


def linked(exe, work):
    # The client launches the reader first. The mover and the reader are
    # separate functions in the library. Verify both ends of the diagnostic.
    lib, src, lock = [work / name for name in ("helpers.ons", "consumer.omni", "library.lock")]
    worker, client = peers("read-first").split("4 function middle")
    for name in ("take", "send"):
        worker = worker.replace("function " + name, f"function {name} module:M visibility:public")
        client = client.replace(f"task.start({name}(", f"task.start(L::{name}(")
    raw = work / "helpers.omni"
    raw.write_bytes(pin(worker, "workers", 1, True).encode())
    src.write_bytes(pin("4 function middle" + client, "client", 1, True).encode())
    run(exe, "pack", lib, raw)
    run(exe, "lock", lock, lib, "M", "L")
    report = review(exe, "review-readers-linked", "4", lock, src, lib)
    assert verdict(report) == "overlap"
    hit, = report["conditional"]
    transfer, = hit["transfers"]
    assert hit["use"]["id"] == fixed_id("workers/1/1-21")
    assert transfer["site"]["id"] == fixed_id("workers/1/2-4")
    assert transfer["site"]["unit"] == hit["use"]["unit"] != transfer["taskStart"]["unit"]
    assert hit["via"][0]["id"] == fixed_id("client/1/4-4-2-1")
    for name, flags in (("reuse", []), ("full", ["--recheck-libraries"])):
        image = work / (name + ".obc")
        run(exe, "build", src, image, "--lock", lock, "--library", lib, *flags)
        assert image.read_bytes() == (work / "reuse.obc").read_bytes()
        observe(exe, image, name, "expired", hit, '성공(성공("expired"))')


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("exe", "previous", "base", "report"):
        cli.add_argument("--" + key, type=Path, required=key == "exe")
    args = cli.parse_args()
    exe = args.exe.resolve(strict=True)
    previous = args.previous.resolve(strict=True) if args.previous else None
    data = digest(DATA)
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        results = [check(exe, previous, args.base, work / row[0], *row) for row in examples()]
        linked(exe, work)
    assert digest(DATA) == data
    totals = dict(Counter(r["diagnosis"] for r in results))
    assert totals == dict(overlap=22, clear=10, conditional=3, definite=7)
    stale = [row for row in results if row["observed"] == "expired"]
    assert len(stale) == 22 and all(row["diagnosis"] != "clear" for row in stale)
    print(f"인계 순서 · {len(results)}개, 만료 사용 {len(stale)}건 모두 진단, 순서 미정 22건, "
          "새표와 파일 끝, 작업 기록과 열기·인계·읽기·닫기, 패키지 대조")
    report = dict(format="omnis-reader-overlap/1", runner=digest(exe), cases=results)
    if previous:
        report["previous"] = digest(previous)
        print("이전판 진단", dict(Counter(r["previous"] for r in results)))
    if args.report:
        with args.report.open("x", encoding="utf8", newline="\n") as out:
            json.dump(report, out, ensure_ascii=False, indent=2)
            out.write("\n")


if __name__ == "__main__":
    main()
