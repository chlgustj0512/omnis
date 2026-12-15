"""Exercise the virtual serial cable, including the time before the first byte."""
import argparse
import json
from pathlib import Path
import re
import struct
from tempfile import TemporaryDirectory

from check_refactor import digest, run
from check_virt import BASE, EX, HEADER, TARGET, boot
from check_virt_channels import check_image, ok
from check_virt_tasks import TRACE, request
from test_channels import RX, fn, match

EXAMPLE = EX / "systems/입력과계산.omni"
INPUT = "--uart-in"
READ = "세개읽기"
WORK = "별도계산"
ONE = "result<unsigned<8>,channel.error>"
IDLE = b"OMNIS UART IDLE\n"
# WFI may have no pending timer. Allow the guest to sleep until the cable wakes it.
ICOUNT = ("-icount", "shift=6,align=off,sleep=on")


def reader(rows, result=ONE, name="readone", kind=RX):
    return fn(1, name, [("wire", kind)], result, rows)


def stream(n):
    # Verify every byte and its position. A sum could miss permutations.
    return reader(["var count type:integer value:0",
                   f"loop mode:times count:{n}\n@-1 const received value:propagate(channel.receive(wire))"
                   "\n@-2 조건 값:(정수.넓히기(received) = (count % 256))"
                   "\n@-2-1 참일때\n@-2-1-1 set target:count value:count+1"
                   "\n@-2-2 거짓일때\n@-2-2-1 return ok(-1)", "return ok(count)"],
                  "result<integer,channel.error>") + fn(2, "sumall", [], "integer", [
        "var n type:integer value:1000", "var total type:integer value:0",
        "loop mode:while test:(n > 0)\n@-1 set target:total value:total+n\n@-2 set target:n value:n-1",
        "return total"])


def delegate(cancel=False, race=False):
    # The child gets the receiver explicitly and parks before its parent
    # continues (long slice). Cancel must remove the external wait as well.
    child = reader(["return channel.receive(wire)"], name="take")
    if race:
        rows = [match("task.start(take(wire:wire))", ["return ok(unsigned<8>.of(0))"],
                      [match("channel.receive(wire)",
                             [match("task.wait(h)", ["return ok(unsigned<8>.of(0))"],
                                    ["return err(reason)"], "item", "bad")],
                             ["return ok(v)"], "v", "reason")], "h")]
        return child + fn(2, "readone", [("wire", RX)], ONE, rows)
    rows = ["const h value:propagate(task.start(take(wire:wire)))"]
    if cancel:
        rows.append("const accepted value:task.cancel(h)")
    return child + fn(2, "readone", [("wire", RX)],
                      "result<result<unsigned<8>,task_reason<channel.error>>,task.start_error>",
                      [*rows, "return ok(task.wait(h))"])


CANCELLED = b"OMNIS GROUP 05 0000000000000002 0000000000000000 01 06 "


def after_cancel():
    # Wait for publication of the cancelled scope before injecting a byte.
    # Start enough children to reuse the previous reader's physical slot.
    child = reader(["return channel.receive(wire)"], name="take")
    work = fn(3, "later", [], "result<integer,text>", [
        "var i type:integer value:0", "loop mode:times count:5000\n@-1 set target:i value:i+1",
        "return ok(i)"])
    again = match("task.wait(other)", ["return ok(-2)"], ["set target:total value:total+v"])
    return child + fn(2, "readone", [("wire", RX)], "result<integer,task.start_error>", [
        "const h value:propagate(task.scope(take(wire:wire)))",
        "const accepted value:task.cancel(h)",
        "var total type:integer value:0",
        "loop mode:times count:17\n@-1 const other value:propagate(task.start(later()))\n@-2 "
        + again.replace("@", "@-2"),
        match("task.wait(h)", ["return ok(total)"], ["return ok(-1)"])]) + work


def reserved(n):
    # The argument deliberately dies immediately. Slot zero must still
    # never be reissued, even if no program endpoint keeps it live.
    opened = "channel.open<unsigned<8>>()"
    keep = [f"const c{i} value:propagate({opened})" for i in range(n)]
    use = [f"set target:valid value:propagate(channel.close(c{i})) and valid" for i in range(n)]
    return reader([*keep, f"const last value:propagate({opened})",
                   "var valid type:boolean value:true", *use,
                   "return ok(propagate(channel.close(last)) and valid)"],
                  "result<boolean,channel.error>")


