"""Validate RV64 raw serial data and the independent monitor diagnostic ring."""
import argparse
from itertools import accumulate
import json
from pathlib import Path
import socket
import struct
import subprocess
from tempfile import TemporaryDirectory

from check_refactor import digest, run
from check_virt import BASE, EX, HEADER, TARGET, boot
from check_virt_channels import check_image, ok
from check_virt_input import ICOUNT
from check_virt_tasks import TRACE, request
from test_channels import RX, TX, fn, match

EXAMPLE = EX / "systems/누적값응답.omni"
SAMPLE = ("--uart-io", "누적응답")
B = "result<boolean,channel.error>"
IO = ("--uart-io", "exchange")
OUT = ("--uart-out", "publish")
IN = ("--uart-in", "collect")
SEND = "channel.send(wire,unsigned<8>.of(37))"


def packet(n):
    return fn(1, "publish", [("wire", TX)], B, [
        "var i type:integer value:0", f"loop mode:times count:{n}\n@-1 const b value:무부호정수<8>.순환(i)"
        "\n@-2 const sent value:propagate(channel.send(wire,b))\n@-3 set target:i value:i+1",
        "return ok(true)"])


def copy_bytes(n, extra=()):
    return fn(1, "exchange", [("input0", RX), ("output0", TX)], B, [
        *extra, f"loop mode:times count:{n}\n@-1 const b value:propagate(channel.receive(input0))\n"
        "@-2 const sent value:propagate(channel.send(output0,b))", "return ok(true)"])


def split(n):
    return packet(n) + fn(2, "collect", [("wire", RX)], "result<integer,channel.error>", [
        "var i type:integer value:0", f"loop mode:times count:{n}\n@-1 const b value:propagate(channel.receive(wire))\n"
        "@-2 조건 값:(정수.넓히기(b) = (255 - (i % 256)))\n@-2-1 참일때\n@-2-1-1 set target:i value:i+1"
        "\n@-2-2 거짓일때\n@-2-2-1 return ok(-1)", "return ok(i)"])


def output(*rows):
    return fn(1, "publish", [("wire", TX)], B, list(rows))


def capacity(n):
    # Even when both device handles die immediately, exactly 62 slots remain.
    keep = [f"const c{i} value:propagate(channel.open<unsigned<8>>())" for i in range(n)]
    close = [f"set target:valid value:propagate(channel.close(c{i})) and valid" for i in range(n)]
    return fn(1, "exchange", [("input0", RX), ("output0", TX)], B,
              [*keep, "var valid type:boolean value:true", *close, "return ok(valid)"])


def local_channels():
    # Neither device slot may be issued as an ordinary channel.
    return copy_bytes(1, ["loop mode:times count:256\n@-1 const ch value:propagate(channel.open<unsigned<8>>())"
                          "\n@-2 const on0 value:propagate(channel.arm(ch))"
                          "\n@-3 const sent0 value:propagate(channel.send(channel.sender(ch),unsigned<8>.of(9)))"
                          "\n@-4 const val0 value:propagate(channel.receive(ch))"])


def delegate(cancel=False):
    child = fn(1, "produce", [("wire", TX)], B, [f"return {SEND}"])
    rows = ["const h value:propagate(task.start(produce(wire:wire)))"]
    if cancel:
        rows.append("const cancelled value:task.cancel(h)")
    return child + fn(2, "publish", [("wire", TX)],
                      "result<result<boolean,task_reason<channel.error>>,task.start_error>",
                      [*rows, "return ok(task.wait(h))"])


def rollover():
    # Each admission and publication adds diagnostic text, never data.
    worker = fn(1, "part", [], "result<integer,text>", ["return ok(7)"])
    check = match("task.wait(h)", ["return ok(false)"], ["continue"])
    return worker + fn(2, "publish", [("wire", TX)], B, [
        "loop mode:times count:600\n@-1 " +
        match("task.scope(part())", ["return ok(false)"], [check], "h", "bad").replace("@", "@-1"),
        f"return {SEND}"])


