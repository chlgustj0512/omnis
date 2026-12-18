"""Verify task refactoring across packages, including equal-output counterexamples."""
import argparse
import json
from hashlib import sha256
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from check_channel_choices import ARM, OPEN, READ, SEND, RET, counters, slot
from check_common_semantics import ICOUNT, TARGET, TRACE, guest, some
from check_fault_sites import lookup
from check_fold_refactor import reject
from check_refactor import Refusal, Suite, digest, refactor, run
from check_task_states import compile_task
from check_task_turns import EXPECTED, FIRST, TOTAL, transfer
from check_virt_channels import ok
from check_virt_tasks import machine
from refactor_tasks import explain, review
from source_fixture import fixed_id, pin
from test_channel_records import DECL
from test_channels import call, choose, fn, match

KIND = "option<Packet>"
SAMPLE = "some(Packet(byte0:37,spare:none))"
BUDGET = 134217728
CANCEL_TYPE = "result<result<integer,task.start_error>,channel.error>"


def module(source):
    return re.sub(r"^(\d+ (?:function|record) [^\n ]+)$", r"\1 module:Flow visibility:public", source, flags=re.M)


def readings(direct, reverse=False, check_order=False):
    values = ["none", "some(Packet(byte0:0,spare:none))"]
    if reverse:
        values.reverse()
    sender = fn(41, "write0", [("tx", f"channel.send_end<{KIND}>")], "result<boolean,channel.error>", [
        f"const a value:propagate(channel.send(tx,{SAMPLE}))",
        f"const b value:propagate(channel.send(tx,{values[0]}))",
        f"return channel.send(tx,{values[1]})"])
    # In the negative controls both orders sum to 37. In the portable
    # case have the program itself check each position and the final close.
    missing = -1 if check_order else 0
    score = fn(42, "score", [("reading", KIND)], "integer", [
        some("reading", "return integer.widen(item.byte0)", none=f"return {missing}")])
    get = ["const " + v + " value:propagate(channel.receive(rx))" for v in ("x", "y", "z")]
    answer = "return ok(start0+score(reading:x)+score(reading:y)+score(reading:z))"
    if check_order:
        verified = choose('channel.error_code(end0) = "closed" 그리고 (score(reading:x) = 37) '
                          '그리고 (score(reading:y) = -1) 그리고 (score(reading:z) = 0)',
                          "return ok(start0+score(reading:x))", "return ok(-2)")
        answer = match("channel.receive(rx)", [verified], ["return ok(-3)"], "extra", "end0")
    return sender + score + fn(43, "readings", [], RET, [
        "const start0 value:0",
        f"const rx value:propagate(channel.{'direct' if direct else 'open'}<{KIND}>())",
        match("task.start(write0(tx:channel.sender(rx)))", ["return ok(-1)"],
              get + [answer])])


def problem():
    return fn(78, "fail0", [], RET, [
        OPEN.format(KIND), ARM, SEND.format("some(Packet(byte0:0,spare:none))"), READ,
        some("got", "return ok(1 % integer.widen(item.byte0))")])


def make_project(exe, home, direct):
    home.mkdir()
    # The destination also has a same-named record and function in another module.
    source = transfer(direct, check_reason=True) + DECL.replace("1 ", "40 ", 1).replace("\n1-", "\n40-") + readings(direct, check_order=True) + problem()
    extra = module(DECL + fn(2, "readings", [], RET, ["return ok(-37)"])).replace("module:Flow", "module:Extra")
    padding = fn(99, "pad module:Base visibility:public", [], "integer", ["return 9"])
    for name, body in (("src", module(source) + padding), ("dst", extra)):
        doc = home / (name + ".ons")
        src = home / (name + ".omni")
        src.write_text(pin(body, name, 0, True), encoding="utf8")
        run(exe, "pack", doc, src)
    app = home / "app.omni"
    app.write_text(fn(1, "main", [], CANCEL_TYPE, ["return X::main()"]) +
                   fn(2, "readings", [], RET, ["return X::readings()"]) +
                   fn(3, "fail0", [], RET, ["return X::fail0()"]), encoding="utf8")
    run(exe, "lock", home / "app.lock", home / "src.ons", "Base", "Basis",
        home / "src.ons", "Flow", "X", home / "dst.ons", "Extra", "Target")
    return app