def pressure():
    return reader(["loop mode:times count:256\n@-1 const local value:propagate(channel.open<unsigned<8>>())"
                   "\n@-2 const armed value:propagate(channel.arm(local))"
                   "\n@-3 const done value:propagate(channel.close(local))",
                   "return channel.receive(wire)"])


def check_irq(image, info, calls, data, qemu, marker, status, trace):
    log = image.with_suffix(".log")
    out = boot(qemu, image, data, status, options=(*ICOUNT, "-d", "int", "-D", log.name),
               wait_for=marker, max_output=16384)
    rows = out.decode("ascii").splitlines()
    events = [(int(a), int(b, 16), int(pc, 16)) for a, b, pc in re.findall(
        rb"async:([01]), cause:([0-9a-f]+), epc:0x([0-9a-f]+)", log.read_bytes())]
    assert events and all((irq, why) in ((1, 7), (1, 11)) and info["userBase"] <= pc < info["userEnd"]
                          or (irq, why) == (0, 8) and pc in calls for irq, why, pc in events)
    external = [pc for irq, why, pc in events if irq and why == 11]
    if trace and not status:
        uart, = [l for l in rows if l.startswith("OMNIS UART ") and not l.endswith(" IDLE")]
        total, interrupts, idle, errors = [int(s, 16) for s in uart.split()[2:]]
        consumed = 0 if marker == CANCELLED else len(data)
        assert (total, interrupts, errors) == (consumed, len(external), 0), rows
        assert rows.count(IDLE.decode().strip()) == int(idle > 0)
        if marker == IDLE:
            assert idle and rows[0] == IDLE.decode().strip()
        if marker == CANCELLED:
            assert not idle and not external
            assert "OMNIS CANCEL 0000000000000001 0000000000000001 0000000000000001" in rows
            assert "OMNIS WAIT 0000000000000012 0000000000000000" in rows
        channel, = [l for l in rows if l.startswith("OMNIS CHANNEL ")]
        opened, tasks, buffered, handoffs, reads, parks = [int(s, 16) for s in channel.split()[2:]]
        assert opened and tasks >= len(info["tasks"]) and buffered == 0
        assert handoffs == reads == consumed and parks >= consumed, rows
        if marker == CANCELLED:
            assert tasks == 19 and parks == 1
    elif not trace:
        assert all(row.startswith("OMNIS TASK ") for row in rows)
    return rows, events


def line_faults(path, info, qemu):
    """Inject the UART status result only in throw-away copies of the sample."""
    raw = path.read_bytes()
    limit = HEADER + info["userBase"] - BASE
    # Match LBU t1,5(t0) plus the different masks on the receive and
    # diagnostic output paths. Leave device access and all branches intact
    # except for the one simulated status read in each test image.
    def status_site(mask):
        index, = [j for j in range(HEADER, limit-4, 4)
                  if struct.unpack_from("<II", raw, j) == (0x0052c303, mask)]
        return index

    receive = status_site(0x01e37393)
    transmit = status_site(0x03e37313)
    count = 0
    for bit in (2, 4, 8, 16, 32):
        count += 1
        tx = bit == 32
        test = path.with_suffix(f".status{bit}.elf")
        code = bytearray(raw)
        # ADDI t1,x0,status. Data-ready plus each error, or TX-ready
        # plus overrun while sending the first diagnostic character.
        status = (32 | 2) if tx else (1 | bit)
        struct.pack_into("<I", code, transmit if tx else receive, (status << 20) | 0x313)
        test.write_bytes(code)
        if tx:
            assert boot(qemu, test, b"", 6, options=ICOUNT) == b""
            continue
        out = boot(qemu, test, b"A", 0, options=ICOUNT, wait_for=IDLE, max_output=2048)
        rows = out.decode("ascii").splitlines()
        assert "OMNIS TASK 01 FAIL 08 peer_failed" in rows
        assert "OMNIS TASK 02 OK 00 000000000007a314" in rows
        assert "OMNIS UART 0000000000000000 0000000000000000 0000000000000001 0000000000000001" in rows
    assert digest(path) == info["sha256"]
    return count