def capture(qemu, image, info, data, interactive):
    # The serial cable carries bytes only. QMP reads just the published
    # diagnostic buffer from the stopped, disposable test guest.
    desc = info["uartOut"]["diagnostics"]
    assert desc["format"] == "ring/1" and desc["capacity"] == 65536
    assert desc["base"] + 8 + desc["capacity"] == info["stackBase"]
    dump = image.with_suffix(".ring")
    with socket.socket() as cable, socket.socket() as control:
        for sock in (cable, control):
            sock.bind(("127.0.0.1", 0))
            sock.listen(1)
            sock.settimeout(10)
        command = [qemu, "-machine", "virt", "-accel", "tcg", "-m", "64M", "-smp", "1",
                   "-bios", "none", "-kernel", image.name, "-display", "none", "-monitor", "none",
                   "-chardev", f"socket,id=uart,host=127.0.0.1,port={cable.getsockname()[1]},nodelay=on",
                   "-serial", "chardev:uart", "-nic", "none", "-no-reboot", "-no-shutdown",
                   "-S", "-qmp", f"tcp:127.0.0.1:{control.getsockname()[1]}", *ICOUNT]
        with subprocess.Popen(command, cwd=image.parent, stdin=subprocess.DEVNULL,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            try:
                with cable.accept()[0] as uart, control.accept()[0] as qmp:
                    uart.settimeout(12)
                    qmp.settimeout(12)
                    with qmp.makefile("rb") as reply:
                        def read_packet():
                            item = json.loads(reply.readline())
                            assert "error" not in item, item
                            return item

                        def send(command, **params):
                            obj = {"execute": command, "arguments": params}
                            qmp.sendall(json.dumps(obj).encode() + b"\r\n")

                        hello = read_packet()
                        assert "QMP" in hello
                        send("qmp_capabilities")
                        response = read_packet()
                        assert "return" in response
                        send("cont")
                        payload = bytearray()
                        if interactive:
                            # Do not supply the next request until we have an answer.
                            for byte in data:
                                uart.sendall(bytes([byte]))
                                value = uart.recv(1)
                                assert value
                                payload.extend(value)
                        elif data:
                            uart.sendall(data)
                        while read_packet().get("event") != "STOP":
                            pass
                        send("pmemsave", val=desc["base"], size=desc["capacity"]+8, filename=dump.name)
                        response = read_packet()
                        assert "return" in response
                        send("quit")
                        while True:
                            try:
                                block = uart.recv(4096)
                            except ConnectionResetError:
                                break
                            if not block:
                                break
                            payload.extend(block)
                            assert len(payload) <= 65536
                proc.wait(timeout=5)
            finally:
                if proc.poll() is None:
                    proc.kill()
                stdout, stderr = proc.communicate()
            assert not stdout and not stderr, (stdout, stderr)
    raw = dump.read_bytes()
    assert len(raw) == desc["capacity"] + 8
    length = int.from_bytes(raw[:8], "little")
    ring = raw[8:]
    start = length % len(ring)
    buf = ring[:length] if length <= len(ring) else ring[start:] + ring[:start]
    return bytes(payload), length, buf.decode("ascii").splitlines()


def simulated_status(image, report, scenario):
    """Simulate initial readiness or an unavailable transmitter in a private copy."""
    assert scenario in ("busy", "stalled", "offer_error", "irq_error")
    # A ready TX plus RX overrun, or an initially busy TX on every send.
    status = 34 if scenario == "offer_error" else 0
    code = bytearray(image.read_bytes())
    limit = HEADER + report["userBase"] - BASE
    # LBU s7,5(t0) and ANDI t1,s7,mask, in the monitor's fast send path.
    mask = 0x01ebf313 if "uartIn" in report else 0x020bf313
    pos, = [j for j in range(HEADER, limit-4, 4)
            if struct.unpack_from("<II", code, j) == (0x0052cb83, mask)]
    struct.pack_into("<I", code, pos, (status << 20) | 0xb93)  # ADDI s7,x0,status
    if scenario == "irq_error":
        # In the interrupt path, both directions are signalled. A persistent
        # RX fault must not drop pending TX bytes or re-close the reader.
        assert "uartIn" in report
        irq, = [j for j in range(HEADER, limit-4, 4)
                if struct.unpack_from("<II", code, j) == (0x0052cb83, 0x028cbb03)]
        struct.pack_into("<I", code, irq, (34 << 20) | 0xb93)
    if scenario == "stalled":
        # No THRE notification yet. Keep the sender parked until its parent
        # cancels it. Only suppress the TX bit in the two copies of vu_listen.
        assert "uartIn" not in report and status == 0
        arm = [j for j in range(HEADER+8, limit, 4)
               if struct.unpack_from("<III", code, j-8) == (0x0202b383, 0x00038463, 0x00230313)]
        assert len(arm) == 2
        for j in arm:
            struct.pack_into("<I", code, j, 0x00030313)  # ADDI t1,t1,0
    copy = image.with_suffix(f".{scenario}.elf")
    copy.write_bytes(code)
    assert digest(image) == report["sha256"]
    return copy


def suite(exe, home, qemu, demo=None):
    builds = boots = denied = simulations = 0
    before = digest(EXAMPLE)
    assert run(exe, "run", EXAMPLE) == "성공(참)"
    success = ok(1, 1)

    def check(source, flags, data, expected, *, status=0, results=(success,), trace=True,
              simulated=None, interactive=False, wrapped=False, us=1000000):
        nonlocal builds, boots, simulations
        builds += 1
        path = home / f"serial{builds}.elf"
        src = source
        if isinstance(source, str):
            src = path.with_suffix(".omni")
            src.write_bytes(source.encode())
        original = digest(src)
        args = [TARGET, *flags, "--slice-us", us] + ([TRACE] if trace else [])
        report = json.loads(run(exe, "build", src, path, *args, "--stats"))
        other = path.with_suffix(".repeat.elf")
        repeat = json.loads(run(exe, "build", src, other, *args))
        assert repeat == {k: v for k, v in report.items() if k != "ranges"}
        assert digest(other) == digest(path) and digest(src) == original
        check_image(path, report)
        assert report["uartBlock"] == 0
        assert [t["name"] for t in report["tasks"]] == list(flags[1::2])
        rx = next((i for i, k in enumerate(flags[::2], 1) if k in ("--uart-in", "--uart-io")), 0)
        tx, = [i for i, k in enumerate(flags[::2], 1) if k in ("--uart-out", "--uart-io")]
        if rx:
            assert report["uartIn"] == dict(slot=rx, channel=0, irq=10, width=8, mode="direct")
        else:
            assert "uartIn" not in report
        log = dict(format="ring/1", base=report["stackBase"]-65544, capacity=65536)
        assert report["uartOut"] == dict(slot=tx, channel=int(bool(rx)), irq=10, width=8, mode="direct",
                                         exit=dict(ok=0, failure=1, fault=6), diagnostics=log)
        assert report["channels"]["base"] + report["channels"]["bytes"] <= log["base"]
        if simulated is not None:
            path = simulated_status(path, report, simulated)
            simulations += 1
        if not qemu:
            return
        # One boot checks the actual process status. A second stops the guest
        # at shutdown for diagnostic inspection, without writing to the cable.
        out = boot(qemu, path, data, status, options=ICOUNT, max_output=len(expected)+256)
        assert out == expected, (path, out[:80])
        out, size, rows = capture(qemu, path, report, data, interactive)
        boots += 2
        assert out == expected and (size > 65536) == wrapped, (path, size, out[:80])
        if not results:
            assert len(rows) == 1 and rows[0].startswith("OMNIS ERR E_TASK_CYCLE 01 ")
            assert int(rows[0].split()[-1], 16) in {s["pc"] for s in report["channels"]["sites"]}
            return
        tasks = [s for s in rows if s.startswith("OMNIS TASK ")]
        assert len(tasks) == len(results), tasks
        for k, (row, want) in enumerate(zip(tasks, results), 1):
            if want == "ERR 0a":
                pc = int(row.split()[-1], 16)
                assert report["userBase"] <= pc < report["userEnd"]
                want += f" {pc:016x}"
            assert row == f"OMNIS TASK {k:02x} {want}", row
        if trace:
            tx_rows = [s for s in rows if s.startswith("OMNIS TX ")]
            assert tx_rows == [f"OMNIS TX {len(expected):016x}"]
            summary, = [s for s in rows if s.startswith("OMNIS CHANNEL ")]
            parks = int(summary.split()[-1], 16)
            if simulated == "busy":
                assert parks == len(data) + len(expected), rows
            elif simulated == "stalled":
                assert parks == 1, rows
            elif simulated == "offer_error":
                assert parks == 0, rows
            elif simulated == "irq_error":
                assert len(expected) <= parks <= len(expected) + 1, rows
            if rx:
                uart, = [s for s in rows if s.startswith("OMNIS UART ") and not s.endswith(" IDLE")]
                total, _, _, errors = [int(s, 16) for s in uart.split()[2:]]
                assert total == len(data) and errors == int(simulated in ("offer_error", "irq_error")), rows
        else:
            assert tasks == rows
        return report, rows, out

    def example(data, **options):
        prefix = bytes([len(data)])
        expected = prefix + bytes(v % 256 for v in accumulate(data))
        return check(EXAMPLE, SAMPLE, prefix+data, expected, interactive=True, **options)

    sample = example(demo if demo is not None else bytes([12, 7, 5]))
    if demo is not None:
        report, rows, out = sample
        print(f"개수 {len(demo)} · 입력 {demo.hex(' ')} · 실제 응답(개수 포함) {out.hex(' ')}")
        print(f"기계어 {report['bytes']:,}바이트 · SHA-256 {report['sha256']}")
        print("분리된 진단 기록", *rows, sep="\n")
        return
    example(b"", trace=False)
    example(bytes([255, 1, 0, 254, 3]))
    binary = bytes(range(256))
    check(packet(4096), OUT, b"", binary*16)
    check(copy_bytes(4096), IO, binary*16, binary*16)
    marker = b"\x00OMNIS TASK 01 FAIL 01 closed\n\xff"
    check(copy_bytes(len(marker)), IO, marker, marker, trace=False)
    check(split(256), IN+OUT, binary[::-1], binary, results=(ok(8, 256), success), us=100)
    check(split(256), OUT+IN, binary[::-1], binary, results=(success, ok(8, 256)), us=100)
    compute = fn(2, "compute", [], "integer", ["return 17"])
    check(copy_bytes(1)+compute, ("--task", "compute", *IO), b"Y", b"Y", results=(ok(0, 17), success))
    check(capacity(62), IO, b"", b"")
    check(capacity(63), IO, b"", b"", status=1, results=("FAIL 01 no_space",))
    check(local_channels(), IO, b"Q", b"Q")
    check(delegate(), OUT, b"", b"%")
    check(delegate(cancel=True), OUT, b"", b"%", status=1, results=("FAIL 01 STOP cancelled",))
    check(delegate(cancel=True), OUT, b"", b"", status=1, results=("FAIL 01 STOP cancelled",),
          simulated="stalled")
    check(rollover(), OUT, b"", b"%", wrapped=True)
    first = f"const sent value:propagate({SEND})"
    check(output(first, "return ok(false)"), OUT, b"", b"%", results=(ok(1, 0),))
    check(output(first, "const closed value:propagate(channel.close(wire))", f"return {SEND}"),
          OUT, b"", b"%", status=1, results=("FAIL 01 closed",))
    fake = "const x value:propagate(channel.send(channel.sender(input0),unsigned<8>.of(90)))"
    check(copy_bytes(1, [fake]), IO, b"", b"", status=1, results=("FAIL 01 wrong_owner",))
    fault = output(first, "var k type:integer value:(42 % 0)", "return ok(true)")
    closed = fn(2, "bad", [], B, ["const c value:propagate(channel.direct<unsigned<8>>())",
                                "const g value:propagate(channel.close(c))",
                                "return channel.send(channel.sender(c),unsigned<8>.of(1))"])
    check(fault+closed, (*OUT, "--task", "bad"), b"", b"%", status=6, results=("ERR 0a", "FAIL 01 closed"))
    check(output("const ch value:propagate(channel.direct<unsigned<8>>())",
                 "const wait0 value:propagate(channel.receive(ch))", "return ok(true)"),
          OUT, b"", b"", status=6, results=())
    check(packet(256), OUT, b"", binary, simulated="busy")
    check(split(256), IN+OUT, binary[::-1], binary, results=(ok(8, 256), success), simulated="busy")
    check(delegate(), OUT, b"", b"%", simulated="busy")
    # TX ready and RX overrun together, before a reader has even parked.
    initial = "const start0 value:propagate(channel.send(output0,unsigned<8>.of(77)))"
    check(copy_bytes(1, [initial]), IO, b"", b"M", simulated="offer_error",
          status=1, results=("FAIL 01 peer_failed",))

    check(split(8), IN+OUT, b"", bytes(range(8)), simulated="irq_error",
          status=1, results=("FAIL 08 peer_failed", success))

    def reject(flags, error="E_ARGUMENT", src=EXAMPLE):
        nonlocal denied
        bad = home / "denied.elf"
        original = digest(src)
        run(exe, "build", src, bad, TARGET, *flags, error=error)
        assert not bad.exists() and digest(src) == original
        denied += 1

    for flags in [OUT+OUT, SAMPLE+IN, IN+SAMPLE, OUT+SAMPLE, SAMPLE+OUT, SAMPLE+SAMPLE,
                  (*SAMPLE, "--uart-block", "1"), ("주함수", *SAMPLE), (*SAMPLE, *request(["주함수"]*16))]:
        reject(flags)
    reject(("--uart-io", "주함수"), "E_VIRT_UART")
    reject(("--uart-out", "누적응답"), "E_VIRT_UART")
    reject(("--uart-out", "missing"), "E_NAME")
    for kinds in [(RX,), ("channel.send_end<signed<8>>",), ("channel.send_end<unsigned<16>>",),
                  (TX, RX), (RX, RX), (TX, TX)]:
        src = home / "invalid.omni"
        params = [(f"p{k}", t) for k, t in enumerate(kinds)]
        src.write_bytes(fn(1, "test", params, "integer", ["return 0"]).encode())
        reject(("--uart-out" if len(kinds) == 1 else "--uart-io", "test"), "E_VIRT_UART", src)
    assert digest(EXAMPLE) == before
    assert (builds, denied, simulations, boots) == (26, 18, 6, 52 if qemu else 0)
    print(f"직렬 송수신 · 파일 {builds}개 재현, 거부 {denied}건과 원본 보존, "
          + (f"QEMU 부팅 {boots}건(상태 모의 {simulations}개 포함), 실제 바이트와 진단 기록 분리 확인"
             if qemu else "QEMU 미지정, 부팅 미실시"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--qemu", type=Path)
    parser.add_argument("--demo-hex", metavar="HEX", help="누적값응답 예제에 보낼 0~255바이트의 16진수")
    args = parser.parse_args()
    data = None
    if args.demo_hex is not None:
        if not args.qemu:
            parser.error("--demo-hex에는 --qemu가 필요합니다.")
        try:
            data = bytes.fromhex(args.demo_hex)
        except ValueError:
            parser.error("--demo-hex에는 16진수 바이트를 입력하세요.")
        if len(data) > 255:
            parser.error("개수 한 바이트로 표현할 수 있는 값은 최대 255개입니다.")
    with TemporaryDirectory() as folder:
        suite(args.exe.resolve(strict=True), Path(folder),
              args.qemu.resolve(strict=True) if args.qemu else None, data)