def libraries(home):
    return ["--lock", home / "app.lock", "--library", home / "src.ons", "--library", home / "dst.ons"]


def inspect_move(exe, work, home, direct, qemu):
    app = home / "app.omni"
    libs = libraries(home)
    image = work / (home.name + ".obc")
    run(exe, "build", app, image, *libs)
    stable = []
    units = set()
    for entry in ("main", "readings"):
        rows = list(map(json.loads, call(exe, "audit-tasks", image, "--review", entry).splitlines()))
        sites = {r["site"]: r for r in rows if r["event"] == "site"}
        units.update(s["unit"] for s in sites.values() if "id" in s)
        sends = [r for r in rows if r.get("operation") == "send" and r["ok"]]
        transfers = [(sites[r["site"]]["id"], r["sent"]["dataSha256"]) for r in sends]
        sealed = [(r["reason"], r["buffered"]) for r in rows if r["event"] == "seal"]
        stable.append((transfers, sorted(sealed)))
        if entry == "main":
            assert len(sends) == 2 and sorted(sealed) == [("peer_cancelled", False), ("peer_cancelled", not direct)]
            assert rows[-1]["value"] == EXPECTED
        else:
            assert [reason for reason, _ in sealed] == ["closed"]
            assert len(set(v for _, v in transfers)) == len(transfers) == 3
            assert rows[-1]["value"] == "성공(37)"
    error_id = fixed_id("src/0/78-6-2-1")
    error = subprocess.run([exe, "run", image, "fail0"], capture_output=True, timeout=30)
    assert error.returncode and not error.stdout and b"E_ZERO_DIVIDE" in error.stderr
    assert f"[id={error_id}]" in error.stderr.decode()
    for entry in ("main", "readings", "fail0"):
        flags = (TARGET, "--task", entry, TRACE, *libs)
        target = work / (home.name + "-" + entry + ".elf")
        img, info = compile_task(exe, app, flags, target)
        if not qemu:
            continue
        if entry == "fail0":
            lines, _ = machine(qemu, img, 6)
            site = lookup(exe, app, flags, info, lines[0], 1)
            assert site["id"] == error_id and site["reason"] == "zero-divisor"
            assert site["functionId"] == fixed_id("src/0/78")
        else:
            got, trace = guest(qemu, img, ICOUNT)
            if entry == "main":
                assert got == ok(8, TOTAL + FIRST)
                assert counters(trace)[:5] == (2, 3, int(not direct), 1 + int(direct), 2)
                cancel, = (s for s in trace if s.startswith("OMNIS CANCEL "))
                assert [int(x, 16) for x in cancel.split()[2:]] == [1, 1, 1]
            else:
                assert got == ok(8, 37) and counters(trace)[2:5] == ((0, 3, 3) if direct else (3, 0, 3))
    return stable, units


def move(exe, work, direct, qemu):
    work.mkdir()
    home = work / "original"
    app = make_project(exe, home, direct)
    before = {p.name: digest(p) for p in home.iterdir()}
    dest, report = Suite(work, exe).edit("moved", app, "move", "X", "Target", *libraries(home),
                                         "--task-case", "main", "--task-case", "readings",
                                         "--task-quantum", "1", "--task-quantum", "7", "--usage")
    assert {p.name: digest(p) for p in home.iterdir()} == before
    assert report["changed"] == ["app.lock", "dst.ons", "src.ons"]
    rows = report["results"]
    assert [r["quantum"] for r in rows] == [32, 1, 7] * 2
    for r in rows:
        cancel = r["entry"] == "main"
        assert r["value"] == (EXPECTED if cancel else "성공(37)")
        assert r["tasks"]["sent"] == r["tasks"]["delivered"] == (2 if cancel else 3)
        assert r["tasks"]["outcomes"]["cancelled"] == int(cancel)
    a, first = inspect_move(exe, work, home, direct, qemu)
    b, second = inspect_move(exe, work, dest, direct, qemu)
    assert a == b and len(first) == len(second) == 1 and first != second