def suite(exe, home, qemu, demo=None):
    builds = boots = denied = 0
    original = digest(EXAMPLE)
    assert run(exe, "run", EXAMPLE) == "성공(4276803)"
    assert run(exe, "run", EXAMPLE, WORK) == "500500"

    def check(source, data, expected, *, args=(INPUT, "readone"), marker=b"", trace=True,
              us=1000000, witness=None, cycle=False):
        nonlocal builds, boots
        builds += 1
        path = home / f"uart{builds}.elf"
        if isinstance(source, str):
            src = path.with_suffix(".omni")
            src.write_bytes(source.encode())
        else:
            src = source
        before = digest(src)
        flags = [TARGET, *args, "--slice-us", us] + ([TRACE] if trace else [])
        report = json.loads(run(exe, "build", src, path, *flags, "--stats"))
        copy = path.with_suffix(".repeat.elf")
        repeat = json.loads(run(exe, "build", src, copy, *flags))
        assert repeat == {k: v for k, v in report.items() if k != "ranges"}
        assert digest(copy) == digest(path) and digest(src) == before
        roots = list(args[1::2])
        slot = args.index(INPUT)//2 + 1
        assert report["uartIn"] == dict(slot=slot, channel=0, irq=10, width=8, mode="direct")
        assert report["uartBlock"] == 0 and [t["name"] for t in report["tasks"]] == roots
        calls = check_image(path, report)
        # WFI must be present in monitor code, outside the user region.
        raw = path.read_bytes()[HEADER:]
        wfi, = [offset for offset in range(0, len(raw), 4)
                if struct.unpack_from("<I", raw, offset)[0] == 0x10500073]
        assert wfi < report["userBase"] - BASE
        if not qemu:
            return
        rows, events = check_irq(path, report, calls, data, qemu, marker, 6 if cycle else 0, trace)
        boots += 1
        if cycle:
            assert len(rows) == 1 and rows[0].startswith("OMNIS ERR E_TASK_CYCLE 01 "), rows
            assert int(rows[0].split()[-1], 16) in {s["pc"] for s in report["channels"]["sites"]}
            return
        results = [row for row in rows if row.startswith("OMNIS TASK ")]
        assert results == [f"OMNIS TASK {j:02x} {value}" for j, value in enumerate(expected, 1)], rows
        if witness:
            witness(report, events, rows)
        return report, rows, path

    def delayed(info, events, rows):
        rx, = [s["pc"] for s in info["channels"]["sites"]]
        # A request parked, then the other user took timer ticks and
        # completed before the host sent the first byte on the idle signal.
        calls = [pc for irq, why, pc in events if not irq]
        end = info["userBase"]
        assert calls == [rx, end, rx, rx, end]
        assert events[0] == (0, 8, rx)
        assert any(a and b == 7 for a, b, _ in events[:events.index((0, 8, end))])
        assert not any(a and b == 11 for a, b, _ in events)

    def progress(info, events, rows):
        # Work must actually finish before all reads. The external interrupt
        # must return the CPU to the interrupted computation, not consume its turn.
        first = events.index((0, 8, info["userBase"]))
        prior = events[:first]
        reads = sum(not a and b == 8 for a, b, _ in prior)
        assert 0 < reads < 256, reads
        assert any(a and b == 7 for a, b, _ in prior)
        assert any(a and b == 11 for a, b, _ in prior)

    sample = (INPUT, READ, "--task", WORK)
    data = b"ABC" if demo is None else demo
    packed = int.from_bytes(data, "big")
    result = check(EXAMPLE, data, [ok(8, packed), ok(0, 500500)], args=sample, marker=IDLE, us=100,
                   witness=delayed)
    if demo is not None:
        report, rows, _ = result
        print(f"입력 {data.hex(' ')} · 세개읽기 {packed:,} · 별도계산 500,500")
        print(f"기계어 {report['bytes']:,}바이트 · SHA-256 {report['sha256']}")
        print(*rows, sep="\n")
        return
    faults = line_faults(result[2], result[0], qemu) if qemu else 0
    check(EXAMPLE, b"\0\xff\0", [ok(0, 500500), ok(8, 0xff00)], args=("--task", WORK, INPUT, READ))
    check(EXAMPLE, b"xyz", [ok(8, 0x78797a)], args=(INPUT, READ), trace=False)
    check(stream(256), bytes(range(256)), [ok(8, 256), ok(0, 500500)],
          args=(INPUT, "readone", "--task", "sumall"), us=100, witness=progress)
    check(stream(4096), bytes(range(256))*16, [ok(8, 4096)], marker=IDLE)
    check(delegate(), b"\xff", [ok(9, 255)], marker=IDLE)
    check(delegate(cancel=True), b"", ["FAIL 09 STOP cancelled"])
    check(after_cancel(), b"!", [ok(8, 17*5000)], marker=CANCELLED)
    check(delegate(race=True), b"\x07", ["FAIL 09 wrong_owner"], marker=IDLE)
    check(reserved(62), b"", [ok(1, 1)])
    check(reserved(63), b"", ["FAIL 01 no_space"])
    check(pressure(), b"\0", [ok(9, 0)], marker=IDLE)
    check(reader(["return channel.send(channel.sender(wire),unsigned<8>.of(5))"],
                 "result<boolean,channel.error>"), b"", ["FAIL 01 wrong_owner"])
    check(reader(["return channel.arm(wire)"], "result<boolean,channel.error>"),
          b"", ["FAIL 01 direct_requires_receive"])
    check(reader(["const c value:propagate(channel.close(wire))", "return channel.receive(wire)"]),
          b"", ["FAIL 09 closed"])
    check(reader(["const ch value:propagate(channel.direct<unsigned<8>>())",
                  "return channel.receive(ch)"]), b"", [], cycle=True)

    def reject(src, args, code="E_ARGUMENT"):
        nonlocal denied
        bad = home / "denied.elf"
        before = digest(src)
        run(exe, "build", src, bad, TARGET, *args, error=code)
        assert not bad.exists() and digest(src) == before
        denied += 1

    reject(EXAMPLE, [INPUT, READ, INPUT, READ])
    reject(EXAMPLE, [INPUT, READ, "--uart-block", "1"])
    reject(EXAMPLE, [WORK, INPUT, READ])
    reject(EXAMPLE, [INPUT, READ, *request([WORK]*16)])
    reject(EXAMPLE, [INPUT, WORK], "E_VIRT_UART")
    reject(EXAMPLE, [INPUT, "연습입력"], "E_VIRT_UART")
    reject(EXAMPLE, ["--task", READ], "E_ENTRY")
    reject(EXAMPLE, [INPUT, "missing"], "E_NAME")
    for t in ["unsigned<8>", "channel.receive_end<signed<8>>", "channel.receive_end<unsigned<16>>"]:
        src = home / "type.omni"
        src.write_bytes(reader(["return 0"], "integer", kind=t).encode())
        reject(src, [INPUT, "readone"], "E_VIRT_UART")
    assert digest(EXAMPLE) == original
    assert (builds, denied, boots, faults) == (16, 11, 16 if qemu else 0, 5 if qemu else 0)
    print(f"직렬 입력 작업 · 파일 {builds}개 재현, 거부 {denied}건과 원본 보존, "
          + (f"QEMU 부팅 {boots}건과 장치 오류 모의 {faults}건, 지연 입력과 연속 수신, 취소와 작업 전환 통과"
             if qemu else "QEMU 미지정, 부팅 미실시"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--qemu", type=Path)
    parser.add_argument("--demo-hex", metavar="HEX", help="입력과계산 예제에 보낼 세 바이트의 16진수")
    args = parser.parse_args()
    data = None
    if args.demo_hex is not None:
        if not args.qemu:
            parser.error("--demo-hex에는 --qemu가 필요합니다.")
        try:
            data = bytes.fromhex(args.demo_hex)
        except ValueError:
            parser.error("--demo-hex에는 16진수로 세 바이트를 입력하세요.")
        if len(data) != 3:
            parser.error("--demo-hex에는 세 바이트가 필요합니다.")
    with TemporaryDirectory() as folder:
        suite(args.exe.resolve(strict=True), Path(folder),
              args.qemu.resolve(strict=True) if args.qemu else None, data)
