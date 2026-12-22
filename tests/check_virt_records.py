"""Compare a guest's entire result to the interpreter and independent bit patterns."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from check_refactor import digest, run
from check_target import inspect
from check_virt import BASE, EX, HEADER, TARGET, boot
from check_virt_channels import check_image, ok
from check_virt_input import ICOUNT as SERIAL_CLOCK
from check_virt_output import capture
from check_virt_tasks import ICOUNT, TRACE, request
from review_channel_records import stream
from source_fixture import fixed_id
from test_channel_records import DECL, OPEN, READY, SEND, SAMPLE, CLOSE, EXAMPLE, EXPECTED, outputs, record_program
from test_channels import fn, match
from virt_roots_cases import collision

AUDIO = EX / "systems/스테레오전달.omni"
GAME = 0x000000020022fff4


def read_word(report, index, word):
    """Use only published layout information. Check contiguous fields,
    canonical absent payloads, sign extension and nested type identity."""
    schema = report["records"]
    assert schema["format"] in ("word/1", "words/1") and schema["tag"] == 16
    limit = 64 if schema["format"] == "word/1" else 1024
    layouts = {t["type"]: t for t in schema["types"]}
    assert len(layouts) == len(schema["types"])

    def unpack(key, data, parents):
        assert key not in parents
        layout = layouts[key]
        assert 1 <= layout["bits"] <= limit and 0 <= data < 1 << layout["bits"]
        fields, pos = [], 0
        for f in layout["fields"]:
            assert f["offset"] == pos and 0 <= f["presence"] < f["bits"] <= limit and f["presence"] <= 64
            value = (data >> pos) % (1 << f["bits"])
            pos += f["bits"]
            width = f["bits"]-f["presence"]
            present, kind = 0, f["kind"]
            while present < f["presence"] and value % 2:
                present += 1
                value //= 2
            if present != f["presence"]:
                assert value == 0
                text = "없음"
            elif kind == "record":
                assert layouts[f["record"]]["bits"] == width
                text = unpack(f["record"], value, parents | {key})
            elif kind in ("boolean", "logic"):
                assert (width == 1 if kind == "boolean" else width == 2) and value <= 2
                text = ("거짓", "참", "모름")[value]
            elif kind == "bits":
                text = f"0b{value:0{width}b}"
            else:
                assert kind in ("signed", "unsigned")
                if kind == "signed" and value >= 1 << (width-1):
                    value -= 1 << width
                text = str(value)
            text = "있음("*present + text + ")"*present
            fields.append(f"{f['name']}: {text}")
        assert pos == layout["bits"] or (pos == 0 and layout["bits"] == 1 and data == 0)
        return layout["name"] + "(" + ", ".join(fields) + ")"

    return unpack(report["tasks"][index]["record"], word, set())


def boundaries(kind, start):
    # Both the exact stored word and a field read must agree independently.
    src, names, expected = [], [], []
    for i, width in enumerate(range(start, start+8)):
        item, record = f"{kind}<{width}>", f"Pair{width}"
        value = -(1 << (width-1)) if kind == "signed" else (1 << width)-1
        expr = bin(value) if kind == "bits" else f"{item}.of({value})"
        size = 64-width
        pad = sum(1 << k for k in range(0, size, 2))
        fields = [("part", item, expr)]
        if size:
            fields.insert(0 if width % 2 else 1,
                          ("spare", f"unsigned<{size}>", f"unsigned<{size}>.of({pad})"))
        k = 3*i+1
        src.append(f"{k} record {record}\n" + "".join(
            f"{k}-{j} field {name} type:{t}\n" for j, (name, t, _) in enumerate(fields, 1)))
        params = ",".join(f"{name}:{x}" for name, _, x in reversed(fields))
        send = [
            f"const rx value:propagate(channel.open<{record}>())",
            "const ready value:propagate(channel.arm(rx))",
            f"const done value:propagate(channel.send(channel.sender(rx),{record}({params})))"]
        source, read = f"stored{width}", f"extract{width}"
        src.append(fn(k+1, source, [], f"result<{record},channel.error>",
                      [*send, "return channel.receive(rx)"]))
        src.append(fn(k+2, read, [], f"result<{item},channel.error>",
                      [f"const p value:propagate({source}())", "return ok(p.part)"]))
        word = value % (1 << width)
        bits = (word << size) | pad if width % 2 else word | (pad << width)
        tag = {"bits": 127+width, "signed": 8, "unsigned": 9}[kind]
        names.extend([source, read])
        expected.extend([ok(16, bits), ok(tag, value)])
    return "".join(src), names, expected


def comparisons():
    decl = ("1 record Pair\n1-1 field active type:logic\n1-2 field left0 type:signed<8>\n"
            "1-3 field flag type:option<logic>\n")
    unknown = "logic.unknown_value"

    def item(active, left, flag):
        return f"Pair(active:{active},left0:{left},flag:{flag})"

    missing = item(unknown, -7, f"some({unknown})")
    known = item("true", -7, "some(false)")
    cases = [(missing, missing, 2), (missing, known, 2),
             (missing, item("false", -6, "some(false)"), 0),
             (missing, item(unknown, -7, "none"), 0),
             (known, known, 1), (known, item("true", -7, "some(true)"), 0)]
    texts, names, values, answers = [decl], [], [], []
    for a, b, answer in cases:
        for op in ("=", "!="):
            n = len(names)+2
            name = f"probe{n}"
            texts.append(fn(n, name, [], "logic", [f"return {a} {op} {b}"]))
            names.append(name)
            value = 2 if answer == 2 else answer if op == "=" else 1-answer
            values.append(("거짓", "참", "모름")[value])
            answers.append(ok(2, value))
    return "".join(texts), names, values, answers


def nested():
    base = "1 record OptionPair\n1-1 field n type:option<option<signed<6>>>\n1-2 field other type:unsigned<56>\n"
    body = [base]
    for j, v in enumerate(["none", "some(none)", "some(some(signed<6>.of(0)))", "some(some(signed<6>.of(-32)))"]):
        body.append(fn(j+2, f"n{j}", [], "OptionPair", [
            f"const sample value:OptionPair(other:72057594037927935,n:{v})", "return sample"]))
    body.append(fn(6, "read", [("v", "OptionPair")], "integer", [
        "대조 값:v.n\n@-1 경우 패턴:없음\n@-1-1 반환 100\n@-2 경우 패턴:있음(a)\n@-2-1 대조 값:a"
        "\n@-2-1-1 경우 패턴:없음\n@-2-1-1-1 반환 101\n@-2-1-2 경우 패턴:있음(b)\n@-2-1-2-1 반환 정수.넓히기(b)"]))
    body.append(fn(7, "total", [], "integer", [
        "return read(v:n0())*1000000+read(v:n1())*1000+read(v:n2())*100+read(v:n3())"]))
    return "".join(body)


def cancellation():
    worker = fn(2, "worker", [("rx", "channel.receive_end<Packet>")], "result<boolean,channel.error>", [
        READY, "loop mode:times count:500\n@-1 const spin value:0", "return ok(true)"])
    drive = fn(3, "drive", [("rx", "channel.receive_end<Packet>")],
               "result<result<Packet,channel.error>,task.start_error>", [
                   "const h value:propagate(task.start(worker(rx:rx)))", SAMPLE,
                   match("channel.send(channel.sender(rx),sample)", ["return ok(err(e))"],
                         ["const stopped value:task.cancel(h)", "return ok(channel.recover(rx))"])])
    return DECL + worker + drive + fn(4, "main", [],
        "result<result<result<Packet,channel.error>,task.start_error>,channel.error>", [
            OPEN, "return ok(drive(rx:rx))"])


def ordered():
    # Source order consumes 12 and then 37. The declaration orders the fields
    # the other way round. The first argument stays live across a second receive.
    decl = "1 record Order\n1-1 field x type:unsigned<8>\n1-2 field y type:unsigned<8>\n"
    writer = fn(2, "feed", [("tx", "channel.send_end<unsigned<8>>")], "result<boolean,channel.error>", [
        "const a value:propagate(channel.send(tx,unsigned<8>.of(12)))",
        "return channel.send(tx,unsigned<8>.of(37))"])
    reader = fn(3, "many", [("rx", "channel.receive_end<unsigned<8>>")], "result<Order,channel.error>", [
        "return ok(Order(y:propagate(channel.receive(rx)),x:propagate(channel.receive(rx))))"])
    run = fn(4, "drive", [("rx", "channel.receive_end<unsigned<8>>")],
             "result<result<Order,channel.error>,task.start_error>", [
                 "const h value:propagate(task.start(feed(tx:channel.sender(rx))))", "return ok(many(rx:rx))"])
    return decl + writer + reader + run + fn(5, "main", [],
        "result<result<result<Order,channel.error>,task.start_error>,channel.error>", [
            "const rx value:propagate(channel.direct<unsigned<8>>())", "return ok(drive(rx:rx))"])


def overlap():
    # The payload copies the bit pattern of a channel token. It carries no rights.
    decl = "1 record Bits\n1-1 field raw type:unsigned<64>\n"
    return decl + fn(2, "main", [], "result<Bits,channel.error>", [
        "const saved value:Bits(raw:4611686018427387904)",
        "loop mode:times count:256\n@-1 const rx value:propagate(channel.open<Bits>())"
        "\n@-2 const armed value:propagate(channel.arm(rx))"
        "\n@-3 const s value:propagate(channel.send(channel.sender(rx),saved))"
        "\n@-4 const item value:propagate(channel.receive(rx))"
        "\n@-5 조건 값:(item != saved)\n@-5-1 참일때\n@-5-1-1 return ok(Bits(raw:0))"
        "\n@-5-2 거짓일때\n@-5-2-1 continue", "return ok(saved)"])


def transfers():
    name = "result<Packet,channel.error>"
    packet = "성공(Packet(byte0: 37, spare: 있음(0)))"
    yield record_program([SAMPLE, OPEN, READY, SEND, "return channel.receive(rx)"], name), packet, ok(16, 293)
    yield record_program([SAMPLE, OPEN, READY, SEND, CLOSE, "return channel.recover(rx)"], name), packet, ok(16, 293)
    yield record_program([OPEN, CLOSE, "return channel.receive(rx)"], name), "실패(closed)", "FAIL 10 closed"
    yield record_program([
        SAMPLE, OPEN, READY, SEND, "const first value:propagate(channel.receive(rx))",
        "const ready2 value:propagate(channel.arm(rx))",
        "const second value:record.copy(sample,byte0:unsigned<8>.of(91))",
        "const sent2 value:propagate(channel.send(channel.sender(rx),second))",
        "const next0 value:propagate(channel.receive(rx))",
        "return ok(integer.widen(first.byte0)*100+integer.widen(next0.byte0))"],
        "result<integer,channel.error>"), "성공(3791)", ok(8, 3791)
    twin = fn(2, "twin", [("a", "Packet")], "result<Packet,text>",
              ["return ok(record.copy(a,byte0:unsigned<8>.of(51)))"])
    waiter = fn(3, "main", [], "result<result<Packet,task_reason<text>>,task.start_error>",
                [SAMPLE, "const h value:propagate(task.start(twin(a:sample)))", "return ok(task.wait(h))"])
    yield DECL+twin+waiter, "성공(성공(Packet(byte0: 51, spare: 있음(0))))", ok(16, 307)
    clear = fn(2, "main", [], "Packet", [SAMPLE, "return record.copy(sample,spare:none)"])
    yield DECL+clear, "Packet(byte0: 37, spare: 없음)", ok(16, 37)
    yield cancellation(), f"성공(성공({packet}))", ok(16, 293)
    yield ordered(), "성공(성공(성공(Order(x: 37, y: 12))))", ok(16, 0x0c25)
    yield overlap(), f"성공(Bits(raw: {1 << 62}))", ok(16, 1 << 62)


def token_bits():
    # Hold a record equal to every live token across two calls. Reusing
    # even one slot would fail if these bits counted as references.
    text = collision()
    for i in range(64):
        literal = f"unsigned<64>.of({(1 << 62) + 65*i})"
        text = text.replace(f"number{i} value:{literal}", f"number{i} value:Data(raw:{literal})")
        text = text.replace(f"(number{i} = ", f"(number{i}.raw = ")
    return text+"4 record Data\n4-1 field raw type:unsigned<64>\n"


def serial_pairs():
    # Real guest input via two byte reads, one direct record handoff,
    # then two byte writes. Both byte values may look like control data.
    header = "1 record Frame\n1-1 field x type:unsigned<8>\n1-2 field y type:unsigned<8>\n"
    result = "result<boolean,channel.error>"
    read = fn(2, "read", [("port", "channel.receive_end<unsigned<8>>"),
                           ("tx", "channel.send_end<Frame>")], result, [
        "loop mode:times count:128\n@-1 const pair value:Frame(y:propagate(channel.receive(port)),"
        "x:propagate(channel.receive(port)))\n@-2 const sent value:propagate(channel.send(tx,pair))",
        "return ok(true)"])
    send = fn(3, "exchange", [("input0", "channel.receive_end<unsigned<8>>"),
                               ("output0", "channel.send_end<unsigned<8>>")], result, [
        "const rx value:propagate(channel.direct<Frame>())",
        match("task.start(read(port:input0,tx:channel.sender(rx)))", ["return ok(false)"], [
            "loop mode:times count:128\n@-1 const pair value:propagate(channel.receive(rx))"
            "\n@-2 const a value:propagate(channel.send(output0,pair.x))"
            "\n@-3 const b value:propagate(channel.send(output0,pair.y))",
            match("task.wait(h)", ["return ok(false)"], ["return ok(v)"])], "h", "bad")])
    return header+read+send


def recursive(prefix):
    fields = ["n type:unsigned<8>", "more type:option<Chain>"]
    if not prefix:
        fields.reverse()
    return ("1 record Chain\n1-1 field "+fields[0]+"\n1-2 field "+fields[1]+"\n" +
            fn(2, "main", [], "Chain", ["return Chain(n:7)"]))


def mutual():
    return ("1 record Chain\n1-1 field n type:unsigned<8>\n1-2 field link type:option<Next>\n"
            "2 record Next\n2-1 field tail type:Chain\n" +
            fn(3, "main", [], "Chain", ["return Chain(n:7)"]))


def layers(n):
    # Compile the suffix separately so the final root must account for a
    # layout whose size and height have already been computed.
    out = ["1 record Level1\n1-1 field part type:boolean\n"]
    for k in range(2, n+1):
        out.append(f"{k} record Level{k}\n{k}-1 field part type:Level{k-1}\n")
    out.append(fn(n+1, "warm", [], f"result<Level{n-1},text>", ['return err("skip")']))
    out.append(fn(n+2, "main", [], f"result<Level{n},text>", ['return err("skip")']))
    return "".join(out)


def list_layers(n, access=""):
    # Each expression is shallow. Split the locals across two frames so
    # the boundary under test is comparison depth, not frame size.
    out = ["1 record Level1\n1-1 field part type:list<integer>\n"]
    lines = ["const cell1 value:Level1(part:[1])"]
    for k in range(2, n+1):
        out.append(f"{k} record Level{k}\n{k}-1 field part type:Level{k-1}\n")
        lines.append(f"const cell{k} value:Level{k}(part:cell{k-1})")
    out.append(fn(n+1, "mk", [], "Level64", lines[:64] + ["return cell64"]))
    x = f"cell{n}{access}"
    out.append(fn(n+2, "main", [], "boolean", ["const cell64 value:mk()"] + lines[64:] + [f"return {x}={x}"]))
    return "".join(out)


def invalid_cases():
    for part, error in (("unsigned<64>", "E_VIRT_RECORD_WIDTH"),
                        ("option<signed<64>>", "E_VIRT_RECORD_WIDTH"),
                        ("integer", "E_CHANNEL_TYPE"), ("text", "E_CHANNEL_TYPE"),
                        ("channel.receive_end<boolean>", "E_CHANNEL_TYPE")):
        decl = f"1 record Word\n1-1 field part type:{part}\n1-2 field extra type:boolean\n"
        if error == "E_VIRT_RECORD_WIDTH":
            # The old 65- and 66-bit refusals are now positive cases.
            decl += "".join(f"1-{i+3} field pad{i} type:unsigned<64>\n" for i in range(15))
        yield decl + fn(2, "main", [], "result<boolean,channel.error>",
                        ["const r value:propagate(channel.direct<Word>())", "return channel.close(r)"]), error
    yield ("1 record First\n1-1 field x type:boolean\n2 record Second\n2-1 field x type:boolean\n" +
           fn(3, "main", [], "result<boolean,channel.error>",
              ["const r value:propagate(channel.open<First>())",
               "return channel.send(channel.sender(r),Second(x:true))"])), "E_CHANNEL_TYPE"
    yield ("1 record Hidden\n1-1 field h type:channel.receive_end<boolean>\n" +
           fn(2, "main", [], "result<boolean,channel.error>",
              ["const r value:propagate(channel.open<boolean>())",
               "const w value:Hidden(h:r)", "return channel.close(w.h)"])), "E_VIRT_CHANNEL"
    # A local list handle has no wire representation. A record must not
    # smuggle it into the public result, a channel or a task.
    decl = "1 record Local0\n1-1 field data0 type:list<integer>\n"
    values = "Local0(data0:[1,2])"
    yield decl + fn(2, "main", [], "Local0", ["return " + values]), "E_VIRT_CHANNEL"
    yield decl + fn(2, "main", [], "result<boolean,channel.error>", [
        "const rx value:propagate(channel.open<Local0>())", "return channel.close(rx)"]), "E_CHANNEL_TYPE"
    worker = fn(2, "worker", [("row0", "Local0")], "result<integer,text>",
                ["return ok(list.length(row0.data0))"])
    yield decl + worker + fn(3, "main", [], "result<integer,task.start_error>", [
        f"const h value:propagate(task.start(worker(row0:{values})))", "return ok(1)"]), "E_VIRT_CHANNEL"
    yield decl + fn(2, "main", [], "result<Local0,text>", [f"return ok({values})"]), "E_VIRT_CHANNEL"
    fields = "".join(f"1-{i+1} field f{i} type:list<integer>\n" for i in range(17))
    args = ",".join(f"f{i}:[]" for i in range(17))
    yield "1 record Large0\n" + fields + fn(2, "main", [], "integer", [
        f"const row0 value:Large0({args})", "return list.length(row0.f0)"]), "E_VIRT_RECORD_WIDTH"


def execution_counts(qemu, path, info, expected, *, boot_options=ICOUNT):
    """Count QEMU translation-block entries, split at every guest instruction.
    Restrict PCs to the generated image. No inference about real CPU timing."""
    log = path.with_suffix(".log")
    options = (*boot_options, "-d", "exec,nochain", "-D", log.name)
    data = boot(qemu, path, b"", 0, options=options, max_output=16384, one_instruction=True)
    assert f"OMNIS TASK 01 {ok(8, expected)}" in data.decode().splitlines()
    counts = Counter()
    with log.open("rb") as src:
        for row in src:
            if row.startswith(b"Trace "):
                pc = int(row.split(b"/", 2)[1], 16)
                if BASE <= pc < info["userEnd"]:
                    counts[pc] += 1
    user = sum(n for pc, n in counts.items() if pc >= info["userBase"])
    monitor = sum(counts.values()) - user
    assert counts[BASE] == 1 and counts[info["userBase"]] == 2
    assert user and monitor and all(not pc % 4 for pc in counts)
    return user, monitor


def compare_fields(exe, home, qemu, pad_bits=58):
    """Cross the high-bit position with all selected field values and operators."""
    truth = ("false", "true", "logic.unknown_value")
    boxes = [None, *product(range(3), (False, True))]
    cases = list(product(boxes, boxes, range(3), range(3), (0, 1), ("=", "!=", "field")))

    def equal_logic(a, b):
        return 2 if 2 in (a, b) else int(a == b)

    def equal_box(a, b):
        if a is None or b is None:
            return int(a is b)
        if a[1] != b[1]:
            return 0
        return equal_logic(a[0], b[0])

    def make(box, marker, number):
        field = "none" if box is None else f"some(Header(flag:{truth[box[0]]},valid:{truth[box[1]]}))"
        return f"Container(data0:{number},box:{field},marker:{truth[marker]})"

    def probe(a, b, x, y, changed, op):
        left, right = make(a, x, 0), make(b, y, changed)
        box = equal_box(a, b)
        if op == "field":
            return f"{left}.box = {right}.box", box
        # Any known difference settles the comparison, even with an unknown.
        checks = [box, equal_logic(x, y), int(not changed)]
        same = 0 if 0 in checks else 2 if 2 in checks else 1
        return f"{left} {op} {right}", 2 if same == 2 else same ^ (op == "!=")

    header = ("1 record Header\n1-1 field flag type:logic\n1-2 field valid type:boolean\n"
              f"2 record Container\n2-1 field data0 type:unsigned<{pad_bits}>\n")
    fields = ("marker type:logic", "box type:option<Header>")
    total = images = 0
    for first, second in (fields, fields[::-1]):
        decl = header + f"2-2 field {first}\n2-3 field {second}\n"
        for offset in range(0, len(cases), 16):
            tests = [probe(*case) for case in cases[offset:offset+16]]
            names = [f"t{i}" for i in range(len(tests))]
            batch = "".join(fn(i+3, name, [], "logic", ["return "+tests[i][0]])
                            for i, name in enumerate(names))
            src = home / f"compare{images}.omni"
            path = src.with_suffix(".elf")
            src.write_bytes((decl+batch).encode())
            run(exe, "build", src, path, TARGET, *request(names), "--slice-us", 1000000)
            rows = boot(qemu, path, b"", 0, options=ICOUNT, max_output=16384).decode("ascii").splitlines()
            assert len(rows) == len(tests), rows
            for i, (expr, answer) in enumerate(tests):
                expected = f"OMNIS TASK {i+1:02x} {ok(2, answer)}"
                assert rows[i] == expected, (decl, expr, rows[i], expected)
            # Sample one per image on the ordinary runner as a second independent check.
            value = run(exe, "run", src, names[0])
            assert value == ("거짓", "참", "모름")[tests[0][1]], (decl, tests[0], value)
            images += 1
            total += len(tests)
    assert (images, total) == (332, 5292)
    print(f"묶음 비교 · {pad_bits+6}비트, 기기 결과 {total:,}건, 일반 실행 {images}건, 두 가지 칸 순서 통과")


def measure(exe, home, qemu):
    # The diagnostic format is specific to the pinned QEMU build. Keep
    # these additional traces outside the normal compatibility checks.
    for use_record in (False, True):
        name = "묶음" if use_record else "숫자별"
        path = home / ("packed.elf" if use_record else "separate.elf")
        src = path.with_suffix(".omni")
        src.write_bytes(stream(96, use_record).encode())
        assert run(exe, "run", src) == "성공(성공(성공(60533)))"
        info = json.loads(run(exe, "build", src, path, TARGET, "--task", "main",
                              "--slice-us", 1000000, TRACE, "--stats"))
        check_image(path, info)
        attempts = [execution_counts(qemu, path, info, 60533) for _ in range(3)]
        print(f"{name} · 96쌍 · {info['bytes']:,}바이트 · 검산 60,533")
        for user, monitor in attempts:
            print(f"사용자 명령 {user:,} · 기기 관리 명령 {monitor:,} · 합계 {user+monitor:,}")


def suite(exe, home, qemu, demo):
    builds = boots = denied = results = vm = 0

    def check(source, answers, names=("main",), values=None, *, us=1000000, counts=None, trace=True, serial=False):
        nonlocal builds, boots, results, vm
        builds += 1
        path = home / f"records{builds}.elf"
        src = source
        if isinstance(source, str):
            src = path.with_suffix(".omni")
            src.write_bytes(source.encode())
        original = digest(src)
        roots = ["--uart-io", "exchange"] if serial else request(names)
        flags = [TARGET, *roots, "--slice-us", us] + ([TRACE] if trace else [])
        report = json.loads(run(exe, "build", src, path, *flags, "--stats"))
        other = path.with_suffix(".repeat.elf")
        again = json.loads(run(exe, "build", src, other, *flags))
        assert again == {k: v for k, v in report.items() if k != "ranges"}
        assert digest(path) == digest(other) == report["sha256"]
        assert [item["name"] for item in report["tasks"]] == list(names)
        assert len(names) == len(answers)
        if report["channels"]["sites"]:
            check_image(path, report)
        else:
            # Pure record functions need no channel service at all.
            raw = path.read_bytes()
            calls = {pc for pc in range(report["userBase"], report["userEnd"], 4)
                     if struct.unpack_from("<I", raw, HEADER+pc-BASE)[0] == 0x73}
            assert calls == {report["userBase"], report["faultHandler"]}
        if values:
            assert len(names) == len(values)
            for name, value in zip(names, values):
                actual = run(exe, "run", src, name)
                assert actual == value, (src, name, value, actual)
                vm += 1
        assert digest(src) == original
        for index, value in enumerate(answers):
            if value.startswith("OK 10 "):
                text = read_word(report, index, int(value.split()[-1], 16))
                if values:
                    rendered = values[index]
                    while rendered.startswith("성공(") and rendered.endswith(")"):
                        rendered = rendered[3:-1]
                    assert text == rendered, (text, values[index])
        if not qemu:
            return report
        if serial:
            data = bytes(range(256))
            want = bytes(i ^ 1 for i in range(256))
            response = boot(qemu, path, data, 0, options=SERIAL_CLOCK)
            again, _, rows = capture(qemu, path, report, data, False)
            assert response == again == want
            boots += 1
        else:
            rows = boot(qemu, path, b"", 0, options=ICOUNT, max_output=16384).decode("ascii").splitlines()
        boots += 1
        tasks = [s for s in rows if s.startswith("OMNIS TASK ")]
        assert tasks == [f"OMNIS TASK {j:02x} {x}" for j, x in enumerate(answers, 1)], (src, tasks, answers)
        results += len(tasks)
        if counts:
            stats, = [s for s in rows if s.startswith("OMNIS CHANNEL ")]
            assert [int(n, 16) for n in stats.split()[2:7]] == list(counts), stats
        if not trace:
            assert rows == tasks
        if demo:
            raw = int(tasks[0].split()[-1], 16)
            print("일반 실행기 ·", values[0])
            print("기기 응답 ·", tasks[0])
            print("기기에서 받은 묶음 ·", read_word(report, 0, raw))
            print(f"기계어 {report['bytes']:,}바이트 · SHA-256 {report['sha256']}")
        return report

    def game(s, word=GAME, expected=EXPECTED, **kwargs):
        report = check(s, [ok(16, word)], ["주함수"], [expected], **kwargs)
        record = report["tasks"][0]["record"]
        types = {x["type"]: x for x in report["records"]["types"]}
        layout = types[record]
        assert layout["bits"] == 43 and layout["name"] == "입력표본"
        assert [(f["name"], f["offset"], f["bits"]) for f in layout["fields"]] == [
            ("위치", 0, 32), ("누름", 32, 2), ("압력", 34, 9)]
        assert types[layout["fields"][0]["record"]]["name"] == "좌표"
        sites = report["channels"]["sites"]
        assert {s["operation"] for s in sites} in ({"open", "send", "start", "receive"},
                                                  {"direct", "send", "start", "receive"})
        for site in sites:
            if site["operation"] in ("open", "direct", "send", "receive"):
                assert site["record"] == record
        return report

    game(EXAMPLE, counts=(1, 2, 1, 0, 1))
    if demo:
        return
    source = EXAMPLE.read_text(encoding="utf8")
    game(source.replace("연결.열기", "연결.직접열기"), counts=(1, 2, 0, 1, 1), us=100)
    for value in (0, 255):
        present = source.replace("누름:논리.모름)", f"누름:논리.모름,압력:있음(무부호정수<8>.만들기({value})))")
        game(present, GAME | ((2*value+1) << 34), EXPECTED.replace("없음", f"있음({value})"), trace=False)
    # A package can renumber types and paths. Match the declaration and
    # every field by stable identity, never by an image-local ordinal.
    raw, package, obc = outputs(exe, home, "game", source)
    assert run(exe, "run", obc) == EXPECTED
    expected_ids = None
    for src in (raw, package):
        info = game(src)
        nodes = [n for t in info["records"]["types"] for n in (t, *t["fields"])]
        ids = {n["name"]: n["id"] for n in nodes}
        assert len(ids) == 7 and len(set(ids.values())) == 7
        if expected_ids is None:
            expected_ids = {n["name"]: fixed_id("record-channel/game/0/"+n["path"]) for n in nodes}
        assert ids == expected_ids

    check(AUDIO, [ok(1, 1)], ["주함수"], ["성공(참)"], counts=(1, 2, 0, 2, 2), us=100)
    check(AUDIO.read_text(encoding="utf8").replace("직접열기", "열기"),
          [ok(1, 1)], ["주함수"], ["성공(참)"], counts=(1, 2, 2, 0, 2))
    for src, value, answer in transfers():
        check(src, [answer], values=[value])
    check(token_bits(), [ok(1, 1)], values=["성공(참)"], counts=(65, 1, 0, 0, 0))
    check(serial_pairs(), [ok(1, 1)], ["exchange"], us=100, serial=True, counts=(3, 2, 0, 640, 640))
    source, names, values, answers = comparisons()
    check(source, answers, names, values)
    options = ("없음", "있음(없음)", "있음(있음(0))", "있음(있음(-32))")
    vals = [f"OptionPair(n: {v}, other: 72057594037927935)" for v in options]
    wants = [ok(16, 0xffffffffffffff00 | x) for x in (0, 1, 3, 131)]
    check(nested(), wants+[ok(0, 100100968)], ["n0", "n1", "n2", "n3", "total"], vals+["100100968"])
    for n in (1, 96, 1024):
        checksum = 0
        for x in range(n):
            checksum = (31*checksum+257*x+x+1) % 65521
        for record in (False, True):
            sends = n if record else 2*n
            info = check(stream(n, record), [ok(8, checksum)], values=[f"성공(성공(성공({checksum})))"],
                         counts=(1, 2, sends, 0, sends))
            assert ("records" in info) == record
    for kind in ("unsigned", "signed", "bits"):
        for start in range(1, 65, 8):
            src, names, answers = boundaries(kind, start)
            info = check(src, answers, names, counts=(16, 16, 16, 0, 16), us=100)
            assert all(t["bits"] == 64 for t in info["records"]["types"])

    # Compile-time type limits must not depend on field order or cached
    # suffixes. No payload is needed to force the layout of a result.
    boundary = check(layers(128), ["FAIL 10 TEXT 000000000000000b"]*2, names=("warm", "main"))
    assert len(boundary["records"]["types"]) == 128

    # Former E_VIRT_LIST case. Separate allocations with equal contents
    # must compare equal even if the record fits into just one word.
    decl = "1 record Local0\n1-1 field data0 type:list<integer>\n"
    values = "Local0(data0:[1,2])"
    check(decl + fn(2, "main", [], "boolean", [f"return {values}={values}"]),
          [ok(1, 1)], values=["참"])
    score = (EX / "collections/득점정정.omni").read_text("utf8")
    for expr in ("주함수()=주함수()", "주함수()!=record.copy(주함수(),정정:있음([5,9]))"):
        report = check(score + fn(3, "main", [], "boolean", ["return "+expr]), [ok(1, 1)], values=["참"])
        sites = [s for s in report["channels"]["sites"] if s["operation"] == "list.compare"]
        assert len({s["pc"] for s in sites}) == len(sites) == 2
        for site in sites:
            assert any(r.get("function") == "main" and r.get("path") == "3-2" and
                       r["start"] <= site["pc"] < r["end"] for r in report["ranges"])
    # Without a list producer, absence still differs at every depth.
    check(decl + fn(2, "main", [], "boolean", [
        "const x type:option<option<Local0>> value:none",
        "const y type:option<option<Local0>> value:some(none)",
        "return (x!=y) and (y=y)"]), [ok(1, 1)], values=["참"])
    for code in (list_layers(127), list_layers(128, ".part")):
        check(code, [ok(1, 1)], values=["참"])

    # Keep outer failure, inner failure and success distinct after a
    # collection. A success carries the original and the corrected list.
    for index, value in enumerate(('err("outer")', 'ok(err("inner"))', 'ok(ok(주함수()))')):
        get = fn(3, "get0", [], "result<result<득점기록,text>,text>", ["return "+value])
        inner = match("v", ['return why="inner"' if index == 1 else "return false"],
                      ["return row0=주함수()" if index == 2 else "return false"], ok="row0", err="why")
        body = fn(4, "main", [], "boolean", [
            "const z value:get0()", "loop mode:times count:130\n@-1 const tmp value:[9,8]",
            match("z", ['return e="outer"' if index == 0 else "return false"], [inner])])
        check(score+get+body, [ok(1, 1)], values=["참"])

    def reject(src, error, roots=("main",), at=None, host=None):
        nonlocal denied, vm
        path = home / "invalid.omni"
        path.write_bytes(src.encode())
        dest = path.with_suffix(".elf")
        if host is not None:
            assert run(exe, "run", path, "main") == host
            vm += 1
        if at:
            report = inspect(exe, path, TARGET, *request(roots), error=error)
            assert report["phase"] == "target" and report["error"]["path"] == at, report
        run(exe, "build", path, dest, TARGET, *request(roots), error=error)
        assert path.read_bytes() == src.encode() and not dest.exists()
        denied += 1

    for src, error in invalid_cases():
        reject(src, error)
    # Local signatures are valid. Diagnose the actual escape site,
    # even when the inactive arm is the one that would carry a list.
    for kind, val in (("result<result<Local0,text>,text>", 'err("fail")'),
                      ("result<integer,Local0>", "ok(7)")):
        reject(decl + fn(2, "main", [], kind, ["return "+val]), "E_VIRT_CHANNEL", at="2-1")
    for value in ("ok("+values+")", 'err("skip")'):
        worker = fn(2, "worker", [], "result<Local0,text>", ["return "+value])
        root = fn(3, "main", [], "result<integer,task.start_error>", [
            "const h value:propagate(task.start(worker()))", "return ok(1)"])
        reject(decl+worker+root, "E_VIRT_CHANNEL", at="3-2")
    kind = "result<option<Local0>,text>"
    for value, host in (("ok(some("+values+"))", "성공(있음(Local0(data0: [1, 2])))"),
                        ("ok(none)", "성공(없음)"), ('err("skip")', '실패("skip")')):
        reject(decl+fn(2, "main", [], kind, ["return "+value]), "E_VIRT_CHANNEL", at="2-1", host=host)
        worker = fn(2, "worker", [], kind, ["return "+value])
        root = fn(3, "main", [], "result<integer,task.start_error>", [
            "const h value:propagate(task.start(worker()))", "return ok(1)"])
        reject(decl+worker+root, "E_VIRT_CHANNEL", at="3-2", host="성공(1)")
    worker = fn(2, "worker", [("x", kind)], "result<integer,text>",
                [match("x", ["return ok(0)"], ["return ok(1)"])])
    root = fn(3, "main", [], "result<integer,task.start_error>", [
        f"const p type:{kind} value:ok(none)", "const h value:task.start(worker(x:p))",
        match("p", [], []), match("h", ["return ok(1)"], ["return ok(2)"])])
    reject(decl+worker+root, "E_VIRT_CHANNEL", at="3-3", host="성공(2)")
    for kind in ("result<option<file.reader>,text>", "result<option<file.reader>,file.error>",
                 "result<option<list<list<integer>>>,text>"):
        get = fn(1, "find0", [], kind, ["return ok(none)"])
        root = fn(2, "main", [], "integer", [match("find0()", ["return 0"], ["return 1"])])
        reject(get+root, "E_VIRT_CHANNEL", at="1-1")
    worker = fn(2, "worker", [("x", "result<Local0,text>")], "result<integer,text>",
                [match("x", ["return ok(0)"], ["return ok(list.length(v.data0))"])])
    root = fn(3, "main", [], "result<integer,task.start_error>", [
        'const p type:result<Local0,text> value:err("skip")', "const h value:task.start(worker(x:p))",
        match("p", [], []), match("h", ["return ok(1)"], ["return ok(2)"])])
    reject(decl+worker+root, "E_VIRT_CHANNEL", at="3-3")
    for tree in (recursive(False), recursive(True), mutual(), layers(129)):
        reject(tree, "E_VIRT_CHANNEL")
    reject(layers(129), "E_VIRT_CHANNEL", ("warm", "main"))
    reject(list_layers(128), "E_VIRT_LIST")
    run(exe, "run", home / "invalid.omni", "main", error="E_RESOURCE")
    assert (builds, vm, denied) == (61, 57, 33), (builds, vm, denied)
    assert (boots, results) == ((62, 437) if qemu else (0, 0)), (boots, results)
    print(f"기기 묶음 · 파일 {builds}개 재현, 일반 실행 {vm}건, 거부 {denied}건과 원본 보존, "
          + (f"QEMU 부팅 {boots}건, 작업 결과 {results}개, 192가지 폭의 저장과 추출, 고정 ID와 선택값 대조 통과"
             if qemu else "QEMU 미지정, 부팅 미실시"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--qemu", type=Path)
    modes = cli.add_mutually_exclusive_group()
    modes.add_argument("--measure", action="store_true", help="좌표 96쌍을 전달한 기기의 명령 기록을 셉니다.")
    modes.add_argument("--demo", action="store_true", help="게임 입력 예제를 두 실행기에서 비교합니다.")
    modes.add_argument("--compare-fields", action="store_true", help="두 가지 칸 순서로 5,292건을 대조합니다.")
    args = cli.parse_args()
    if (args.demo or args.measure or args.compare_fields) and not args.qemu:
        cli.error("--demo, --measure, --compare-fields에는 --qemu가 필요합니다.")
    with TemporaryDirectory() as folder:
        exe = args.exe.resolve(strict=True)
        qemu = args.qemu.resolve(strict=True) if args.qemu else None
        if args.compare_fields:
            compare_fields(exe, Path(folder), qemu)
        elif args.measure:
            measure(exe, Path(folder), qemu)
        else:
            suite(exe, Path(folder), qemu, args.demo)