def invalid_review(raw, image, expected):
    try:
        review(raw, digest(image), "main", [], 32, BUDGET, False)
    except Refusal as err:
        assert expected in str(err), err
    else:
        raise AssertionError(expected)


def origins(exe, work, previous):
    # Standalone bytecode with and without modules. Record 10 comes first
    # on disk but last in numeric declaration order. Its ID must not matter.
    source = work / "probe.omni"
    identity = fixed_id("probe/0/1")
    decoy = re.sub(r"^1(?=-| )", "10", DECL, flags=re.M).replace("Packet", "Decoy")
    for mod in ("", " module:Extra visibility:public"):
        extra = decoy + fn(11, "side" + mod, [], "integer", ["return 9"])
        for value in ("none", SAMPLE):
            original = pin(extra + slot(value, "return ok(1)", KIND, DECL), "probe", 0, True)
            summaries, older = [], []
            for i, text in enumerate((original, original.replace(identity, fixed_id("substitute")),
                                      original.replace(fixed_id("probe/0/10"), fixed_id("unrelated")),
                                      original.replace(f' @id:"{identity}"', ""))):
                source.write_bytes(text.encode())
                image = work / f"p{int(bool(mod))}-{value == SAMPLE}-{i}.obc"
                run(exe, "build", source, image)
                raw = call(exe, "audit-tasks", image, "--review", "main")
                if i == 3:
                    invalid_review(raw, image, "E_TASK_ID")
                    assert review(raw, digest(image), "main", [], 32, BUDGET, True)[0]["recordPaths"]
                    continue
                end, summary = review(raw, digest(image), "main", [], 32, BUDGET, False)
                assert not end["recordPaths"] and end["value"] == "성공(1)"
                summaries.append(summary)
                if previous and i < 2:
                    prior = image.with_suffix(".old.obc")
                    run(previous, "build", source, prior)
                    assert prior.read_bytes() == image.read_bytes()
                    trace = call(previous, "audit-tasks", prior, "--review", "main")
                    invalid_review(trace, prior, "E_TASK_RESULT")
                    older.append(next(r["sent"]["dataSha256"] for r in map(json.loads, trace.splitlines()) if "sent" in r))
                if not i:
                    invalid_review(raw.replace(b"omnis-task-review/2", b"omnis-task-review/1"), image, "E_TASK_RESULT")
                    body = image.read_bytes()[:-64]
                    tag = b"\x011$" + identity.encode()
                    assert body.count(tag) == 1
                    for j, bad in enumerate((b"\x012$" + identity.encode(), b"\x011$" + fixed_id("probe/0/2").encode())):
                        corrupt = image.with_suffix(f".invalid{j}.obc")
                        changed = body.replace(tag, bad)
                        corrupt.write_bytes(changed + sha256(changed).hexdigest().encode())
                        call(exe, "audit-tasks", corrupt, "--review", "main", error="E_TASK_ID")
            assert summaries[0]["messagesSha256"] != summaries[1]["messagesSha256"]
            assert summaries[0] == summaries[2]
            if previous:
                assert len(older) == 2 and older[0] == older[1]


