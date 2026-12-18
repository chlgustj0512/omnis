"""Check the complete payload, ownership and admission of wide RV64 task records."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import digest, run
from check_virt import EX, TARGET, boot
from check_virt_channels import check_image, ok
from check_virt_records import cancellation, compare_fields, execution_counts, read_word
from review_channel_records import stream
from check_virt_tasks import ICOUNT, TRACE, request
from test_channel_records import CLOSE, DECL, OPEN, READY, SAMPLE, SEND, outputs
from test_channels import fn, match

MUSIC = EX / "systems/녹음조각전달.omni"
AUDIO = (4294967299 | (1 << 95) | (2147483647 << 96) | (75 << 128) | ((2**32-7) << 160))
RESULT = "result<Packet,channel.error>"
WAITER = "result<result<Packet,task_reason<text>>,task.start_error>"
PAIR = "1 record Packet\n1-1 field id0 type:unsigned<64>\n1-2 field tail type:unsigned<64>\n"


def packed(bits, data):
    assert 64 < bits <= 1024 and 0 <= data < 1 << bits
    return f"OK 10 {data:0{16*((bits+63)//64)}x}"


def packet(n=16):
    values = [(1 << (63-j)) + 65537*j + 5 for j in range(n)]
    decl = "1 record Packet\n" + "".join(
        f"1-{j+1} field x{j} type:unsigned<64>\n" for j in range(n))
    sample = "const sample value:Packet(" + ",".join(
        f"x{j}:unsigned<64>.of({values[j]})" for j in reversed(range(n))) + ")"
    return decl, sample, sum(x << (64*j) for j, x in enumerate(values))


def pressure():
    # Fill every channel with a different value. Keep every receive end
    # live over the 65th attempt and drain in reverse order on refusal.
    body, uses = [], []
    for k in range(64):
        body.extend([f"const r{k} value:propagate(channel.open<Packet>())",
                     f"set target:state0 value:propagate(channel.arm(r{k}))",
                     f"set target:state0 value:propagate(channel.send(channel.sender(r{k}),"
                     f"Packet(id0:{k},tail:{2**32+k})))"])
        uses.append(f"set target:valid value:(valid and (propagate(channel.receive(r{k})) = "
                    f"Packet(id0:{k},tail:{2**32+k})))")
    output = "result<boolean,channel.error>"
    return PAIR + fn(2, "retain", [], output, [
        "var state0 type:boolean value:false", "var valid type:boolean value:true", *body,
        match("channel.open<Packet>()", [*reversed(uses), 'return ok(valid and (channel.error_code(e) = "no_space"))'],
              ["return ok(false)"])]) + fn(3, "main", [], output, [
                  "const kept value:propagate(retain())", OPEN, READY,
                  "const sample value:Packet(id0:7,tail:0)", SEND,
                  "return ok(kept and (propagate(channel.receive(rx)) = sample))"])


def ticket_pressure():
    # The physical task slot can be reused while older tickets remain live.
    output = "result<integer,task.start_error>"
    body = PAIR + fn(2, "make", [("x", "Packet")], "result<Packet,text>", ["return ok(x)"])
    body += fn(3, "over", [], output, [
        match("task.start(make(x:Packet(id0:11,tail:9000)))", ["return ok(0)"], ["return ok(-5000)"])])
    next0 = "over"
    for group in range(8):
        name = f"hold{group}"
        live = [f"const h{i} value:propagate(task.start(make(x:Packet(id0:1,tail:{8*group+i}))))"
                for i in range(8)]
        uses = [match(f"task.wait(h{i})", ["return ok(-10000)"],
                      [f"set target:s value:s + integer.widen(v{i}.tail)"], f"v{i}", f"e{i}") for i in range(8)]
        body += fn(4+group, name, [], output, [
            *live, f"var s type:integer value:propagate({next0}())", *uses, "return ok(s)"])
        next0 = name
    return body + fn(12, "main", [], output, [
        "const kept value:propagate(hold7())",
        "const h value:propagate(task.start(make(x:Packet(id0:2,tail:11))))",
        match("task.wait(h)", ["return ok(-50000)"], ["return ok(kept + integer.widen(v.tail))"])])


def arguments(child):
    # Eight parameters occupy exactly 8 * 15 high words. Deliberately
    # reverse the argument order, so copying in evaluation order is wrong.
    decl, sample, _ = packet()
    args = [(f"p{i}", "Packet") for i in range(8)]
    expr = "+".join(f"integer.widen(p{i}.x15)*{i+1}" for i in range(8))
    worker = fn(2, "sum0", args, "result<integer,text>", [f"return ok({expr})"])
    call = "sum0("+",".join(f"p{i}:record.copy(sample,x15:unsigned<64>.of({i+1}))" for i in reversed(range(8)))+")"
    if child:
        return decl+worker+fn(3, "main", [], "result<result<integer,task_reason<text>>,task.start_error>", [
            sample, f"const h value:propagate(task.start({call}))", "return ok(task.wait(h))"])
    return decl+worker+fn(3, "main", [], "result<integer,text>", [sample, f"return {call}"])


def tickets():
    decl, sample, _ = packet()
    return decl + fn(2, "worker", [("p", "Packet")], "result<Packet,text>", [
        "return ok(record.copy(p,x15:unsigned<64>.of(11)))"]) + fn(3, "main", [], WAITER, [
            sample, "const h value:propagate(task.start(worker(p:sample)))",
            match("task.wait(h)", ["return ok(task.wait(h))"],
                  ["const newer value:record.copy(v,x14:unsigned<64>.of(7))",
                   "const h2 value:propagate(task.start(worker(p:newer)))",
                   match("task.wait(h2)", ["return ok(task.wait(h2))"], ["return ok(task.wait(h))"], "v2", "e2")])])


def crossing(start, kind):
    # Put a 64-bit signed, unsigned or raw value at every bit alignment.
    # The last field and the first field must survive a copy edit.
    decls, names, expected = [], [], []
    for j, offset in enumerate(range(start, start+8)):
        name, i = f"Row{offset}", 3*j+1
        item = kind+"<64>"
        value = (2**63 + 0x213579BDF) if kind != "signed" else -(2**63) + 17
        width = offset or 64
        pad = 2**width-1
        expr = bin(value) if kind == "bits" else f"{item}.of({value})"
        decls.append(f"{i} record {name}\n{i}-1 field pad type:unsigned<{width}>\n"
                     f"{i}-2 field data0 type:{item}\n{i}-3 field tail type:unsigned<64>\n")
        make, read = f"packet{offset}", f"read{offset}"
        names.extend([make, read])
        blank = "0b"+"0"*64 if kind == "bits" else f"{item}.of(0)"
        decls.append(fn(i+1, make, [], name, [
            f"const before value:{name}(tail:37,data0:{blank},pad:unsigned<{width}>.of({pad}))",
            f"return record.copy(before,data0:{expr})"]))
        decls.append(fn(i+2, read, [], item, [f"const r value:{make}()", "return r.data0"]))
        bits = pad | ((value % 2**64) << width) | (37 << (64+width))
        expected.extend([packed(width+128, bits), ok({"unsigned": 7, "signed": 0, "bits": 127}[kind], value)])
    return "".join(decls), names, expected


def optional():
    # The first two option markers straddle bit 63. The payload spans
    # two more boundaries and must be cleared when the field is removed.
    decl = (PAIR + "2 record Envelope\n2-1 field pad type:unsigned<63>\n"
            "2-2 field data0 type:option<option<Packet>>\n2-3 field last type:boolean\n")
    cases = ["none", "some(none)", "some(some(Packet(id0:0,tail:0)))",
             "some(some(Packet(id0:31,tail:9223372036854775809)))"]
    for j, value in enumerate(cases):
        decl += fn(3+j, f"option{j}", [], "Envelope", [
            f"return Envelope(data0:{value},last:true,pad:1)"])
    decl += fn(7, "clear0", [], "Envelope", ["return record.copy(option3(),data0:none)"])
    decl += fn(8, "get0", [], "Packet", [
        "const x value:option3()", "대조 값:x.data0\n@-1 경우 패턴:없음\n@-1-1 return Packet(id0:0,tail:1)"
        "\n@-2 경우 패턴:있음(a)\n@-2-1 대조 값:a\n@-2-1-1 경우 패턴:없음\n@-2-1-1-1 return Packet(id0:0,tail:2)"
        "\n@-2-1-2 경우 패턴:있음(b)\n@-2-1-2-1 return b"])
    data = 31 | ((2**63+1) << 64)
    answers = [packed(194, 1 | (v << 63) | (1 << 193)) for v in (0, 1, 3, 3 | (data << 2), 0)]
    return decl, ["option0", "option1", "option2", "option3", "clear0", "get0"], answers+[packed(128, data)]


def three_valued():
    # The low and high bits of a logic field are in separate words.
    src = ("1 record Split\n1-1 field pad type:unsigned<63>\n1-2 field flag type:logic\n"
           "1-3 field more type:unsigned<62>\n1-4 field other type:logic\n")
    names, answers = [], []
    states = ["true", "false", "logic.unknown_value"]
    for flag, other, n, expected in [(2, 1, 0, 2), (0, 1, 0, 2), (1, 0, 0, 0),
                                     (2, 1, 1, 0), (2, 2, 0, 2), (0, 2, 1, 0)]:
        a = f"Split(pad:0,flag:{states[2]},more:0,other:false)"
        b = f"Split(pad:{n},flag:{states[flag]},more:0,other:{states[other]})"
        for op in ("=", "!="):
            name = f"cmp{len(names)}"
            src += fn(len(names)+2, name, [], "logic", [f"return {a} {op} {b}"])
            names.append(name)
            answers.append(ok(2, expected if expected == 2 else expected ^ (op == "!=")))
    return src, names, answers


def cancel_before_send():
    # The recipient never arms or reads the channel. The sender cannot
    # finish its send before cancellation, regardless of timer ordering.
    decl, sample, _ = packet()
    child = fn(2, "writer", [("tx", "channel.send_end<Packet>"), ("x", "Packet")], RESULT, [
        "const committed value:propagate(channel.send(tx,x))", "return ok(x)"])
    body = fn(3, "drive", [("rx", "channel.receive_end<Packet>")],
              "result<result<Packet,task_reason<channel.error>>,task.start_error>", [
                  sample, "const h value:propagate(task.start(writer(x:sample,tx:channel.sender(rx))))",
                  "const first value:task.cancel(h)", "return ok(task.wait(h))"])
    return decl + child + body + fn(4, "main", [],
        "result<result<result<Packet,task_reason<channel.error>>,task.start_error>,channel.error>", [
            OPEN, "return ok(drive(rx:rx))"])


def relayed():
    decl, sample, _ = packet()
    worker = fn(2, "read0", [("x", "Packet")], "result<Packet,text>", ["return ok(x)"])
    relay = fn(3, "relay", [("h", "task<Packet,text>")],
               "result<Packet,task_reason<text>>", ["return task.wait(h)"])
    return decl + worker + relay + fn(4, "main", [],
        "result<result<Packet,task_reason<task_reason<text>>>,task.start_error>", [
            sample, "const h value:propagate(task.start(read0(x:sample)))",
            "const a value:propagate(task.start(relay(h:h)))", "return ok(task.wait(a))"])


def different_sizes():
    # Two open channels, a direct handoff, a nested function call and a
    # ticket coexist. A later scratch write must not mutate either value.
    decl, sample, _ = packet()
    return decl + fn(2, "send0", [("p", "Packet"), ("tx", "channel.send_end<Packet>")],
                     RESULT, ["const sent value:propagate(channel.send(tx,p))",
                              "return ok(record.copy(p,x14:unsigned<64>.of(27)))"]) + fn(
        3, "main", [], RESULT, [
            sample, "const narrow value:propagate(channel.open<unsigned<8>>())", OPEN, READY, SEND,
            "const rx2 value:propagate(channel.direct<Packet>())",
            match("task.start(send0(tx:channel.sender(rx2),p:record.copy(sample,x15:unsigned<64>.of(55))))",
                  ["return ok(sample)"], [
                      "const got value:propagate(channel.receive(rx2))",
                      "const rdy value:propagate(channel.arm(narrow))",
                      "const s value:propagate(channel.send(channel.sender(narrow),unsigned<8>.of(19)))",
                      "const small value:propagate(channel.receive(narrow))",
                      match("task.wait(h)", ["return ok(sample)"], [
                          "const before value:propagate(channel.receive(rx))",
                          "조건 값:((before = sample) 그리고 (got.x15 = 55) 그리고 (small = 19))"
                          "\n@-1 참일때\n@-1-1 return ok(done)\n@-2 거짓일때\n@-2-1 return ok(sample)"
                      ], "done", "err1")], "h")])


def simultaneous():
    # All context indexes, including the last one. Yield to the timer
    # during repeated full-width function calls and keep distinct results.
    decl, sample, base = packet()
    body = decl+fn(2, "echo", [("p", "Packet")], "Packet", ["return p"])
    answers, names = [], []
    for k in range(16):
        name = f"sim{k}"
        names.append(name)
        body += fn(3+k, name, [], "Packet", [
            sample, f"var keep type:Packet value:record.copy(sample,x15:unsigned<64>.of({k+1}))",
            "loop mode:times count:80\n@-1 set target:keep value:echo(p:keep)", "return keep"])
        answers.append(packed(1024, base % (1 << 960) | ((k+1) << 960)))
    return body, names, answers


def inspect_layout(info, *, scratch_limit=960):
    meta = info["records"]
    assert meta["format"] == "words/1" and 64 < meta["maxBits"] <= 1024
    assert 0 <= meta["scratchBytesPerTask"] <= scratch_limit <= 1024
    assert info["stackBytes"] >= 64*2032 + meta["scratchBytesPerTask"]
    end = info["channels"]["base"] + info["channels"]["bytes"]
    for name in ("tickets", "issues", "channelWords", "ticketWords"):
        row = meta[name] if name in meta else info.get(name)
        if not row:
            continue
        if name in meta:
            assert row["stride"] % 8 == 0 and row["bytes"] == 64*row["stride"]
        assert end <= row["base"]
        end = row["base"] + row["bytes"]
    assert end <= info["stackBase"] - 65544
    return meta["scratchBytesPerTask"], meta["channelWords"]["bytes"], meta["ticketWords"]["bytes"]


def measure(exe, home, qemu):
    """Compare 96 ordered pairs sent as two 64-bit values or one 128-bit value."""
    checksum = 0
    for i in range(96):
        checksum = (checksum*31+257*i+i+1) % 65521
    for direct in (False, True):
        for grouped in (False, True):
            name = ("direct" if direct else "open") + ("-pair" if grouped else "-scalar")
            src = home/(name+".omni")
            path = src.with_suffix(".elf")
            body = stream(96, grouped).replace("unsigned<16>", "unsigned<64>")
            if direct:
                body = body.replace("channel.open<", "channel.direct<")
            src.write_bytes(body.encode())
            assert run(exe, "run", src) == f"성공(성공(성공({checksum})))"
            info = json.loads(run(exe, "build", src, path, TARGET, "--task", "main",
                                  "--slice-us", 1000000, TRACE, "--stats"))
            check_image(path, info)
            lines = boot(qemu, path, b"", 0, options=ICOUNT, max_output=16384).decode().splitlines()
            assert f"OMNIS TASK 01 {ok(8, checksum)}" in lines
            row, = [s for s in lines if s.startswith("OMNIS CHANNEL ")]
            counts = [int(x, 16) for x in row.split()[2:]]
            n = 96 if grouped else 192
            assert counts[:5] == [1, 2, 0 if direct else n, n if direct else 0, n]
            table = inspect_layout(info)[1] if grouped else 0
            samples = [execution_counts(qemu, path, info, checksum) for _ in range(3)]
            print(json.dumps(dict(name=name, bytes=info["bytes"], sha256=info["sha256"],
                                  checksum=checksum, counts=counts, extraBytes=table, samples=samples)))


def suite(exe, home, qemu, demo):
    images = results = normal = 0

    def check(source, expected, names=("main",), *, values=None, layout=None, stats=None, us=100, preempt=False):
        nonlocal images, results, normal
        src = source
        dest = home / f"wide{images}.elf"
        if isinstance(src, str):
            src = dest.with_suffix(".omni")
            src.write_bytes(source.encode())
        original = digest(src)
        args = (TARGET, *request(names), "--slice-us", us, TRACE)
        info = json.loads(run(exe, "build", src, dest, *args, "--stats"))
        again = dest.with_suffix(".repeat.elf")
        assert json.loads(run(exe, "build", src, again, *args)) == {k: v for k, v in info.items() if k != "ranges"}
        assert digest(src) == original and digest(dest) == digest(again) == info["sha256"]
        assert [r["name"] for r in info["tasks"]] == list(names)
        assert len(names) == len(expected)
        images += 1
        if info["channels"]["sites"]:
            check_image(dest, info)
        allocation = inspect_layout(info)
        if layout is not None:
            assert allocation == layout, (allocation, layout)
        for i, (name, word) in enumerate(zip(names, expected)):
            if values is None:
                continue
            actual = run(exe, "run", src, name)
            if word.startswith("OK 10 "):
                rendered = read_word(info, i, int(word.split()[-1], 16))
                for _ in range(values[i]):
                    rendered = "성공("+rendered+")"
            else:
                rendered = values[i]
            assert actual == rendered, (src, name, actual, rendered)
            normal += 1
        if not qemu:
            return info
        lines = boot(qemu, dest, b"", 0, options=ICOUNT, max_output=32768).decode().splitlines()
        got = [s for s in lines if s.startswith("OMNIS TASK ")]
        assert got == [f"OMNIS TASK {i:02x} {x}" for i, x in enumerate(expected, 1)], (src, got, expected)
        results += len(got)
        if preempt:
            counters = [row.split()[3:] for row in lines if row.startswith("OMNIS SCHED ")]
            assert len(counters) == len(expected)
            assert all(len(pair) == 2 and min(int(n, 16) for n in pair) > 0 for pair in counters), counters
        if stats:
            line, = [s for s in lines if s.startswith("OMNIS CHANNEL ")]
            assert tuple(int(n, 16) for n in line.split()[2:7]) == stats, line
        if demo:
            print("일반 실행기 ·", actual)
            print("기기 응답 ·", got[0])
            print("복원한 조각 ·", read_word(info, 0, int(got[0].split()[-1], 16)))
            print("작업당 임시 공간 ·", allocation[0], "바이트")
        return info

    def many(case, values=None):
        src, names, expected = case
        check(src, expected, names, values=values)

    music = [packed(192, AUDIO)]
    check(MUSIC, music, ["주함수"], values=[2], layout=(16, 0, 0), stats=(1, 2, 0, 1, 1))
    if demo:
        return
    body = MUSIC.read_text(encoding="utf8")
    check(body.replace("직접열기", "열기"), music, ["주함수"], values=[2],
          layout=(16, 1024, 0), stats=(1, 2, 1, 0, 1))
    raw, package, obc = outputs(exe, home, "audio", body)
    assert run(exe, "run", obc) == run(exe, "run", MUSIC)
    ids = []
    for src in (raw, package):
        report = check(src, music, ["주함수"], values=[2])
        ids.append({x["name"]: x["id"] for item in report["records"]["types"] for x in (item, *item["fields"])})
    assert len(ids[0]) == len(set(ids[0].values())) == 7 and ids[0] == ids[1]

    for item, bits, value in [("unsigned<64>", 65, "unsigned<64>.of(0)"),
                              ("option<signed<64>>", 66, "some(signed<64>.of(0))")]:
        decl = f"1 record Packet\n1-1 field part type:{item}\n1-2 field extra type:boolean\n"
        src = decl + fn(2, "main", [], RESULT, [
            f"const sample value:Packet(part:{value},extra:true)", OPEN, READY, SEND, "return channel.receive(rx)"])
        check(src, [packed(bits, (1 << (bits-1)) | (bits-65))], values=[1])

    decl, sample, word = packet()
    sent = packed(1024, word)
    for after in (["return channel.receive(rx)"], [CLOSE, "return channel.recover(rx)"]):
        check(decl+fn(2, "main", [], RESULT, [sample, OPEN, READY, SEND, *after]),
              [sent], values=[1], layout=(120, 7680, 0), stats=(1, 1, 1, 0, 1))
    check(cancellation().replace(DECL, decl).replace(SAMPLE, sample), [sent], values=[3], stats=(1, 2, 1, 0, 1))
    check(decl+fn(2, "main", [], RESULT, [OPEN, CLOSE, "return channel.receive(rx)"]),
          ["FAIL 10 closed"], values=["실패(closed)"])
    for child in (True, False):
        check(arguments(child), [ok(8, 204)], values=["성공(성공(204))" if child else "성공(204)"],
              layout=(960, 0, 0))
    check(tickets(), [packed(1024, word % (1 << 960) | (11 << 960))], values=[2],
          layout=(120, 0, 8192))
    check(relayed(), [sent], values=[2], layout=(120, 0, 8192))
    for direct in (False, True):
        pending = cancel_before_send()
        if direct:
            pending = pending.replace("channel.open<", "channel.direct<")
        for us in (100, 1000000):
            check(pending, ["FAIL 10 INNER STOP cancelled"], values=["성공(성공(실패(작업중단(취소))))"],
                  stats=(1, 2, 0, 0, 0), layout=(120, 0 if direct else 7680, 8192), us=us)
    new = packed(1024, word % (1 << 896) | (27 << 896) | (55 << 960))
    for us in (100, 1000000):
        check(different_sizes(), [new], values=[1], layout=(120, 7680, 8192), us=us,
              stats=(3, 2, 2, 1, 3))

    # The ordinary runner has different capacity limits. Check the guest
    # against its specified limit of 64 independently of the host.
    check(pressure(), [ok(1, 1)], layout=(8, 512, 0), stats=(65, 1, 65, 0, 65), us=1000000)
    check(ticket_pressure(), [ok(8, sum(range(64))+11)], layout=(8, 0, 1024), us=1000000)
    src, names, answers = simultaneous()
    check(src, answers, names, values=[0]*16, layout=(120, 0, 0), preempt=True)
    many(optional(), [0]*6)
    case = three_valued()
    many(case, [("거짓", "참", "모름")[int(x[-1])] for x in case[2]])
    for kind in ("signed", "unsigned", "bits"):
        for start in range(0, 64, 8):
            many(crossing(start, kind))

    limit = decl+fn(2, "main", [], "Packet", [
        sample, *[f"const a{i} value:sample" for i in range(15)], "return a14"])
    src, dest = home/"excess.omni", home/"excess.elf"
    src.write_bytes(limit.encode())
    run(exe, "build", src, dest, TARGET, "--task", "main", error="E_VIRT_RECORD_FRAME")
    assert not dest.exists() and src.read_bytes() == limit.encode()
    assert (images, normal, results) == (49, 54, 440 if qemu else 0)
    print(f"큰 묶음 · 파일 {images}개 재현, 일반 실행 {normal}건, 호출 공간 초과 거부와 원본 보존, "
          + (f"가상 기기 결과 {results}개 대조" if qemu else "기기 미지정"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--qemu", type=Path)
    modes = cli.add_mutually_exclusive_group()
    modes.add_argument("--demo", action="store_true")
    modes.add_argument("--measure", action="store_true")
    modes.add_argument("--compare-fields", action="store_true")
    args = cli.parse_args()
    if (args.demo or args.measure or args.compare_fields) and not args.qemu:
        cli.error("--demo, --measure, --compare-fields에는 --qemu가 필요합니다.")
    with TemporaryDirectory() as folder:
        exe = args.exe.resolve(strict=True)
        qemu = args.qemu.resolve(strict=True) if args.qemu else None
        if args.compare_fields:
            # In the second order the low bit of Header.flag is at bit 63.
            compare_fields(exe, Path(folder), qemu, pad_bits=62)
        elif args.measure:
            measure(exe, Path(folder), qemu)
        else:
            suite(exe, Path(folder), qemu, args.demo)
