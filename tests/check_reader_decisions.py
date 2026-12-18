"""Check that a repeated decision selects the same live or expired grant."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_common_semantics import DISK, FILE, ICOUNT, TARGET, TRACE, device, guest, ok, pack_disk, preview
from check_reader_arguments import fixed_id, locked, parent
from check_reader_choices import (FAIL, FLAG, READER, TEXT, access, after, branches, digest, expired, fn,
                                  loop, pin, review, run, select, setup, verdict)
from check_refactor import ROOT
from check_virt_file import ARG, ERROR, OPEN, options, pack, some
from test_channels import choose, match
from test_files import entry


INPUTS = tuple(product(range(2), repeat=2))


def shared(mode, order, pair, variant):
    params = [("old", READER), ("current", READER), ("a", "boolean"), ("b", "boolean")]
    tests = ("a", {"inverse": "not a", "independent": "b"}.get(variant, "a"))
    before, between = [], []
    if variant in ("alias", "changed", "restored"):
        before = ["var button type:boolean value:a", "const savedButton value:button"]
        between = ["set target:button value:b"]
        if variant == "restored":
            between.append("set target:button value:savedButton")
        tests = "button", "savedButton" if variant == "alias" else "button"
    elif variant == "repeated":
        # Identically written calls with different inputs are distinct decisions.
        before = ["var button type:boolean value:a"]
        between = ["set target:button value:b"]
        tests = ("echo0(v:button)",) * 2
    elif variant == "nochange":
        # No new alternatives are created. Never relabel the previous join as b.
        between = [select("b", [("count", 0)], [("count", 0)])]
        tests = "a", "b"
    steps = setup(order, pair, "old", "current", tests=tests)
    steps[-1:-1] = between
    helper = fn(1, "pick", params, TEXT, before + steps + access(mode))
    if variant == "repeated":
        helper += fn(6, "echo0", [("v", "boolean")], "boolean", ["return v"])
    call = "return pick(old:r,current:fresh,a:isA(v:left),b:isA(v:right))"
    second = branches("file.byte_at(other,1)", FAIL, ("성공(right)", [call]))
    first = branches("file.byte_at(other,0)", FAIL, ("성공(left)", [second]))
    return helper, FLAG + after([first])


def matrix():
    for mode, pair in (("swap", (1, 2)), ("list", (1, 2)), ("array", (0, 1))):
        for counts in (pair, pair[::-1]):
            for variant in ("same", "inverse", "independent"):
                yield mode, "tickets", counts, variant
    for variant in ("alias", "changed", "restored", "repeated", "nochange"):
        yield "list", "tickets", (1, 2), variant
    for variant in ("same", "inverse"):
        yield "array", "numbers", (1, 0), variant


def evidence(report, expected):
    assert verdict(report) == expected, (expected, report)
    assert not report.get("unexpandedLoops") and not report.get("unexpandedCalls")
    return [(hit["use"]["id"], [move["site"]["id"] for move in hit["transfers"]])
            for hit in report["findings"] + report["conditional"]]


def check_decisions(exe, base, previous, root):
    counts = Counter()
    for mode, order, pair, variant in matrix():
        key = f"{mode}-{order}-{pair[0]}-{variant}"
        work = root / key
        work.mkdir()
        helper, app = shared(mode, order, pair, variant)
        source, image, data = (work / name for name in ("both.omni", "both.obc", "input.dat"))
        source.write_bytes(pin(helper + app, key, 1, True).encode())
        run(exe, "build", source, image)
        original = digest(image)
        answers = {}
        for a, b in INPUTS:
            independent = variant in ("independent", "changed", "repeated", "nochange")
            second = b if independent else 1-a if variant == "inverse" else a
            ticket, number = (a, second) if order == "tickets" else (second, a)
            stale = expired(mode, ticket, pair[number])
            state = "expired" if stale else "read"
            answers[a, b] = state
            data.write_bytes(bytes((65+a, 65+b)))
            answer = run(exe, "run", image, "--read-file", data)
            assert answer == f'성공(성공("{state}"))', (key, a, b, answer)
        assert digest(image) == original
        outcomes = set(answers.values())
        expected = "conditional" if len(outcomes) == 2 else "definite" if "expired" in outcomes else "clear"
        counts[expected] += 1
        report = review(exe, "review-readers", source, "4")
        proof = evidence(report, expected)
        if previous:
            assert verdict(review(previous, "review-readers", source, "4")) == "conditional"
            prior = work / "prior.obc"
            run(previous, "build", source, prior)
            assert image.read_bytes() == prior.read_bytes()
        if base:
            assert evidence(review(base / "seed.exe", "review-readers", source, "4"), expected) == proof
        if pair[0] < pair[1] and variant in ("same", "inverse", "independent", "changed"):
            client, lock, lib = locked(exe, work, key, helper, app)
            focus = fixed_id(key + "/1/4")
            result = review(exe, "review-readers-linked", focus, lock, client, lib)
            assert evidence(result, expected) == proof
            linked = work / "linked.obc"
            run(exe, "build", client, linked, "--lock", lock, "--library", lib)
            for (a, b), state in answers.items():
                data.write_bytes(bytes((65+a, 65+b)))
                assert run(exe, "run", linked, "--read-file", data) == f'성공(성공("{state}"))'
    return counts


def interrupted(mode):
    steps = setup("tickets", (1, 2), "r", "other", tests=("a", "not a" if mode == "live" else "a"))
    take = steps.pop()
    if mode == "reset":
        steps += ["set target:first value:other", "set target:second value:other"]
    read = [take, "const current value:fresh", *access("list")]
    move = branches("file.move_read(r,dst)", FAIL, ("성공(fresh)", read))
    choices = ["const a value:isA(v:byte0)", *steps, move]
    get = branches("file.byte_at(other,0)", FAIL, ("성공(byte0)", choices))
    return parent(FLAG, branches("file.open_read(src)", FAIL, ("성공(other)", [get])))


def intervening_transfer(exe, work):
    # The old branch fixes the chosen identity, never its lifetime.
    # Replacing both readers between the tests must also take effect.
    for mode in ("stale", "live", "reset"):
        src = work / f"transfer-{mode}.omni"
        src.write_bytes(pin(interrupted(mode), mode, 1, True).encode())
        image = src.with_suffix(".obc")
        run(exe, "build", src, image)
        report = review(exe, "review-readers", src, "4")
        evidence(report, "definite" if mode == "stale" else "clear")
        if mode == "stale":
            hit, = report["findings"]
            assert len(hit["transfers"]) == 1 and hit["operation"] == "file.byte_at"
        data = work / "transfer.dat"
        for byte in (b"A", b"B"):
            data.write_bytes(byte)
            expected = "expired" if mode == "stale" else "read"
            assert run(exe, "run", image, "--read-file", data) == f'성공(성공("{expected}"))'


def portable(mode="same", member=False, passed=False, read="byte"):
    # In the default case two scopes open the same file. Only the
    # parent's grant survives the end of the independent child scope.
    child = fn(1, "open0", [("src", "file.source"), ("borrowed", READER)], "result<file.reader,file.error>",
               ["return ok(borrowed)" if passed else "return file.open_read(src)"])
    params = [("firstIn", READER), ("secondIn", READER), ("a", "boolean"), ("b", "boolean")]
    control = {"same": "a", "inverse": "not a", "independent": "b"}[mode]
    take = select(control, [("count", 1)], [("count", 2)])
    if read == "byte":
        yes = some("received", "return ok(item)")
        op = "file.byte_at(first,0)"
    else:
        yes = some("received", "return ok(file.chunk_length(item))")
        op = "file.read_chunk(first,0)"
    checked = match(op, [choose('file.error_code(e) = "expired"', "return ok(-1)", "return ok(-30)")], [yes], "received")
    pick = fn(2, "pick", params, "result<integer,text>", [
        "var first type:file.reader value:firstIn", "var second type:file.reader value:secondIn",
        "var count type:integer value:0", take,
        loop("times count:count", "const saved value:first", "set target:first value:second", "set target:second value:saved"),
        checked])
    setup0 = ["var first type:file.reader value:returned", "var second type:file.reader value:current",
              select("a", [("first", "returned"), ("second", "current")], [("first", "current"), ("second", "returned")]),
              "return pick(a:a,b:b,secondIn:second,firstIn:first)"]
    receive = match("task.wait(job)", ['return err("wait")'], setup0, "returned", "waitFailure")
    launch = "task.start" if member else "task.scope"
    opening = match(f"{launch}(open0(src:inputFile,borrowed:current))", ['return err("start")'], [receive], "job", "startFailure")
    second = match("file.byte_at(current,1)", ['return err("read")'],
                   ["const b value:isA(v:right)", opening], "right", "rightError")
    buttons = match("file.byte_at(current,0)", ['return err("read")'],
                    ["const a value:isA(v:left)", second], "left", "leftError")
    body = fn(4, "body", ARG, "result<integer,text>", [match(OPEN, ERROR, [buttons], "current")])
    return child + pick + FLAG + body + entry("integer", "text")


def reuse():
    # Keep the very first ticket across more launches than physical slots.
    # A later owner of a recycled slot cannot revive the old ticket.
    child = fn(1, "open0", ARG, "result<file.reader,file.error>", ["return " + OPEN])
    start = "task.scope(open0(inputFile:inputFile))"
    failure = ['return err("refused")']
    retry = match(start, failure, [match("task.wait(nextJob)", failure,
                  ["const kept value:result0"], "result0", "stop0")], "nextJob", "deny0")
    reject = match("file.byte_at(stale,0)", [choose('file.error_code(e) = "expired"',
                   "return ok(-1)", "return ok(-2)")], ["return ok(-3)"])
    wait = match("task.wait(job)", failure, [loop("times count:20", retry), reject], "stale", "why")
    body = fn(4, "body", ARG, "result<integer,text>", [match(start, failure, [wait], "job", "failure0")])
    return child + body + entry("integer", "text")


def variants():
    for mode in ("same", "inverse", "independent"):
        yield mode, portable(mode), {"same": "clear", "inverse": "definite", "independent": "conditional"}[mode]
    yield "borrowed", portable("inverse", passed=True), "clear"
    yield "member", portable("inverse", member=True), "clear"
    yield "chunk", portable("same", read="chunk"), "clear"
    yield "expired-chunk", portable("inverse", read="chunk"), "definite"
    yield "reused", reuse(), "definite"


def expected_value(name, a, b):
    if name in ("inverse", "expired-chunk", "reused") or (name == "independent" and a != b):
        return -1
    return 2 if name == "chunk" else 65+a


def check_targets(exe, previous, work, qemu):
    inputs = {}
    for a, b in INPUTS:
        raw = work / f"in{a}{b}.dat"
        raw.write_bytes(bytes((65+a, 65+b)))
        mem, disk = raw.with_suffix(".bin"), raw.with_suffix(".raw")
        assert pack(raw, mem) == pack_disk(raw, disk) == 2
        inputs[a, b] = raw, {FILE: options(mem), DISK: (*ICOUNT, *device(disk.name))}
    boots = 0
    for name, body, level in variants():
        src = work / f"{name}.omni"
        src.write_bytes(pin(body, name, 1, True).encode())
        obc, doc = src.with_suffix(".obc"), src.with_suffix(".ons")
        run(exe, "pack", doc, src)
        run(exe, "build", doc, obc)
        report = review(exe, "review-readers", doc, fixed_id(name + "/1/9"))
        evidence(report, level)
        if level != "clear":
            hit, = report["findings"] + report["conditional"]
            assert not hit["transfers"] and hit["scopeExits"]
            if name != "reused":
                assert hit["use"]["id"] == fixed_id(name + "/1/2-11")
                assert hit["scopeExits"][0]["site"]["id"] == fixed_id(name + "/1/4-3-2-1-2-2-2-2")
        if previous:
            preview(previous, doc, TARGET, FILE, "main", TRACE, error="E_VIRT_CHANNEL")
        for a, b in INPUTS:
            value = expected_value(name, a, b)
            assert run(exe, "run", obc, "--read-file", inputs[a, b][0]) == f"성공(성공({value}))"
        for target in (FILE, DISK):
            flags = (TARGET, target, "main", TRACE)
            info = preview(exe, doc, *flags)
            image = work / f"{name}{target}.elf"
            run(exe, "build", doc, image, *flags)
            assert digest(image) == info["sha256"]
            if qemu:
                for a, b in INPUTS if name in ("same", "inverse", "independent") else [(1, 0)]:
                    actual, _ = guest(qemu, image, inputs[a, b][1][target])
                    assert actual == ok(8, expected_value(name, a, b)), (name, target, a, b, actual)
                    boots += 1
                assert digest(image) == info["sha256"]

    # A real program returning a failure, without using a numeric sentinel.
    src = ROOT / "examples/files/구역만료.omni"
    for target in (FILE, DISK):
        flags = (TARGET, target, "주함수", TRACE)
        image = work / f"scope{target}.elf"
        info = json.loads(run(exe, "build", src, image, *flags, "--stats"))
        assert preview(exe, src, *flags)["sha256"] == digest(image)
        assert run(exe, "run", src, "--read-file", inputs[0, 0][0]) == '실패("expired")'
        symbol, = [s["symbol"] for s in info["channels"]["literals"] if s["text"] == "expired"]
        if qemu:
            result, _ = guest(qemu, image, inputs[0, 0][1][target])
            assert result == f"FAIL 0d TEXT {symbol:016x}", result
            boots += 1
    return boots


def reject_exports(exe, work):
    # A waiter's private grant must never be printed as a root result,
    # even when outer success wrappers hide the reader.
    cases = []
    for typ, expr in [(READER, OPEN), ("file.receiver", "file.receive_here()")]:
        reply = f"result<{typ},file.error>"
        direct = fn(1, "main", ARG, reply, ["return " + expr])
        nested = fn(1, "body", ARG, reply, ["return " + expr]) + entry(typ, "file.error")
        cases.extend([(typ + "-direct", direct, "1-2"), (typ + "-nested", nested, "9-2")])
        for wrap, value in [("list", "[q,q]"), ("option", "[q,q][1]")]:
            body = fn(1, "main", ARG, f"result<{wrap}<{typ}>,file.error>",
                      [f"const q value:propagate({expr})", f"return ok({value})"])
            cases.append((typ + "-" + wrap, body, "1-2"))
    for name, body, path in cases:
        src = work / f"reject-{name}.omni"
        src.write_bytes(pin(body, name, 1, True).encode())
        for target in (FILE, DISK):
            flags = (TARGET, target, "main", TRACE)
            fault = preview(exe, src, *flags, error="E_VIRT_FILE")["error"]
            assert fault["id"] == fixed_id(name + "/1/" + path)
            out = work / f"reject-{name}{target}.elf"
            run(exe, "build", src, out, *flags, error="E_VIRT_FILE")
            assert not out.exists()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--base", type=Path)
    parser.add_argument("--previous", type=Path, help="optional runner from 33d3e9b")
    parser.add_argument("--qemu", type=Path)
    args = parser.parse_args()
    exe = args.exe.resolve()
    previous = args.previous.resolve() if args.previous else None
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        counts = check_decisions(exe, args.base, previous, work)
        assert counts == {"definite": 9, "conditional": 9, "clear": 7}, counts
        intervening_transfer(exe, work)
        reject_exports(exe, work)
        boots = check_targets(exe, previous, work, args.qemu)
        assert boots == (36 if args.qemu else 0)
        print("같은 조건과 읽기표 · 25개 원문, 입력 100건, 확정 9·조건부 9·경고 없음 7, 중간 인계 6건,",
              f"기기 부팅 {boots}회" if args.qemu else "기기 미실행")


if __name__ == "__main__":
    main()
