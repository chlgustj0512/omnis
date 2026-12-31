"""Check absence as a delivered message, independently of readiness and closing."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_common_semantics import (DISK, FILE, ICOUNT, TARGET, TRACE, device, fn, forms,
                                    guest, match, options, pack, pack_disk, preview, run, some)
from check_fold_refactor import reject
from check_refactor import Suite, refactor
from check_task_states import FLAGS, compile_task, state
from check_virt_channels import ok
from check_virt_file import ERROR, with_reader
from check_virt_tasks import machine
from source_fixture import pin
from test_channel_records import DECL
from test_channels import EXAMPLE as PLAIN, call, check_trace, choose
from test_file_chunks import EXAMPLE as ENVELOPE, checksum

LIGHT = Path(__file__).resolve().parents[1] / "examples/rv64/선택연결.omni"
SAMPLES = LIGHT.with_name("배열전달.omni")
BYTE = "option<unsigned<8>>"
WIDE = "1 record Pair\n1-1 field lo type:unsigned<64>\n1-2 field hi type:unsigned<64>\n"
OPEN = "const rx value:propagate(channel.open<{}>())"
ARM = "const ready value:propagate(channel.arm(rx))"
SEND = "const sent value:propagate(channel.send(channel.sender(rx),{}))"
READ = "const got value:propagate(channel.receive(rx))"
RET = "result<integer,channel.error>"
BIG = "18446744073709551615"


def slot(value, answer, kind=BYTE, prefix="", before=(), after=()):
    return prefix + fn(2, "main", [], RET, [
        OPEN.format(kind), ARM, *before, SEND.format(value), *after, READ, answer])


def verify(expr):
    return choose(expr, "return ok(1)", "return ok(-1)")


def recover():
    # A pending none fills the slot. It is delivered exactly once after close.
    empty = match("channel.recover(rx)", [verify('channel.error_code(e) = "empty"')], ["return ok(-3)"])
    return fn(1, "main", [], RET, [
        OPEN.format(BYTE), ARM, SEND.format("none"),
        match("channel.arm(rx)", [
            choose('channel.error_code(reason) = "slot_full"', "const full value:true", "return ok(-4)")],
            ["return ok(-5)"], "extra", "reason"),
        "const closed0 value:propagate(channel.close(rx))",
        "const saved value:propagate(channel.recover(rx))",
        some("saved", "return ok(-2)", none=empty.replace("@", "@-1-1"))])


def cancel(after, kind=BYTE, message="none", recovered=None):
    # Admission by the receiver's permit orders cancellation after send.
    # In the other case, the sender parks until it is cancelled.
    rx = f"channel.receive_end<{kind}>"
    tx = f"channel.send_end<{kind}>"
    if after:
        worker = fn(1, "reader", [("rx", rx)], "result<boolean,channel.error>", [
            ARM, "loop mode:times count:500\n@-1 const tick value:0", "return ok(true)"])
        work = ["const h value:propagate(task.start(reader(rx:rx)))",
                match(f"channel.send(channel.sender(rx),{message})", ["return ok(-2)"], [
                    "const stop value:task.cancel(h)",
                    match("channel.recover(rx)", ["return ok(-3)"], [
                        recovered or some("v", "return ok(-4)", none="return ok(1)")])], "sent", "refused")]
    else:
        worker = fn(1, "writer", [("tx", tx)], "result<boolean,channel.error>", [f"return channel.send(tx,{message})"])
        work = ["const h value:propagate(task.start(writer(tx:channel.sender(rx))))",
                "loop mode:times count:20\n@-1 const tick value:0", "const stop value:task.cancel(h)",
                match("channel.receive(rx)", [verify('channel.error_code(e) = "peer_cancelled"')], ["return ok(-2)"])]
    return worker + fn(2, "control", [("rx", rx)], "result<integer,task.start_error>", work) + fn(
        3, "main", [], "result<result<integer,task.start_error>,channel.error>", [
            OPEN.format(kind), "return ok(control(rx:rx))"])


def repeat():
    # More opens than physical slots. Reuse both a slot and an endpoint index.
    second = some("b", "return ok(-1)", none="set target:n value:n+1")
    first = some("got", choose("item = unsigned<8>.of(0)", "const fine value:true", "return ok(-2)"))
    steps = [OPEN.format(BYTE), ARM, SEND.format("some(unsigned<8>.of(0))"), READ, first,
             "const allowed value:propagate(channel.arm(rx))",
             "const sent2 value:propagate(channel.send(channel.sender(rx),none))",
             "const b value:propagate(channel.receive(rx))", second, "const done0 value:propagate(channel.close(rx))"]
    body = "".join(f"\n@-{n} " + stmt.replace("@", f"@-{n}") for n, stmt in enumerate(steps, 1))
    return fn(1, "main", [], RET, [
        "var n type:integer value:0", "loop mode:times count:130" + body, "return ok(n)"])


def wide(mode):
    # Have the sender park first. Both words and the option tag must survive a retry.
    kind = "option<Pair>"
    child = fn(2, "child", [("tx", f"channel.send_end<{kind}>")], "result<boolean,channel.error>", [
        f"return channel.send(tx,some(Pair(lo:9,hi:{BIG})))"])
    verify_pair = verify(f"(item.hi = unsigned<64>.of({BIG})) 그리고 (item.lo = unsigned<64>.of(9))")
    return WIDE + child + fn(3, "main", [], RET, [
        f"const rx value:propagate(channel.{mode}<{kind}>())",
        match("task.start(child(tx:channel.sender(rx)))", ["return ok(-2)"], [
            "loop mode:times count:128\n@-1 const tick value:0", READ, some("got", verify_pair)])])


def cases():
    yield "none", slot("none", some("got", "return ok(-2)", none="return ok(1)")), 1, 13
    yield "zero", slot("some(unsigned<8>.of(0))", some("got", verify("integer.widen(item) = 0"))), 1, 13
    yield "allbits", slot(f"some(unsigned<64>.of({BIG}))", some("got", verify(
        f"item = unsigned<64>.of({BIG})")), "option<unsigned<64>>"), 1, 13
    yield "nested", slot("some(none)", some("got", some("item", "return ok(-1)", "bit0", "return ok(1)")),
                         "option<option<boolean>>"), 1, 13
    yield "inline", slot("list.at(xs,1)", some("got", verify("item = false")), "option<boolean>",
                         before=["const xs value:[false,true]"]), 1, 13
    yield "record", slot("some(Packet(byte0:37,spare:some(unsigned<8>.of(0))))",
                         some("got", some("item.spare", verify(
                             "(integer.widen(item.byte0) = 37) 그리고 (integer.widen(z) = 0)"), "z")),
                         "option<Packet>", DECL), 1, 14
    yield "mixed", slot("none", some("got", "return ok(-1)", none="return ok(1)"), after=[
        "const other value:propagate(channel.open<boolean>())", "const ready2 value:propagate(channel.arm(other))",
        "const sent2 value:propagate(channel.send(channel.sender(other),true))",
        "const plain value:propagate(channel.receive(other))",
        choose("plain", "const fine value:true", "return ok(-5)")]), 1, 13
    yield "recover", recover(), 1, 13
    yield "repeat", repeat(), 130, 13
    for after in False, True:
        yield "cancel-" + str(int(after)), cancel(after), 1, 13
        pair = "array<unsigned<32>,2>"
        # The top lane must survive cancellation, including its high bit.
        yield "cancel-array-" + str(int(after)), cancel(
            after, f"option<{pair}>", f"some({pair}.of(19,4294967295))",
            some("v", "return ok(integer.widen(array.get(item,1)))")), 4294967295 if after else 1, 17
    for mode in "open", "direct":
        yield "wide-" + mode, wide(mode), 1, 14


def retained():
    # Indexing an ephemeral collection can store the record inline.
    # The saved receive result must remain its only live storage root.
    item = "Packet(byte0:37,spare:some(unsigned<8>.of(0)))"
    return DECL + fn(2, "main", [], RET, [
        OPEN.format("option<Packet>"), ARM, SEND.format(f"list.at([{item}],1)"),
        "const saved value:channel.receive(rx)",
        "loop mode:times count:32\n@-1 const copy0 value:[Packet(byte0:45,spare:none)]",
        "const got value:propagate(saved)",
        some("got", some("item.spare", verify(
            "(integer.widen(item.byte0) = 37) 그리고 (integer.widen(z) = 0)"), "z"))])


def exclusions(exe, work):
    # Test both the type parser and actual open. Even inactive payloads
    # must have bounded size and never confer an access right.
    path = work / "rejected.omni"
    for leaf in ("integer", "text", "file.reader", "list<boolean>", "channel.send_end<boolean>",
                 "task<boolean,text>", "result<boolean,text>", "array<file.reader,0>",
                 "array<option<text>,4>", "array<channel.send_end<boolean>,2>"):
        kind = f"option<option<{leaf}>>"
        for source in (slot("none", "return ok(1)", kind),
                       fn(1, "bad", [("rx", f"channel.receive_end<{kind}>")], "integer", ["return 0"])):
            path.write_text(source, encoding="utf8")
            run(exe, "run", path, error="E_CHANNEL_TYPE")
    for leaf in ("option<Hidden>", "file.reader", "text", "array<Hidden,0>", "array<file.reader,1>"):
        decl = f"1 record Hidden\n1-1 field value0 type:{leaf}\n"
        path.write_text(slot("none", "return ok(1)", "option<Hidden>", decl), encoding="utf8")
        run(exe, "run", path, error="E_CHANNEL_TYPE")
    path.write_text(slot("some(true)", "return ok(1)"), encoding="utf8")
    run(exe, "run", path, error="E_TYPE")

    def large(last):
        decl = "1 record Large\n" + "".join(
            f"1-{i} field p{i} type:unsigned<{64 if i < 16 else last}>\n" for i in range(1, 17))
        return slot("none", some("got", "return ok(-1)", none="return ok(1)"), "option<Large>", decl)

    _, doc, _ = forms(exe, work, "fits", large(63))
    compile_task(exe, doc)
    _, doc, code = forms(exe, work, "overflow", large(64))
    assert run(exe, "run", code) == "성공(1)"
    preview(exe, doc, *FLAGS, error="E_VIRT_RECORD_WIDTH")
    image = doc.with_suffix(".elf")
    run(exe, "build", doc, image, *FLAGS, error="E_VIRT_RECORD_WIDTH")
    assert not image.exists()


def trace_rows(exe, code, *args):
    rows = [json.loads(row) for row in call(exe, "trace-tasks", code, *args).splitlines()]
    check_trace(rows)
    return rows


def budget(exe, paths, expected, required, refused="실패(no_space)"):
    for path in paths:
        assert run(exe, "run", path, "--channel-bytes", required) == expected
        if required:
            rows = trace_rows(exe, path, "--channel-bytes", str(required - 1))
            assert rows[0] == dict(event="slot-refused", actor=0, slotLimitBytes=required - 1,
                                   accountedSlotBytes=0, requiredSlotBytes=required)
            assert rows[-1]["value"] == refused


def in_flight():
    # The sender creates the only copy inside send, closes the channel
    # and forces collection before the receiving task gets another turn.
    kind = "array<unsigned<8>,4>"
    sender = fn(1, "publish", [("tx", f"channel.send_end<{kind}>")], "result<boolean,channel.error>", [
        f"const sent value:propagate(channel.send(tx,{kind}.of(21,34,55,89)))",
        "const closed value:propagate(channel.close(tx))",
        "loop mode:times count:500\n@-1 const unused value:[57,43]", "return ok(closed)"])
    rx = [("rx", f"channel.receive_end<{kind}>")]
    read = fn(2, "drain", rx, RET, [
        READ, match("channel.recover(rx)", [
            choose('channel.error_code(e) = "empty"', "return ok(integer.widen(array.get(got,2)))",
                   "return ok(-1)")], ["return ok(-2)"])])
    drive = fn(3, "drive", rx, f"result<{RET},task.start_error>", [
        "const h value:propagate(task.start(publish(tx:channel.sender(rx))))",
        "return ok(drain(rx:rx))"])
    return sender + read + drive + fn(4, "main", [],
        f"result<result<{RET},task.start_error>,channel.error>", [
            f"const rx value:propagate(channel.direct<{kind}>())", "return ok(drive(rx:rx))"])


def array_slots(exe, work, stress, qemu):
    # A converted list can share a growing buffer or tree. Keep only its
    # visible prefix, even through a record and an inline option.
    def fill(n):
        return ["var xs type:list<unsigned<8>> value:[]",
                f"loop mode:times count:{n}\n@-1 set target:xs value:list.append(xs,unsigned<8>.of(37))"]

    for n in (3, 1025):
        item = f"array<unsigned<8>,{n}>"
        program = slot(f"Pad(data:{item}.from_list(xs))",
                       some("got.data", f"return ok(integer.widen(array.get(item,{n-1})))"), "Pad",
                       f"1 record Pad\n1-1 field data type:option<{item}>\n", fill(n),
                       ["set target:xs value:list.append(xs,unsigned<8>.of(99))"])
        paths = forms(exe, work, f"pad{n}", program)
        # Slot, one-field record, optional box, flat array. The declared
        # maximum covers ordinary Value cells even when storage is packed.
        budget(exe, paths, "성공(37)", 88 + (48+8+88) + (48+88) + (48+8+n*88))
        assert run(exe, "--run-memory", "8KiB", "run", paths[2]) == "성공(37)"
        if stress:
            assert run(stress, "run", paths[2]) == "성공(37)"

    _, _, code = forms(exe, work, "in-flight", in_flight())
    opts = ("--channel-bytes", "0", "--task-quantum", "16000000")
    rows = trace_rows(exe, code, *opts)
    assert [r["event"] for r in rows if r["event"].startswith("channel-")] == [
        "channel-open-direct", "channel-wait-receive", "channel-handoff", "channel-read", "channel-close"]
    assert rows[-1]["turns"] == 3 and rows[-1]["value"] == "성공(성공(성공(55)))"
    for tool in (exe, stress) if stress else (exe,):
        audit = json.loads(run(tool, "--run-memory", "8KiB", "audit-tasks", code, "--usage", "main", *opts))
        assert audit["turns"] == 3 and audit["value"] == rows[-1]["value"]
        assert audit["outcomes"]["done"] == 1 and audit["usage"]["collections"] > 0

    # Fail while preparing the message. The same permit still accepts none.
    item = "array<unsigned<8>,4097>"
    retry = match(f"channel.send(channel.sender(rx),{item}.from_list(xs))", [
        choose('channel.error_code(e) = "no_space"', "const refused value:true", "return ok(-1)"),
        SEND.format("none"), READ, some("got", "return ok(-2)", none="return ok(7)")], ["return ok(19)"])
    _, _, code = forms(exe, work, "retry", fn(1, "main", [], RET, [
        OPEN.format(f"option<{item}>"), ARM, *fill(4097), retry]))
    assert run(exe, "--run-memory", "12KiB", "run", code) == "성공(7)"
    assert run(exe, "--run-memory", "16KiB", "run", code) == "성공(19)"

    for name, item, expected in [
        ("empty", "array<boolean,0>", "성공(1)"),
        ("overflow", "array<unsigned<8>,9>", "성공(1)"),
        ("huge", "array<array<unsigned<8>,1048576>,1048576>", "실패(no_space)"),
    ]:
        program = slot("none", some("got", "return ok(-1)", none="return ok(1)"), f"option<{item}>")
        _, doc, code = forms(exe, work, "array-" + name, program)
        assert run(exe, "run", code) == expected
        site = preview(exe, doc, *FLAGS, error="E_VIRT_CHANNEL")["error"]
        assert site["id"] and site["path"] == "1-2"
        image = doc.with_suffix(".elf")
        run(exe, "build", doc, image, *FLAGS, error="E_VIRT_CHANNEL")
        assert not image.exists()

    # Count the statements and expressions, including the last loop
    # test. The four lanes are already immutable on both targets.
    array = "array<unsigned<8>,4>"
    for n in (999966, 999967):
        program = slot(array + ".of(10,20,30,40)", "return ok(integer.widen(array.get(got,2)))",
                       array, before=[f"loop mode:times count:{n}"])
        paths = forms(exe, work, f"array-limit{n}", program)
        within = n + 34 <= 1_000_000
        for path in paths:
            if within:
                assert run(exe, "run", path) == "성공(30)"
            else:
                run(exe, "run", path, error="E_RESOURCE")
        image, _ = compile_task(exe, paths[1])
        if qemu:
            answer, _ = guest(qemu, image, ICOUNT, status=0 if within else 6)
            if within:
                assert answer == ok(8, 30)
            else:
                assert answer.startswith("ERR 05 ")
    return 2 if qemu else 0


def chunks(exe, work, qemu):
    # Use the inline option produced by real I/O, at the next block boundary.
    kind = "option<file.chunk>"
    read = some("file.chunk_at(c,0)", "return ok(item)", none="return ok(-20)")
    relay = fn(1, "relay", [("part", kind)], RET, [
        OPEN.format(kind), ARM, SEND.format("part"), READ, some("got", read, "c")])
    check = match("relay(part:v)", ["return err(channel.error_code(ce))"], ["return ok(b)"], "b", "ce")
    paths = forms(exe, work, "chunks", relay + with_reader([match("file.read_chunk(r,4096)", ERROR, [check])]))
    assert paths[2].read_bytes()[8] == 15
    images = {}
    for target in FILE, DISK:
        images[target], _ = compile_task(exe, paths[1], (TARGET, target, "main", TRACE), work / (target + ".elf"))
    raw = work / "sample.dat"
    boots = 0
    for i, (data, want) in enumerate([(b"", -10), (b"x"*4096, -10), (b"x"*4096+b"\0", 0), (b"x"*4096+b"\xff", 255)]):
        raw.write_bytes(data)
        for path in paths:
            assert run(exe, "run", path, "--read-file", raw) == f"성공(성공({want}))"
        if qemu:
            for target, image in images.items():
                blob = work / f"chunk{target}-{i}.bin"
                assert (pack if target == FILE else pack_disk)(raw, blob) == len(data)
                opts = options(blob) if target == FILE else (*ICOUNT, *device(blob.name))
                answer, _ = guest(qemu, image, opts)
                assert answer == ok(8, want), (target, i, answer)
                boots += 1
    return boots


def counters(rows):
    line, = (s for s in rows if s.startswith("OMNIS CHANNEL "))
    return tuple(int(x, 16) for x in line.split()[2:])


def editing(exe, work, qemu, direct):
    # Keep IDs and the final sum. Turning the missing sample into a
    # measured 75 must nevertheless invalidate the refactoring.
    mode = "direct" if direct else "open"
    source = LIGHT.read_text(encoding="utf8")
    if not direct:
        source = source.replace("연결.직접열기<", "연결.열기<")
    src = work / f"reading-{mode}.omni"
    original = pin(source, mode, 0, True).encode()
    src.write_bytes(original)
    bad = pin(source.replace("송신,없음", "송신,있음(무부호정수<8>.만들기(75))"), mode, 0, True).encode()
    wrong = work / f"wrong-{mode}.omni"
    wrong.write_bytes(bad)
    assert bad != original and run(exe, "run", wrong) == "성공(75)"
    suite = Suite(work, exe)
    params = [src, "extract", "두번의밝기합", "둘째밝기", "두번째", "--task-case", "주함수"]

    class Wrong(refactor.Project):
        def build(self, directory, image, app, lock):
            if directory == self.after:
                (directory / app).write_bytes(bad)
            super().build(directory, image, app, lock)

    reject(suite, Wrong, params, "E_TASK_CHANGE", "messagesSha256")
    dest, saved = suite.edit("split-" + mode, *params)
    assert src.read_bytes() == original
    assert [r["quantum"] for r in saved["results"]] == [32, 1]
    for r in saved["results"]:
        assert r["value"] == "성공(75)" and r["tasks"]["sent"] == r["tasks"]["delivered"] == 2
    doc = work / f"split-{mode}.ons"
    run(exe, "pack", doc, dest / src.name)
    image, _ = compile_task(exe, doc, (TARGET, "--task", "주함수", TRACE))
    if not qemu:
        return 0
    actual, trace = guest(qemu, image, ICOUNT)
    assert actual == ok(8, 75) and counters(trace)[2:5] == ((0, 2, 2) if direct else (2, 0, 2))
    return 1


def compare_envelope(exe, previous, work):
    # Two inputs of the same file example, generated only for comparison.
    # Keep the original example in the repository and never edit a build input.
    original = ENVELOPE.read_text(encoding="utf8")
    _, body = original.split("\n\n", 1)
    simple = (body.replace("파일봉투(내용:다음)", "다음").replace("봉투.내용", "봉투")
              .replace("파일봉투", "선택<파일.바이트조각>"))
    raw = work / "data.dat"
    data = bytes(range(256)) * 16 + b"\x01"
    raw.write_bytes(data)
    want = f"성공(성공({checksum(data)}))"
    for label, tool, program in (("이전", previous, original), ("기존", exe, original), ("선택", exe, simple)):
        folder = work / label
        folder.mkdir()
        paths = forms(tool, folder, "message", program)
        image, info = compile_task(tool, paths[1], (TARGET, FILE, "주함수", TRACE))
        rows = trace_rows(tool, paths[2], "--read-file", raw)
        assert rows[-1]["value"] == want
        charge, = (r["reservedSlotBytes"] for r in rows if r["event"] == "channel-open")
        body_bytes = sum(r["end"] - r["start"] for r in info["ranges"] if r["kind"] == "statement")
        print(label, "조각 전달 · 보관 예산", charge, "일반 실행 파일", paths[2].stat().st_size,
              "기기 문장", body_bytes, "기기 전체", image.stat().st_size, "연결 표", info["channels"]["bytes"])
        if label == "이전":
            before = paths[2].read_bytes(), image.read_bytes()
        elif label == "기존":
            assert before == (paths[2].read_bytes(), image.read_bytes())


def compare(exe, previous, work):
    for direct in False, True:
        src = PLAIN.read_text(encoding="utf8")
        if direct:
            src = src.replace("연결.열기<", "연결.직접열기<")
        _, doc, code = forms(exe, work, f"legacy{int(direct)}", src)
        for path, flags in [(code, ()), (doc.with_suffix(".elf"), (TARGET, "--task", "주함수", TRACE))]:
            if flags:
                run(exe, "build", doc, path, *flags)
            old = path.with_suffix(".old" + path.suffix)
            run(previous, "build", doc, old, *flags)
            assert old.read_bytes() == path.read_bytes(), path
    print("일반 연결 두 방식의 실행 파일 네 개 직전판 일치")


def language_views(exe, doc):
    for language in ("ko", "en", "both"):
        view = doc.with_suffix(f".{language}.omni")
        repacked = view.with_suffix(".ons")
        run(exe, "unpack", doc, view, "--lang", language, "--compact")
        run(exe, "pack", repacked, view)
        assert repacked.read_bytes() == doc.read_bytes(), (doc, language)


def suite(exe, work, qemu, previous, stress):
    if previous:
        compare(exe, previous, work)
        compare_envelope(exe, previous, work)
    exclusions(exe, work)
    boots = array_slots(exe, work, stress, qemu)
    paths = forms(exe, work, "retained", retained())
    for path in paths:
        assert run(exe, "run", path) == "성공(1)"
    if stress:
        assert run(stress, "run", paths[2]) == "성공(1)"
    sizes = {}
    count = 0
    for name, program, value, version in cases():
        expected = f"성공(성공({value}))" if name.startswith("cancel-") else f"성공({value})"
        paths = forms(exe, work, name, program)
        source, doc, code = paths
        if name in ('nested', 'wide-direct'):
            language_views(exe, doc)
        if previous:
            run(previous, "run", source, error="E_CHANNEL_TYPE")
            run(previous, "run", code, error="E_OBC")
        for path in paths:
            assert run(exe, "run", path) == expected, (name, path)
        if stress:
            assert run(stress, "run", code) == expected
        assert code.read_bytes()[8] == version
        if name == "record":
            why = json.loads(run(exe, "profile", code, "--why"))
            scope = why["reasons"]["scope"]
            assert (why["scope"], scope["itemFamily"], scope["payloadFamily"]) == (6, "option", "record")
            bad = work / "downgraded.obc"
            raw = bytearray(code.read_bytes())
            raw[8] = 13
            bad.write_bytes(raw)
            run(exe, "run", bad, error="E_OBC")
        rows = trace_rows(exe, code)
        assert rows[-1]["value"] == expected
        sizes[name] = next(r["reservedSlotBytes"] for r in rows if r["event"].startswith("channel-open"))
        if name in ("none", "zero", "nested", "record", "wide-open", "wide-direct"):
            budget(exe, paths, expected, sizes[name])
        if name.startswith("wide-"):
            assert any(r["event"] == "channel-wait-send" for r in rows)
        if name.startswith("cancel-"):
            assert any(r.get("reason") == "peer_cancelled" for r in rows)
        image, info = compile_task(exe, doc)
        if name.startswith("wide-"):
            stride = info["records"]["channelWords"]["stride"]
            assert stride == (0 if name == "wide-direct" else 8)
        if qemu:
            if name.startswith("wide-"):
                trace, events = machine(qemu, image, 0)
                pc, = (s["pc"] for s in info["channels"]["sites"] if s["operation"] == "send")
                assert events.count((0, 8, pc)) == 2, (name, events)
                assert trace[0] == "OMNIS TASK 01 " + ok(8, value)
            else:
                answer, trace = guest(qemu, image, ICOUNT)
                assert answer == ok(8, value), (name, answer)
            opened, _, stored, direct, received, parked = counters(trace)
            if name == "repeat":
                assert (opened, stored, direct, received) == (130, 260, 0, 260)
            if name.startswith("wide-"):
                assert parked and received == 1 and direct == int(name == "wide-direct")
            if name.startswith("cancel-"):
                assert stored == received == int(name[-1]) and not direct
            boots += 1
        count += 1
    assert sizes["wide-direct"] == 0 < sizes["none"] == sizes["zero"] < sizes["nested"] < sizes["record"]
    print("보관 예산(바이트)", {k: sizes[k] for k in ("none", "zero", "nested", "record", "wide-open", "wide-direct")})

    # A third truth state is a present value. Keep the tag and payload separately visible.
    logic = fn(1, "main", [], "result<option<logic>,channel.error>", [
        OPEN.format("option<logic>"), ARM, SEND.format("some(logic.unknown_value)"), "return channel.receive(rx)"])
    source = LIGHT.read_text(encoding="utf8")
    samples = SAMPLES.read_text(encoding="utf8")
    task = (TARGET, "--task", "주함수", TRACE)
    for name, program, flags, expected, want in [
        ("samples", samples, task, "성공(100)", ok(8, 100)),
        ("samples-slot", samples.replace("연결.직접열기<", "연결.열기<"), task, "성공(100)", ok(8, 100)),
        ("unknown", logic, FLAGS, "성공(있음(모름))", state(0, 2)),
        ("light", source, (TARGET, "--task", "주함수", TRACE), "성공(75)", ok(8, 75)),
        ("light-slot", source.replace("연결.직접열기<", "연결.열기<"), (TARGET, "--task", "주함수", TRACE),
         "성공(75)", ok(8, 75)),
    ]:
        paths = forms(exe, work, name, program)
        for path in paths:
            assert run(exe, "run", path) == expected
        if name in ("light", "samples"):
            language_views(exe, paths[1])
        if name.startswith("samples"):
            # The application converts channel.error to text at its public boundary.
            budget(exe, paths, expected, 0 if name == "samples" else 88+48+8+4*88, '실패("no_space")')
        image, _ = compile_task(exe, paths[1], flags)
        if qemu:
            actual, trace = guest(qemu, image, ICOUNT)
            assert actual == want, (name, actual)
            if name.startswith("light"):
                assert counters(trace)[2:5] == ((0, 2, 2) if name == "light" else (2, 0, 2))
            if name.startswith("samples"):
                assert counters(trace)[2:5] == ((0, 1, 1) if name == "samples" else (1, 0, 1))
            boots += 1
        count += 1
    boots += sum(editing(exe, work, qemu, mode) for mode in (False, True))
    boots += chunks(exe, work, qemu)
    print(f"선택 연결 · 일반 {count}종, 파일 입력 4종, 구조 편집 2종, 가상 기기 부팅 {boots}회, 닫힘·취소·재사용과 보관 한도 확인")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--qemu", type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--stress-exe", type=Path, help="OMNIS_GC_STRESS로 만든 실행기로 보관 상태 추가 대조")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        suite(args.exe.resolve(strict=True), Path(tmp), args.qemu.resolve(strict=True) if args.qemu else None,
              args.previous.resolve(strict=True) if args.previous else None,
              args.stress_exe.resolve(strict=True) if args.stress_exe else None)
