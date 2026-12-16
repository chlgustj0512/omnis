"""Check ownership after failed waits against actual file handoffs and closes."""
import argparse
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from check_reader_scopes import (DATA, DST, FAIL, READER, SRC, after_failure, branches,
                                 diagnosis, fn, pin, read_value, review, root, start_wait, target_check)
from check_refactor import digest, run
from source_fixture import fixed_id


def attempt(body, *, reason=None, fuel=None, target="dst", member=True, sync=False,
            before=(), after=(), use="r", extra="", direct=False, retry=False):
    inputs = [("r", READER), DST]
    worker = fn(1, "give", inputs, "result<text,text>", body)
    call = f"give(dst:{target},r:r)"
    read = read_value(use)
    failed = [read]
    if reason:
        no = ['return err("wrong reason")']
        on_error = failed if reason == "error" else no
        on_stop = failed if reason == "stop" else no
        failed = ["const cause value:why", branches("cause", ("실행실패(fault)", on_error),
                                                      ("작업중단(stop)", on_stop))]
    accepted = ['return err("unexpected success")']
    if sync:
        query = branches(call, ("실패(why)", [read]), ("성공(v)", accepted))
    else:
        budget = "" if fuel is None else f",{fuel}"
        kind = "start" if member else "scope"
        wait = branches("task.wait(alias)", ("실패(why)", failed), ("성공(v)", accepted))
        if direct:
            wait = (branches("task.wait(alias)", ("실패(실행실패(fault))", on_error),
                             ("실패(작업중단(stop))", on_stop))
                    + '\n@-3 경우 패턴:성공(v)\n@-3-1 return err("unexpected success")')
        if retry:
            wait = branches("task.wait(job)", ("실패(first)", [wait]), ("성공(firstOk)", accepted))
        query = branches(f"task.{kind}({call}{budget})", FAIL,
                         ("성공(job)", ["const alias value:job", *after, wait]))
    if target == "same":
        query = branches("file.receive_here()", FAIL, ("성공(same)", [query]))
    mid = fn(4, "middle", [*SRC, DST], "result<text,text>", [
        branches("file.open_read(src)", FAIL, ("성공(r)", [*before, query]))])
    top = fn(7, "outer", SRC, "result<text,text>", [
        branches("file.receive_here()", FAIL, ("성공(dst)", [
            start_wait("middle(src:src,dst:dst)", ["return ok(answer)"])]))])
    return worker + extra + mid + top + root()


def samples():
    # The instruction number is specific to this expression. The same
    # budget stops before a move if there are earlier statements.
    for fuel in (0, 1, 2, 6, 7, 8, 9, 32):
        moved = fuel >= 8
        yield f"steps-{fuel}", after_failure(fuel), "conditional" if moved else "clear", moved
    delay = [f"const step{i} value:{i}" for i in range(35)]
    move = "file.move_read(r,dst)"
    rejected = ("실패(problem)", ['return ok("rejected")'])
    accepted = ("성공(fresh)", ['return err("late")'])
    late = [branches(move, rejected, accepted)]
    # A real execution failure proves the move here. An unexamined error
    # also includes stops before a successful handoff.
    yield "error", attempt(late, reason="error"), "definite", True
    yield "error-direct", attempt(late, reason="error", direct=True), "definite", True
    yield "error-repeat", attempt(late, reason="error", retry=True), "definite", True
    yield "error-any", attempt(late), "conditional", True
    yield "error-sync", attempt(late, sync=True), "definite", True
    yield "error-copy", attempt(late, reason="error", before=["const kept value:r"],
                                use="kept"), "definite", True
    # A helper can return the error unchanged or propagate it to its caller.
    helper = fn(2, "passOn", [("r", READER), DST], "result<text,text>", late)
    for name, body in [("return", ["return passOn(r:r,dst:dst)"]),
                       ("propagate", ["const v value:propagate(passOn(dst:dst,r:r))", "return ok(v)"])]:
        yield name, attempt(body, extra=helper, reason="error"), "definite", True
    # A rejected transfer can be the only way the worker returns an error.
    early = [branches(move, ("실패(problem)", ['return err("early")']),
                      ("성공(fresh)", ['return ok("moved")']))]
    yield "same-owner", attempt(early, target="same"), "clear", False
    yield "borrowed", attempt(early, member=False), "clear", False
    # Only the task's execution error is being handled. It can precede
    # any move even if a stop in another path might follow a move.
    early_test = ['if rFlag()\n@-1 then\n@-1-1 return err("early")\n@-2 else\n@-2-1 '
                  + early[0].replace("@", "@-2-1")]
    flag = fn(2, "rFlag", [], "boolean", ["return true"])
    yield "early-error", attempt(early_test, reason="error", extra=flag), "clear", False
    mixed = [early_test[0].replace('return ok("moved")', 'return err("late")')]
    yield "mixed-error", attempt(mixed, reason="error", extra=flag), "conditional", False
    yield "before", attempt(delay + late, reason="stop", fuel=32), "clear", False
    yield "after", attempt(late, reason="stop", fuel=7, direct=True), "conditional", True
    for budget in (6, 7):
        yield f"const-{budget}", attempt(late, reason="stop", fuel="limit", before=[
            f"const limit value:{budget}"]), "conditional" if budget == 7 else "clear", budget == 7
    # The body may be interrupted in a plain call before that call returns.
    yield "nested-stop", attempt(["return passOn(dst:dst,r:r)"], reason="stop", fuel=15,
                                 extra=helper), "conditional", True
    # Cancellation need not undo a move. Observe the event order too.
    for name, pauses in [("cancel-early", 0), ("cancel-late", 14)]:
        slow = [branches(move, rejected, ("성공(fresh)", delay + ['return err("late")']))]
        after = [f"const pause{i} value:{i}" for i in range(pauses)] + ["const quit value:task.cancel(job)"]
        yield name, attempt(slow, reason="stop", after=after), "conditional", bool(pauses)


