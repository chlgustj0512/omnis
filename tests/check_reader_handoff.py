"""Exercise the same file handoff programs on Windows and both RISC-V inputs."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_common_semantics import DISK, FILE, ICOUNT, TARGET, TRACE, device, guest, host, pack_disk, preview
from check_reader_carry import loop
from check_reader_lifetime import review
from check_reader_scopes import FAIL, read_value
from check_reader_stops import samples
from check_refactor import digest, run
from check_virt_file import options, pack
from source_fixture import fixed_id
from test_channels import choose
from test_file_handoff import (DATA, DST, OPEN, READER, SRC, branches, fn, leaf, outer, programs,
                               result, root, start_wait, text_ok)


def require(expr, name, body):
    return branches(expr, ("실패(" + name + "Err)", ['return err("unexpected failure")']),
                    ("성공(" + name + ")", body))


def cleanup_order(moved, prior, later):
    # A channel places the acquisition between two registration points.
    # Waiting on the ticket retrieves the same handle, even after close.
    args = [*SRC, ("gate", "channel.receive_end<boolean>")]
    give = "return ok(reader)"
    call = "task.start(worker(src:src,gate:gate))"
    if moved:
        args.append(DST)
        give = require("file.move_read(reader,dst)", "adopted", ["return ok(adopted)"])
        call = "task.scope(worker(src:src,gate:gate,dst:dst))"
    acquire = require("file.open_read(src)", "reader", [give])
    sender_cleanup = ""
    if moved:
        # A queued cleanup marks the lifetime but is not the owner.
        sender_cleanup = fn(3, "finish", [], result("boolean", "text"), ["return ok(true)"])
        acquire = require("task.cleanup(finish())", "saved", [acquire])
    worker = fn(1, "worker", args, result(READER, "text"), [require("channel.receive(gate)", "arrived", [acquire])])
    # Opening a reader during cleanup must not make an expired reader live again.
    good = "return ok(true)"
    require_closed = choose("closed", good, 'return err("closed too early")')
    require_live = choose("closed", 'return err("read after close")', good)
    observed = branches("file.byte_at(r,0)", ("실패(e)", [
        choose('file.error_code(e) = "expired"', require_closed.replace("@", "@-1-1"), 'return err("wrong error")')]),
        ("성공(v)", [choose("v = 있음(79)", require_live.replace("@", "@-1-1"), 'return err("wrong byte")')]))
    previous = require("task.wait(t)", "r", [observed])
    fresh = choose("first = 있음(79)", previous.replace("@", "@-1-1"), 'return err("fresh reader failed")')
    inspect = fn(2, "inspect", [*SRC, ("t", "task<file.reader,text>"), ("closed", "boolean")],
                 result("boolean", "text"), [require("file.open_read(src)", "own", [
                     require("file.byte_at(own,0)", "first", [fresh])])])
    ops = []
    if prior:
        ops.append(("task.cleanup(inspect(src:src,t:h,closed:true))", "earlier"))
    ops.extend([("channel.send(channel.sender(gate),true)", "sent"), ("task.wait(h)", "done")])
    if later:
        ops.append(("task.cleanup(inspect(src:src,t:h,closed:false))", "later"))
    body = "return ok(true)"
    for expr, name in reversed(ops):
        body = require(expr, name, [body])
    start = require(call, "h", [body])
    if moved:
        start = require("file.receive_here()", "dst", [start])
    parent = fn(7, "outer", SRC, result("boolean", "text"), [require("channel.open<boolean>()", "gate", [start])])
    return worker + inspect + sender_cleanup + parent + root("boolean")


def review_cleanup(exe, doc, name, source, rows, moved, prior):
    sites = {r["site"]: r["id"] for r in rows if r["event"] == "site"}
    expired = [r for r in rows if r.get("code") == "expired" and r["event"] == "file-read"]
    assert len(expired) == int(prior)
    for path, selection in ((doc.with_suffix(".omni"), []), (doc, [fixed_id(name + "/0/9")])):
        report = review(exe, "review-readers", path, *selection)
        assert not report["conditional"] and "limits" not in report
        assert len(report["findings"]) == int(prior)
        if not prior:
            continue
        hit, = report["findings"]
        assert hit["code"] == "expired-reader" and not hit["transfers"] and "scopeExits" not in hit
        assert hit["use"]["id"] == sites[expired[0]["site"]] and hit["operation"] == "file.byte_at"
        proof, = hit["cleanupOrder"]
        operation = "file.move_read" if moved else "file.open_read"
        assert proof["operation"] == operation
        event = next(r for r in rows if r["event"] == ("file-move" if moved else "file-open"))
        assert proof["acquire"]["id"] == sites[event["site"]]
        # Two callbacks can use exactly the same statement. Check which
        # registration expired, even when the other one still reads data.
        for key, part in (("register", "closed:true"), ("launch", "worker(src:src"),
                          ("channel", "channel.open"), ("receive", "channel.receive(")):
            line, = [s for s in source.splitlines() if part in s]
            assert proof[key]["id"] == fixed_id(name + "/0/" + line.split()[0])


def check_cleanup(exe, work, devices, qemu):
    boots = 0
    for moved in (False, True):
        for prior, later in ((True, False), (False, True), (True, True)):
            name = f"cleanup-{int(moved)}-{int(prior)}-{int(later)}"
            source = cleanup_order(moved, prior, later)
            doc = host(exe, work, name, source, "성공(성공(참))", DATA)
            log = run(exe, "trace-files", doc.with_suffix(".obc"), "--effects", "--read-file", DATA)
            rows = [json.loads(line) for line in log.splitlines()]
            issued = "file-move" if moved else "file-open"
            reader = next(r["nextReader"] for r in rows if r["event"] == issued)
            events = [(r["event"], r.get("code", r["state"])) for r in rows
                      if r["event"] in ("file-read", "file-close") and r["reader"] == reader]
            # Registrations unwind in reverse order, including the implicit close.
            expected = [("file-read", "data")] if later else []
            expected.append(("file-close", "ok"))
            if prior:
                expected.append(("file-read", "expired"))
            assert events == expected, (name, events)
            review_cleanup(exe, doc, name, source, rows, moved, prior)
            for target, opts in devices.items():
                image = work / f"{name}{target}.elf"
                flags = (TARGET, target, "main", TRACE)
                info = preview(exe, doc, *flags)
                assert ("readerLeases" in info) == moved
                run(exe, "build", doc, image, *flags)
                assert digest(image) == info["sha256"]
                if qemu:
                    actual, _ = guest(qemu, image, opts)
                    assert actual == "OK 01 0000000000000001", (name, target, actual)
                    boots += 1
    return boots


def cancelled(moved):
    # Never use a delay to order cancellation against a move. Acknowledge
    # the chosen point, then wait on a second channel which is never sent.
    args = [("r", READER), DST, ("ack", "channel.send_end<boolean>"),
            ("gate", "channel.receive_end<boolean>")]

    move = "file.move_read(r,dst)"
    done = ['return ok("unexpected completion")']
    block = require("channel.receive(gate)", "release", done if moved else [require(move, "fresh", done)])
    signal = require("channel.send(ack,true)", "sent", [block])
    worker = fn(1, "give", args, result("text", "text"), [require(move, "fresh", [signal]) if moved else signal])
    check = branches("task.wait(job)", ("실패(why)", [
        branches("why", ("실행실패(fault)", ['return err("failed")']),
                 ("작업중단(stop)", [read_value("r")]))]), ("성공(v)", ['return err("finished")']))
    cancel = require("channel.receive(ready)", "confirm", ["const quit value:task.cancel(job)", check])
    start = require("task.start(give(r:r,dst:dst,ack:channel.sender(ready),gate:gate))", "job", [cancel])
    rx = "channel.receive_end<boolean>"
    control = fn(3, "control", [("r", READER), DST, ("ready", rx), ("gate", rx)], result("text", "text"), [start])
    call = "return control(r:r,dst:dst,ready:ready,gate:gate)"
    gates = require("channel.open<boolean>()", "ready", [require("channel.open<boolean>()", "gate", [call])])
    middle = fn(4, "middle", [*SRC, DST], result("text", "text"), [require("file.open_read(src)", "r", [gates])])
    return worker + control + middle + outer("middle(src:src,dst:dst)", ["return ok(answer)"]) + root()


def full():
    # All tokens are live. Moving one must not require another slot.
    report = choose("n = 62", 'return ok("full62")',
                    choose("n = 64", 'return ok("full64")', 'return ok("wrong limit")')
                    .replace("@", "@-2-1"))
    overflow = branches("file.open_read(src)", ("실패(why)", [
        "const fresh value:propagate(file.move_read(r,dst))",
        "const valid value:propagate(file.byte_at(fresh,0))",
        choose('file.error_code(why) = "capacity"', report.replace("@", "@-1-1"), 'return ok("bad error")')]),
        ("성공(extra)", ["set target:n value:(n + 1)"]))
    body = [OPEN, "var n type:integer value:1", loop("times count:64", overflow), 'return ok("no limit")']
    return leaf(body) + outer("leaf(src:src,dst:dst)", ["return ok(answer)"]) + root()


def reuse():
    give = leaf([OPEN, "return file.move_read(r,dst)"], READER)
    parent = fn(4, "middle", SRC, result(READER, "text"), [
        branches("file.receive_here()", FAIL, ("성공(dst)", [
            start_wait("leaf(src:src,dst:dst)", ["return ok(answer)"])]))])
    verify = branches("file.byte_at(newReader,0)", ("실패(bad)", ['return err("bad")']),
                      ("성공(value2)", [read_value("answer", chunk=True)]))
    reopen = branches("file.open_read(src)", FAIL, ("성공(newReader)", [verify]))
    again = branches("task.wait(nextJob)", ("실패(waitErr)", ['return err("wait")']),
                     ("성공(nextAnswer)", ["const kept value:nextAnswer"]))
    start = branches("task.scope(middle(src:src))", ("실패(denied)", ['return err("denied")']),
                     ("성공(nextJob)", [again]))
    churn = loop("times count:70", start)
    body = fn(7, "outer", SRC, result("text", "text"), [start_wait("middle(src:src)", [churn, reopen])])
    return give + parent + body + root()


def examples():
    for name, src, expected in programs():
        if name in ("no-scope", "sender-cancel", "receiver-cancel"):
            continue  # Replace exported receiver and timing assumptions with controlled fixtures below.
        yield name, src, expected
    source = DATA.with_name("인계중단.omni").read_text(encoding="utf8")
    assert source.count("),7)") == 1
    for fuel, value in [(6, "옛표로 읽었습니다."), (7, "expired"), (8, "인계와 반환을 마쳤습니다.")]:
        yield f"budget{fuel}", source.replace("),7)", f"),{fuel})"), text_ok(value)
    source = DATA.with_name("목록인계.omni").read_text(encoding="utf8")
    for index, expected in [(1, "expired"), (2, "읽음"), (0, "빈 칸")]:
        yield f"list{index}", source.replace("[1]", f"[{index}]"), text_ok(expected)
    outside = branches("file.receive_here()", ("실패(why)", ["return ok(file.error_code(why))"]),
                       ("성공(dst)", ['return err("unexpected")']))
    yield "outside", fn(1, "main", SRC, result("text", "text"), [outside]), '성공("scope_required")'
    yield "reuse", reuse(), text_ok("expired")
    yield "before", cancelled(False), text_ok("read")
    yield "after", cancelled(True), text_ok("expired")
    for name, src, _, moved in samples():
        if name.startswith(("steps-", "cancel-")):
            yield name, src, text_ok("expired" if moved else "read")
    yield "capacity", full(), text_ok("full62")


def check_effects(exe, doc, name):
    events = [json.loads(x) for x in run(exe, "trace-files", doc, "--effects", "--read-file", DATA).splitlines()]

    def select(event):
        return [r for r in events if r["event"] == "file-" + event and r.get("state") == "ok"]

    opened, closed, moved = select("open"), select("close"), select("move")
    expected = 62 if name == "capacity" else 1
    assert len(opened) == len(closed) == expected
    assert sorted(r["ticket"] for r in opened) == sorted(r["ticket"] for r in closed)
    assert len(moved) == (name != "before")
    if moved:
        change, = moved
        last, = [r for r in closed if r["ticket"] == change["ticket"]]
        assert change["owner"] != change["to"] == last["owner"]
        assert change["reader"] != change["nextReader"] == last["reader"]


def check_binding(exe, work):
    # A wrong refactoring can move the other reader of exactly the same file.
    # The result, move site and destination agree. Follow the original open
    # through the transfer to the closing scope, not the numeric ticket alone.
    _, original, expected = next(case for case in programs() if case[0] == "close-order")
    wrong = original.replace("file.move_read(r,dst)", "file.move_read(local,dst)")
    for case, src, wanted in [("original", original, "1-4"), ("wrong", wrong, "1-5")]:
        folder = work / case
        folder.mkdir()
        doc = host(exe, folder, "binding", src, expected, DATA)
        rows = [json.loads(x) for x in run(exe, "trace-files", doc.with_suffix(".obc"),
                                           "--effects", "--read-file", DATA).splitlines()]
        sites = {r["site"]: r["id"] for r in rows if r["event"] == "site"}
        move, = [r for r in rows if r["event"] == "file-move"]
        assert move["state"] == "ok" and sites[move["site"]] == fixed_id("binding/0/1-6")
        closed = {r["ticket"]: r["owner"] for r in rows if r["event"] == "file-close"}
        pair = [r for r in rows if r["event"] == "file-open" and r["owner"] == move["owner"]]
        assert len(pair) == 2 and move["to"] != move["owner"]
        for r in pair:
            selected = sites[r["site"]] == fixed_id("binding/0/" + wanted)
            assert selected == (r["nextReader"] == move["reader"]) == (r["ticket"] == move["ticket"])
            assert closed[r["ticket"]] == (move["to"] if selected else move["owner"])


def renders(info, name, expected):
    if name == "example":
        return {"OK 12 0000000000000000 000000000000004f"}
    prefix = "FAIL 0d EXEC TEXT" if name == "sender-budget" else "OK 0d"
    texts = {expected.split('"')[1]}
    if name == "capacity":
        texts = {"full64"}
    if name == "at-capacity":
        texts = {"reservation failed"}
    if name.startswith("cancel-"):
        # The parent has no acknowledgement in these two programs.
        texts = {"read", "expired"}
    symbols = {lit["text"]: lit["symbol"] for lit in info["channels"]["literals"]}
    return {f"{prefix} {symbols[text]:016x}" for text in texts}


def check(exe, previous, qemu, work):
    mem, disk = work / "input.bin", work / "input.raw"
    assert pack(DATA, mem) == pack_disk(DATA, disk) == DATA.stat().st_size
    devices = {FILE: options(mem), DISK: (*ICOUNT, *device(disk.name))}
    cases = boots = 0
    for name, src, expected in examples():
        doc = host(exe, work, name, src, expected, DATA)
        if previous:
            old = work / f"{name}-previous.obc"
            run(previous, "build", doc, old)
            assert digest(old) == digest(doc.with_suffix(".obc"))
        if name in ("before", "after", "capacity"):
            check_effects(exe, doc.with_suffix(".obc"), name)
        if name == "closing-receiver":
            # Returning a task ticket inside another task result still requires a separate protocol.
            for target in devices:
                flags = (TARGET, target, "main", TRACE)
                fault = preview(exe, doc, *flags, error="E_VIRT_CHANNEL")["error"]
                assert fault["id"] == fixed_id(name + "/0/9-3")
                image = work / f"{name}{target}.elf"
                run(exe, "build", doc, image, *flags, error="E_VIRT_CHANNEL")
                assert not image.exists()
            continue
        cases += 1
        entry = "주함수" if name == "example" or name.startswith(("list", "budget")) else "main"
        for target, opts in devices.items():
            flags = (TARGET, target, entry, TRACE)
            if previous and name in ("example", "list1"):
                fault = preview(previous, doc, *flags, error="E_VIRT_CHANNEL")["error"]
                assert fault["declaredType"] == "file.receiver" and fault["id"] == fixed_id(name + "/0/1-2")
            report = preview(exe, doc, *flags)
            image = work / f"{name}{target}.elf"
            info = json.loads(run(exe, "build", doc, image, *flags, "--stats"))
            assert digest(image) == report["sha256"] == info["sha256"]
            ops = [site for site in info["channels"]["sites"] if site["operation"].startswith("file.")]
            ids = {node["id"] for node in json.loads(doc.read_bytes())["nodes"]}
            assert all(site["id"] in ids for site in ops)
            # Packing can renumber functions. Anchor moves to their original statements.
            moves = {fixed_id(name + "/0/" + line.split()[0]) for line in src.splitlines()
                     if "file.move_read(" in line or "파일.읽기넘기기(" in line}
            assert moves == {s["id"] for s in ops if s["operation"] == "file.move_read"}, name
            assert any(s["operation"] == "file.receive_here" for s in ops)
            assert report.get("readerLeases") == info.get("readerLeases")
            if name in ("example", "outside"):
                plain = run(exe, "check-target", doc, *flags)
                assert ("읽기표 인계에 64칸" in plain) == ("2048바이트" in plain) == (name == "example")
            if name == "outside":
                assert "readerLeases" not in info
            else:
                assert any(s["operation"] == "file.move_read" for s in ops)
                limits = info["readerLeases"]
                assert limits["capacity"] == 64 and limits["bytes"] == 2048
            allowed = renders(info, name, expected)
            if qemu:
                actual, rows = guest(qemu, image, opts)
                assert actual in allowed, (name, target, actual, allowed)
                if name in ("before", "after") or name.startswith("cancel-"):
                    assert "OMNIS CANCEL 0000000000000001 0000000000000001 0000000000000001" in rows
                if name.startswith("cancel-"):
                    print(name, target, "read" if actual in renders(info, "early", text_ok("read")) else "expired")
                boots += 1
    return cases, boots, check_cleanup(exe, work, devices, qemu)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--qemu", type=Path)
    parser.add_argument("--previous", type=Path, help="optional compiler from ecb2ec8")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        exe = args.exe.resolve()
        previous = args.previous.resolve() if args.previous else None
        if previous:
            # No handoff in this earlier fixture. Its guest images must be byte-identical.
            earlier = DATA.with_name("구역만료.omni")
            for target in (FILE, DISK):
                flags = (TARGET, target, "주함수", TRACE)
                assert preview(exe, earlier, *flags)["sha256"] == preview(previous, earlier, *flags)["sha256"]
        check_binding(exe, work)
        cases, boots, cleanup_boots = check(exe, previous, args.qemu, work)
        assert cases == 34
        assert boots == (cases * 2 if args.qemu else 0)
        assert cleanup_boots == (12 if args.qemu else 0)
        print(f"기기 인계 · 원문 {cases}개와 정리 순서 6개 × Windows 3경로, 순서 미지정 2개와 한도 2개 별도, 중첩 작업표 거절 1개 추가,",
              f"기기 부팅 {boots + cleanup_boots}회" if args.qemu else "기기 미실행")


if __name__ == "__main__":
    main()