def result_arm(exe, work):
    # A successful result still promises a specific failure type.
    body = DECL + fn(2, "child", [], "result<integer,option<Packet>>", ["return ok(2)"])
    body += fn(3, "main", [], "result<integer,task.start_error>", [
        "const h value:propagate(task.start(child()))",
        match("task.wait(h)", ["return ok(-1)"], ["return ok(v)"])])
    original = pin(body, "arm", 0, True)
    images, results = [], []
    for i, text in enumerate((original, original.replace(fixed_id("arm/0/1"), fixed_id("substitute")))):
        src = work / f"arm{i}.omni"
        src.write_bytes(text.encode())
        image = src.with_suffix(".obc")
        run(exe, "build", src, image)
        fingerprint = digest(image)
        raw = call(exe, "audit-tasks", image, "--review", "main")
        end, summary = review(raw, fingerprint, "main", [], 32, BUDGET, False)
        assert end["value"] == "성공(2)"
        images.append((image, fingerprint, False))
        results.append(dict(entry="main", args=[], value=end["value"], tasks=summary, quantum=32, channelBytes=BUDGET))
    assert results[0]["tasks"]["root"] == results[1]["tasks"]["root"]
    assert results[0]["tasks"]["historySha256"] != results[1]["tasks"]["historySha256"]
    # A change confined to the child return has no channel location.
    def invoke(*args):
        return run(exe, *args)

    assert explain(invoke, images, *results) == ""
    images[1][0].write_bytes(images[0][0].read_bytes())
    try:
        explain(invoke, images, *results)
    except Refusal as err:
        assert "E_STALE" in str(err), err
    else:
        raise AssertionError("stale image was replayed")


def reject_change(exe, work, original, changed, entry, name, expected, *messages, multi=False):
    src, other = work / "original.omni", work / "changed.omni"
    src.write_bytes(original.encode())
    other.write_bytes(changed.encode())
    assert original != changed and run(exe, "run", src, entry) == run(exe, "run", other, entry) == expected

    class Wrong(refactor.Project):
        def build(self, directory, image, app, lock):
            if directory == self.after and (not multi or not self.initial_step):
                (directory / app).write_bytes(changed.encode())
            super().build(directory, image, app, lock)

    args = [src, "extract", entry, name, "adjust", "--task-case", entry]
    if multi:
        args.extend(["--then", "extract", "extra0", "early", "later"])
    reject(Suite(work, exe), Wrong, args, "E_TASK_CHANGE", *messages)
    assert src.read_bytes() == original.encode()


def delivery(exe, work, direct):
    extra = fn(50, "extra0", [], "integer", ["const early value:1", "return early"])
    original = pin(DECL + readings(direct) + extra, "order", 0, True)
    for n, changed in enumerate((original.replace(fixed_id("order/0/1"), fixed_id("substitute")),
                                 pin(DECL + readings(direct, True) + extra, "order", 0, True)), 1):
        reject_change(exe, work, original, changed, "readings", "start0", "성공(37)",
                      "messagesSha256", f"{n}번째 전달", fixed_id("order/0/43-3"),
                      fixed_id(f"order/0/41-{n+2}"), fixed_id(f"order/0/43-4-2-{n}"), multi=n == 2)


def closing(exe, work):
    def program(fail):
        worker = fn(1, "writer", [("tx", "channel.send_end<boolean>")], "result<boolean,text>", [
            match("channel.send(tx,true)", ['return err("send")'],
                  ['return err("worker")' if fail else "return ok(true)"])])
        parent = fn(2, "main", [], RET, [
            "const base value:1", "const rx value:propagate(channel.direct<boolean>())",
            match("task.start(writer(tx:channel.sender(rx)))", ["return ok(-1)"], [
                "const first value:propagate(channel.receive(rx))",
                match("task.wait(h)", ["return ok(base)"], ["return ok(base)"])], "h", "problem")])
        return pin(worker + parent, "reason", 0, True)

    reject_change(exe, work, program(False), program(True), "main", "base", "성공(1)",
                  "closed", "peer_failed", fixed_id("reason/0/2-3"))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--previous", type=Path, help="optional pre-change review/1 runner")
    parser.add_argument("--qemu", type=Path)
    args = parser.parse_args()
    exe = args.exe.resolve()
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        origins(exe, root, args.previous)
        result_arm(exe, root)
        closing(exe, root)
        for direct in (False, True):
            delivery(exe, root, direct)
            move(exe, root / ("direct" if direct else "open"), direct, args.qemu)
    print("작업 식별 · 묶음 선언과 없음, 전달 순서, 닫힘 사유, 두 패키지 이동 전후 12쌍 ·",
          "RISC-V 12회 부팅" if args.qemu else "RISC-V 생성만 검사")


if __name__ == "__main__":
    main()