def observe(exe, image, data, name, expired, answer, hit):
    args = ["--read-file", data]
    rows = [json.loads(s) for s in run(exe, "trace-files", image, "--effects", *args).splitlines()]
    assert rows[0]["artifactSha256"] == digest(image)
    sites = {r["site"]: r["id"] for r in rows if r["event"] == "site"}
    opened, = [r for r in rows if r["event"] == "file-open"]
    closed, = [r for r in rows if r["event"] == "file-close"]
    use, = [r for r in rows if r["event"] == "file-read"]
    moves = [r for r in rows if r["event"] == "file-move"]
    assert opened["ticket"] == closed["ticket"] and opened["nextReader"] == use["reader"]
    assert opened["state"] == closed["state"] == "ok"
    assert rows.index(opened) < rows.index(use) < rows.index(closed)
    if hit:
        assert hit["use"]["id"] == sites[use["site"]]
    if expired:
        move, = moves
        assert rows.index(opened) < rows.index(move) < rows.index(use)
        assert move["state"] == "ok" and move["reader"] == use["reader"]
        assert move["owner"] == opened["owner"] != move["to"] == closed["owner"]
        assert (move["actor"] == move["owner"]) == (name == "error-sync")
        assert move["nextReader"] == closed["reader"] != move["reader"]
        assert move["ticket"] == closed["ticket"] and use["code"] == "expired"
        assert hit and sites[move["site"]] == hit["transfers"][0]["site"]["id"]
    else:
        assert use["state"] == "data" and use["reader"] == closed["reader"]
        assert opened["owner"] == closed["owner"]
        if name in ("same-owner", "borrowed"):
            denial, = moves
            assert denial["state"] == "error"
            assert denial["code"] == ("not_owner" if name == "borrowed" else "receiver_unavailable")
        else:
            assert not moves
    audit = [json.loads(s) for s in run(exe, "audit-tasks", image, "--events", *args).splitlines()]
    last = audit[-1]
    assert last["value"] == answer and last["fileClosers"] == 1 and not last["unread"]
    if name == "error-sync":
        outcome = "sync"
        assert not last["tasks"] and last["outcomes"]["done"] == last["started"]
    else:
        outcome = ("cancelled" if name.startswith("cancel-") else
                   "resource" if name.startswith(("steps-", "const-")) or name in ("before", "after", "nested-stop")
                   else "failed")
        assert last["outcomes"][outcome] == 1
        finished, = [e for e in audit if e["event"] == "finish" and e["outcome"] == outcome]
        waits = [e for e in audit if e["event"] == "read" and e["ticket"] == finished["ticket"]]
        assert len(waits) == (2 if name == "error-repeat" else 1)
        assert all(e["outcome"] == outcome and audit.index(finished) < audit.index(e) for e in waits)
        if expired:
            assert finished["ticket"] == moves[0]["actor"]
    return dict(outcome=outcome, use=sites[use["site"]], oldReader=use["reader"],
                closedReader=closed["reader"], move=sites[moves[0]["site"]] if expired else None,
                result="expired" if expired else "read")


def check(exe, previous, base, work, name, code, want, expired):
    work.mkdir()
    raw, pkg, image = [work / ("case." + suffix) for suffix in ("omni", "ons", "obc")]
    raw.write_bytes(pin(code, "stops/" + name, 1, True).encode())
    run(exe, "pack", pkg, raw)
    run(exe, "build", raw, image)
    before = {path: digest(path) for path in (raw, pkg, image)}
    item = dict(name=name, source=before[raw], image=before[image], diagnosis=want)
    hit = None
    for path, selector in ((raw, ()), (pkg, (fixed_id(f"stops/{name}/1/4"),))):
        report = review(exe, "review-readers", path, *selector)
        assert diagnosis(report) == want, (name, report)
        if base and path == raw:
            seed = review(base / "seed.exe", "review-readers", path)
            for group in ("findings", "conditional"):
                assert report[group] == seed[group], (name, group)
            if name == "steps-8":
                for stage in ("first", "second"):
                    host = base / stage / "omnis.exe"
                    response = subprocess.run([host, "review-readers", path], capture_output=True, timeout=60)
                    assert response.returncode == 2 and b"E_ARGUMENT" in response.stderr
        if want != "clear":
            found, = report["findings"] + report["conditional"]
            assert found["code"] == ("expired-reader" if want == "definite" else "conditional-reader")
            assert found["operation"] == "file.byte_at" and found["function"]["name"] == "middle"
            transfer, = found["transfers"]
            if name != "error-sync":
                launch = transfer["taskStart"]
                # Packing can renumber declarations. Compute the identity
                # from the original source and require it in both views.
                site, = [s.split()[0] for s in code.splitlines() if "task.start(" in s]
                assert launch["id"] == fixed_id(f"stops/{name}/1/{site}")
                if path == raw:
                    assert launch["path"] == site
            else:
                assert "taskStart" not in transfer
            if hit:
                assert hit["use"]["id"] == found["use"]["id"]
                assert hit["transfers"][0]["site"]["id"] == transfer["site"]["id"]
            hit = found
    if name in ("steps-8", "error", "nested-stop"):
        focused = review(exe, "review-readers", raw, "9")
        assert diagnosis(focused) == want
        nested, = focused["findings"] + focused["conditional"]
        assert nested["use"]["id"] == hit["use"]["id"] and len(nested["via"]) == 2
    answer = '성공(성공("expired"))' if expired else '성공(성공("read"))'
    for path in before:
        assert run(exe, "run", path, "--read-file", DATA) == answer, (name, path)
    item.update(observe(exe, image, DATA, name, expired, answer, hit))
    if previous:
        base = work / "previous.obc"
        run(previous, "build", raw, base)
        assert base.read_bytes() == image.read_bytes()
        assert run(previous, "run", base, "--read-file", DATA) == answer
        item["previous"] = diagnosis(review(previous, "review-readers", raw))
    assert all(digest(p) == h for p, h in before.items())
    return item


def linked(exe, previous, work):
    # Start a public library function from the client, then use the
    # client's original grant in its execution-error handler.
    work.mkdir()
    raw, lib, lock, src = [work / p for p in ("give.omni", "give.ons", "give.lock", "consumer.omni")]
    code = next(code for name, code, _, _ in samples() if name == "error")
    worker, client = code.split("4 function middle")
    worker = worker.replace("function give", "function give module:M visibility:public")
    client = "4 function middle" + client.replace("task.start(give(", "task.start(L::give(")
    raw.write_bytes(pin(worker, "stop-lib", 1, True).encode())
    src.write_bytes(pin(client, "stop-client", 1, True).encode())
    run(exe, "pack", lib, raw)
    run(exe, "lock", lock, lib, "M", "L")
    before = {p: digest(p) for p in (raw, src, lib, lock)}
    report = review(exe, "review-readers-linked", "4", lock, src, lib)
    assert diagnosis(report) == "definite", report
    hit, = report["findings"]
    transfer, = hit["transfers"]
    assert transfer["taskStart"]["id"] == fixed_id("stop-client/1/4-4-2-1")
    assert transfer["site"]["id"] == fixed_id("stop-lib/1/1-4")
    assert transfer["site"]["unit"] != transfer["taskStart"]["unit"] == hit["use"]["unit"]
    for tool, name, extra in [(exe, "reuse", []), (exe, "full", ["--recheck-libraries"]), (previous, "old", [])]:
        if not tool:
            continue
        image = work / (name + ".obc")
        run(tool, "build", src, image, "--lock", lock, "--library", lib, *extra)
        assert image.read_bytes() == (work / "reuse.obc").read_bytes()
        answer = '성공(성공("expired"))'
        assert run(tool, "run", image, "--read-file", DATA) == answer
        observe(tool, image, DATA, name, True, answer, hit)
    assert all(digest(p) == h for p, h in before.items())


def example(exe, previous, work):
    src = DATA.with_name("인계중단.omni")
    targets = target_check(exe, work / "target", [("인계중단", "1-2")])
    text = src.read_text(encoding="utf8")
    assert text.count("),7)") == 1
    answers = {6: "옛표로 읽었습니다.", 7: "expired", 8: "인계와 반환을 마쳤습니다."}
    for fuel, result in answers.items():
        test = work / f"case-{fuel}.omni"
        test.write_bytes(text.replace("),7)", f"),{fuel})").encode())
        image = test.with_suffix(".obc")
        run(exe, "build", test, image)
        report = review(exe, "review-readers", test, "4")
        assert diagnosis(report) == ("clear" if fuel == 6 else "conditional")
        if fuel == 7:
            assert test.read_bytes() == src.read_bytes()
            hit, = report["conditional"]
            assert test.read_bytes()[hit["startByte"]:hit["endByte"]].decode() == "옛표"
            transfer, = hit["transfers"]
            assert transfer["site"]["path"] == "1-4" and transfer["taskStart"]["path"] == "2-4-2-1"
        for path in (test, image):
            assert run(exe, "run", path, "--read-file", DATA) == f'성공(성공("{result}"))'
        if previous:
            old = work / f"old-{fuel}.obc"
            run(previous, "build", test, old)
            assert old.read_bytes() == image.read_bytes()
    return dict(source=digest(src), observed={str(k): v for k, v in answers.items()}, rv64Virt=targets)


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--report", type=Path)
    cli.add_argument("--base", type=Path, help="fresh page build including standalone seed")
    args = cli.parse_args()
    exe = args.exe.resolve(strict=True)
    previous = args.previous.resolve(strict=True) if args.previous else None
    data = digest(DATA)
    base = args.base.resolve(strict=True) if args.base else None
    with TemporaryDirectory() as tmp:
        linked(exe, previous, Path(tmp) / "linked")
        example_result = example(exe, previous, Path(tmp))
        rows = [check(exe, previous, base, Path(tmp) / name, name, code, want, expired)
                for name, code, want, expired in samples()]
    assert digest(DATA) == data
    totals = {kind: sum(r["diagnosis"] == kind for r in rows)
              for kind in ("definite", "conditional", "clear")}
    expired = sum(r["result"] == "expired" for r in rows)
    assert totals == dict(definite=7, conditional=10, clear=10) and expired == 15
    if args.report:
        header = dict(format="omnis-reader-stops/1", exe=digest(exe), data=data, totals=totals, example=example_result)
        if previous:
            header["previous"] = digest(previous)
        lines = ",\n".join("    " + json.dumps(row, ensure_ascii=False) for row in rows)
        content = json.dumps(header, indent=2)[:-2] + ',\n  "cases": [\n' + lines + '\n  ]\n}\n'
        assert json.loads(content) == dict(header, cases=rows)
        with args.report.open("xb") as out:
            out.write(content.encode())
    print(f"인계와 중단 · {len(rows)}개 프로그램, 만료 {expired}개, 정상 읽기 {len(rows)-expired}개, "
          f"확정 {totals['definite']}개, 조건부 {totals['conditional']}개, 경고 없음 {totals['clear']}개")


if __name__ == "__main__":
    main()
