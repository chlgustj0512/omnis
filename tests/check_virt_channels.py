"""Compare the virt monitor with the interpreter and independent message oracles."""
import argparse
from itertools import product
import json
from pathlib import Path
import struct
from tempfile import TemporaryDirectory

from check_refactor import digest, run
from check_virt import BASE, EX, HEADER, TARGET
from check_virt_tasks import TRACE, machine, request
from test_channels import EXAMPLE, TX, fn, match, prog, programs
from virt_reuse_cases import check_reuse
from virt_roots_cases import check_roots, check_table, one_free
from virt_scope_cases import check_scopes, read_scope_trace
from virt_history_cases import check_history
from virt_ticket_cases import check_tickets, rejected
from virt_cancel_cases import check_cancel, check_cancel_slices, layers

CHAIN = EX / "systems/작업연결.omni"
REUSE = EX / "systems/작업재사용.omni"
KEEP = EX / "systems/작업유지.omni"
ARM = "const permitted value:propagate(channel.arm(rx))"
SEND = "const accepted value:propagate(channel.send(tx,false))"
CLOSE = "const closed0 value:propagate(channel.close(tx))"
CYCLE = "E_TASK_CYCLE"


def ok(tag, value):
    return f"OK {tag:02x} {value % (1<<64):016x}"


def ownership():
    worker = fn(1, "worker", [("tx", "channel.send_end<boolean>")],
                "result<boolean,channel.error>", ["return channel.send(tx,true)"])
    return worker + fn(2, "main", [], "result<boolean,channel.error>", [
        "const rx value:propagate(channel.open<boolean>())", "const tx value:channel.sender(rx)",
        match("task.start(worker(tx:tx))", ["return ok(false)"],
              ["const first value:propagate(channel.receive(rx))", "return channel.send(tx,first)"])])


# The child fills its local slot as a side effect of evaluating the outer
# send. The parent opens three endpoints first, so this send has to park.
# Re-evaluating its argument would block forever on the full local slot.
def nested_send():
    worker = fn(1, "worker", [("tx", "channel.send_end<boolean>")],
                "result<boolean,channel.error>", [
                    "const rx value:propagate(channel.open<boolean>())", ARM,
                    "return channel.send(tx,propagate(channel.send(channel.sender(rx),true)))"])
    return worker + fn(2, "main", [], "result<boolean,channel.error>", [
        "const rx value:propagate(channel.open<boolean>())",
        match("task.start(worker(tx:channel.sender(rx)))", ["return ok(false)"],
              [f"const extra{k} value:propagate(channel.open<boolean>())" for k in range(3)]
              + ["return channel.receive(rx)"])])


def peer(end, budget=""):
    # Synchronize via the first receive, never via a guessed number of timer ticks.
    sender = fn(1, "worker", [("tx", TX)], "result<boolean,text>", [
        match("channel.send(tx,unsigned<8>.of(9))", ['return err("send")'], end)])
    main = fn(2, "main", [], "result<unsigned<8>,channel.error>", [
        "const rx value:propagate(channel.open<unsigned<8>>())",
        match(f"task.start(worker(tx:channel.sender(rx)){budget})",
              ["return ok(unsigned<8>.of(0))"],
              ["const first value:propagate(channel.receive(rx))", "return channel.receive(rx)"])])
    return sender + main


def check_image(path, info):
    data = path.read_bytes()
    assert info["profile"] == "omnis-virt-channels/1"
    assert info["sha256"] == digest(path) and info["bytes"] == len(data)
    ch = info["channels"]
    assert info["contextBase"] + info["contextBytes"] == ch["base"]
    assert ch["base"] + ch["bytes"] <= info["stackBase"]
    assert (ch["capacity"], ch["taskCapacity"]) == (64, 16)
    assert (info["contextBytes"], ch["bytes"], ch["reuse"]) == (8192, 8320, "serial-and-scan/1")
    if "tickets" in info:
        t = info["tickets"]
        assert t == {"base": ch["base"]+ch["bytes"], "bytes": 4096, "capacity": 64}
        assert t["base"] + t["bytes"] <= info["stackBase"]
        assert all(task["result"] for task in info["tasks"])
    assert len({x["symbol"] for x in ch["literals"]}) == len(ch["literals"])
    sites = {s["pc"]: s for s in ch["sites"]}
    assert len(sites) == len(ch["sites"]) > 0
    # Check every ECALL in the complete user instruction region, including
    # any call that might be missing from the compiler's source map.
    calls = {pc for pc in range(info["userBase"], info["userEnd"], 4)
             if struct.unpack_from("<I", data, HEADER+pc-BASE)[0] == 0x73}
    assert calls == set(sites) | {info["userBase"], info["faultHandler"]}
    for pc, site in sites.items():
        row, = [r for r in info["ranges"] if r["start"] <= pc < r["end"]]
        assert row["kind"] == "statement"
        for key in ("id", "path", "line"):
            assert row.get(key) == site.get(key), (row, site)
    check_table(data, info, BASE-HEADER)
    return calls


def suite(exe, home, qemu, positions_only=False, cancel_slices=False):
    cases = programs()
    hashes = {p: digest(p) for p in (EXAMPLE, CHAIN, REUSE, KEEP)}
    total = denied = vm_cases = 0

    def check(source, vm, want, names=("main",), *, counters=None, trace=True, us=1000,
              preempt=False, retry=False, witness=None, waits=None, cycle=None, cancels=None, groups=None):
        nonlocal total, vm_cases
        total += 1
        if isinstance(source, str):
            src = home / f"src{total}.omni"
            src.write_bytes(source.encode())
        else:
            src = source
        before = digest(src)
        if vm is not None:
            vm_cases += 1
            if vm.startswith("E_"):
                run(exe, "run", src, error=vm)
            else:
                assert run(exe, "run", src) == vm, (total, vm)
        out = home / f"channel{total}.elf"
        args = [TARGET, *request(names), "--slice-us", us]
        if trace:
            args.append(TRACE)
        info = json.loads(run(exe, "build", src, out, *args, "--stats"))
        calls = check_image(out, info)
        copy = out.with_suffix(".repeat.elf")
        repeat = json.loads(run(exe, "build", src, copy, *args))
        assert repeat == {k: v for k, v in info.items() if k != "ranges"}
        assert digest(copy) == digest(out) and digest(src) == before
        if not qemu:
            return info
        error = want in (CYCLE, "E_ZERO_DIVIDE")
        lines, events = machine(qemu, out, 6 if error else 0)
        assert events and all((irq, why) == (1, 7) or
                              (irq, why) == (0, 8) and pc in calls for irq, why, pc in events)
        if groups is not None:
            groups(*read_scope_trace(lines, info, len(names)))
        if callable(want):
            # Determine the expected race winner from QEMU's own log
            # before inspecting the counters or the program result.
            want, cancels = want(info, events)
        if witness:
            witness(info, events)
        if preempt:
            frame = [r for r in info["ranges"] if r.get("function") == "값보내기"]
            assert any(irq and any(r["start"] <= pc < r["end"] for r in frame)
                       for irq, _, pc in events)
        if retry:
            sends = [s["pc"] for s in info["channels"]["sites"] if s["operation"] == "send"]
            visits = [pc for irq, _, pc in events if not irq and pc in sends]
            assert len(sends) == 2 and visits == [sends[0], sends[1], sends[1]]
        if want == CYCLE:
            expected = cycle or dict.fromkeys(range(1, len(names)+1))
            assert len(lines) == len(expected)
            for (slot, op), line in zip(expected.items(), lines, strict=True):
                prefix, pc = line.rsplit(" ", 1)
                assert prefix == f"OMNIS ERR E_TASK_CYCLE {slot:02x}"
                ops = (op,) if op else ("send", "receive")
                assert int(pc, 16) in {s["pc"] for s in info["channels"]["sites"] if s["operation"] in ops}
            return info
        if trace:
            counts = lines.pop().split()
            assert counts[:2] == ["OMNIS", "CHANNEL"] and len(counts) == 8
            actual = tuple(int(x, 16) for x in counts[2:])
            if waits is not None:
                assert "tickets" in info
                row = lines.pop().split()
                assert row[:2] == ["OMNIS", "WAIT"] and len(row) == 4
                reads, slept = (int(n, 16) for n in row[2:])
                # A reader can be cancelled at WAIT before its second visit.
                assert reads == waits[0] and slept <= reads + waits[2] + (cancels[2] if cancels else 0)
                if waits[1] is not None:
                    assert slept == waits[1], (total, slept, waits)
                sites = {s["pc"] for s in info["channels"]["sites"] if s["operation"] == "wait"}
                assert sum(not irq and pc in sites for irq, _, pc in events) == reads + slept + waits[2]
            if cancels is not None:
                assert waits is not None
                row = lines.pop().split()
                assert row[:2] == ["OMNIS", "CANCEL"]
                assert tuple(int(n, 16) for n in row[2:]) == cancels, (total, row, cancels)
                sites = {s["pc"] for s in info["channels"]["sites"] if s["operation"] == "cancel"}
                assert sites and sum(not irq and pc in sites for irq, _, pc in events) == cancels[0]
            if counters:
                assert actual[:5] == counters, (total, actual, counters)
                if counters[1] > len(names) and counters[4] > 1:
                    assert actual[5] > 0
        if want == "E_ZERO_DIVIDE":
            prefix, pc = lines[0].rsplit(" ", 1)
            assert prefix == "OMNIS TASK 01 ERR 0a"
            fault, = [r for r in info["ranges"] if r["start"] <= int(pc, 16) < r["end"]]
            assert fault["function"] == "worker" and fault["path"] == "1-3-2-1"
            assert lines[2] == "OMNIS TASK 02 " + ok(0, 19)
            return info
        if isinstance(want, str) and "TEXT " in want:
            prefix, literal = want.split("TEXT ", 1)
            t, = [x for x in info["channels"]["literals"] if x["text"] == literal]
            want = f'{prefix or "FAIL 08 "}TEXT {t["symbol"]:016x}'
        answers = [want] * len(names) if isinstance(want, str) else want
        assert len(answers) == len(names)
        for k, answer in enumerate(answers, 1):
            line = lines.pop(0)
            assert line == f"OMNIS TASK {k:02x} {answer}", (total, src, answer, line)
            if trace:
                assert lines.pop(0).startswith(f"OMNIS SCHED {k:02x} ")
        assert not lines
        return info

    if cancel_slices:
        assert qemu
        accepted, late = check_cancel_slices(check, ok)
        assert total == vm_cases == 80 and accepted + late == 20
        print(f"취소 순서 · 파일 {total}개 재현, 일반 실행 {vm_cases}건, QEMU 부팅 {total}건, "
              f"전환 간격 20종, 먼저 접수 {accepted}건, 완료 후 거절 {late}건 통과")
        return
    if positions_only:
        for missing in range(64):
            check(one_free(missing), "성공(참)", ok(1, 1), counters=(65, 1, 0, 0, 0))
        assert total == vm_cases == 64
        print(f"재사용할 자리 이동 · 파일 {total}개 재현, 일반 실행 {vm_cases}건, "
              + (f"QEMU 부팅 {total}건 통과" if qemu else "QEMU 미지정, 가상 기기 실행 미실시"))
        return

    # All five reachable cell states under each public buffered operation.
    ops = ["arm(rx)", "send(tx,true)", "receive(rx)", "close(rx)", "recover(rx)"]
    for state, outcomes in [
        ([], [True, CYCLE, CYCLE, True, "still_open"]),
        ([ARM], [True, True, CYCLE, True, "still_open"]),
        ([ARM, SEND], ["slot_full", CYCLE, False, True, "still_open"]),
        ([CLOSE], ["closed", "closed", "closed", False, "empty"]),
        ([ARM, SEND, CLOSE], ["closed", "closed", False, False, False]),
    ]:
        for op, answer in zip(ops, outcomes, strict=True):
            source = prog([*state, "return channel." + op])
            if answer == CYCLE:
                check(source, CYCLE, CYCLE)
            elif isinstance(answer, bool):
                check(source, "성공(참)" if answer else "성공(거짓)", ok(1, answer))
            else:
                check(source, f"실패({answer})", f"FAIL 01 {answer}")

    for case, want in [("direct-permit", "FAIL 01 direct_requires_receive"),
                       ("unknown", ok(2, 2)), ("wide", ok(9, (1 << 64)-1))]:
        check(*cases[case], want)
    for kind, expr, value, tag, word in [
        ("signed<13>", "signed<13>.of(-4096)", "-4096", 8, -4096),
        ("bits<5>", "0b10001", "0b10001", 132, 17),
    ]:
        check(prog([ARM, f"const sent value:propagate(channel.send(tx,{expr}))",
                    "return channel.receive(rx)"], item=kind, output=kind),
              f"성공({value})", ok(tag, word))
    check(prog([ARM, SEND, CLOSE, "const once value:propagate(channel.recover(rx))",
                "return channel.recover(rx)"]), "실패(empty)", "FAIL 01 empty")
    check(nested_send(), "성공(참)", ok(1, 1), counters=(5, 2, 2, 0, 1), retry=True)
    check(ownership(), "실패(wrong_owner)", "FAIL 01 wrong_owner")
    check(peer(['return err("failed")']), "실패(peer_failed)", "FAIL 09 peer_failed")
    check(peer(["loop mode:times count:500\n@-1 const f value:0", "return ok(true)"], ",100"),
          "실패(peer_limited)", "FAIL 09 peer_limited")
    check(peer(["return ok(true)"]), "실패(closed)", "FAIL 09 closed")
    check(peer(["return ok((17 % 0) = 0)"]) + fn(3, "next0", [], "integer", ["return 19"]),
          "E_ZERO_DIVIDE", "E_ZERO_DIVIDE", ("main", "next0"))
    check(prog(["return channel.receive(rx)"], mode="direct"), CYCLE, CYCLE, ("main",)*3)

    # A separate checksum for the entire ordered byte stream. Both producers
    # use arguments in a different order than their function declarations.
    checksum = 0
    for byte in range(256):
        checksum = (checksum*257 + byte) % 65521
    assert checksum == 62570
    root = ("주함수",)
    check(EXAMPLE, "성공(7)", ok(8, 7), root, counters=(1, 2, 2, 0, 2))
    check(*cases["direct"], ok(8, 7), root, counters=(1, 2, 0, 2, 2))
    check(EXAMPLE, None, ok(8, 7), root*8, counters=(8, 16, 16, 0, 16))
    check(EXAMPLE, None, ok(8, 7), root, trace=False)
    base = check(CHAIN, f"성공({checksum})", ok(8, checksum), root, counters=(2, 3, 256, 256, 512))
    for us in (100, 1000000):
        check(CHAIN, None, ok(8, checksum), root*5, us=us, counters=(10, 15, 1280, 1280, 2560))
    # The default example yields often enough to finish with no timer
    # interrupts. Force interrupts in a live child, not just in the roots.
    slow = CHAIN.read_text(encoding="utf8").replace(
        "1-5-1 상수 접수", "1-5-1 반복 방식:정해진횟수 횟수:64\n1-5-1-1 상수 여유 값:순번 + 1\n1-5-2 상수 접수"
    ).replace("1-5-2 바꾸기", "1-5-3 바꾸기")
    check(slow, f"성공({checksum})", ok(8, checksum), root*2, us=100,
          counters=(4, 6, 512, 512, 1024), preempt=True)
    package = home / "chain.ons"
    run(exe, "pack", package, CHAIN)
    packed = check(package, f"성공({checksum})", ok(8, checksum), root, counters=(2, 3, 256, 256, 512))
    assert all(s["id"] for s in packed["channels"]["sites"])
    # Packing assigns IDs and may reorder functions. Compare the original
    # statement within each function, not the resulting absolute addresses.
    def signatures(report):
        return sorted((r["function"], s["path"].split("-", 1)[1], s["operation"])
                      for s in report["channels"]["sites"] for r in report["ranges"]
                      if r["start"] <= s["pc"] < r["end"])

    assert signatures(base) == signatures(packed)
    assert {s["id"] for s in packed["channels"]["sites"]} <= {
        n["id"] for n in json.loads(package.read_bytes())["nodes"]}

    # Cover both link orderings, empty streams, and wrap at the byte boundary.
    # The expected counts include all roots, while the interpreter runs one.
    template = CHAIN.read_text(encoding="utf8")
    reads = 0
    lengths = (0, 1, 2, 7, 31, 255, 257, 1025)
    for index, (length, front, back) in enumerate(product(lengths, (False, True), (False, True))):
        code = template.replace("값:256", f"값:{length}")
        for name, initial, direct in [("앞쪽", "거짓", front), ("뒤쪽", "참", back)]:
            old = f"{name} 값:전파(통로열기(직접:{initial}))"
            assert code.count(old) == 1
            code = code.replace(old, old.replace(initial, "참" if direct else "거짓"))
        count = index % 5 + 1
        us = (100, 101, 333, 1000, 1000000)[count-1]
        expected = 0
        for seq in range(length):
            expected = (expected * 257 + seq % 256) % 65521
        items = length * count
        direct_count = items * (front + back)
        check(code, f"성공({expected})", ok(8, expected), root*count, us=us,
              counters=(2*count, 3*count, 2*items-direct_count, direct_count, 2*items))
        reads += 2 * items
    assert reads == 36474

    # Each cell must distinguish an occupied all-ones word from an error.
    # Exercise sign extension at the most negative value of every width.
    for kind in ("unsigned", "signed", "bits"):
        for start in range(1, 65, 8):
            functions, names, answers, ticket_functions = [], [], [], []
            for k, width in enumerate(range(start, start+8), 1):
                item = f"{kind}<{width}>"
                value = -(1 << (width-1)) if kind == "signed" else (1 << width)-1
                expr = bin(value) if kind == "bits" else f"{item}.of({value})"
                name = f"width{width}"
                functions.append(fn(k, name, [], f"result<{item},channel.error>", [
                    f"const rx value:propagate(channel.open<{item}>())",
                    "const tx value:channel.sender(rx)", ARM,
                    f"const sent value:propagate(channel.send(tx,{expr}))",
                    "return channel.receive(rx)"]))
                # The same word must also survive the producer's return,
                # completion table and two levels of checked result.
                ticket_functions.append(fn(2*k-1, f"make{width}", [], f"result<{item},text>",
                                           [f"return ok({expr})"]))
                ticket_functions.append(fn(2*k, name, [],
                                           f"result<result<{item},task_reason<text>>,task.start_error>", [
                    f"const h value:propagate(task.start(make{width}()))", "return ok(task.wait(h))"]))
                names.append(name)
                tag = {"bits": 127+width, "signed": 8, "unsigned": 9}[kind]
                answers.append(ok(tag, value))
            check("\n".join(functions), None, answers, names, counters=(8, 8, 8, 0, 8))
            check("\n".join(ticket_functions), None, answers, names, counters=(0, 16, 0, 0, 0),
                  waits=(8, None, 0), us=100)

    # Board capacities are intentionally separate from interpreter resources.
    check(*cases["many"], ok(8, 120), counters=(120, 1, 120, 0, 120))
    check_reuse(check, ok, REUSE)
    check_roots(check, ok)
    check_tickets(check, ok, home, exe, run)
    before_scope = total
    check_scopes(check, ok, home, exe, run)
    scope_cases = total - before_scope
    before_history = total
    check_history(check, ok)
    history_cases = total - before_history
    before_cancel = total
    check_cancel(check, ok, home, exe, run, cases)
    cancel_cases = total - before_cancel
    check(KEEP, "성공(62570)", ok(8, 62570), root, counters=(1, 2, 0, 256, 256))
    check(EXAMPLE, None, "TEXT 보낼 작업을 시작하지 못함", root*16, counters=(16, 16, 0, 0, 0))
    check(CHAIN, None, "TEXT 전달 작업 시작 실패", root*8, counters=(16, 16, 0, 0, 0))
    for fuel in ("-1", "4294967296"):
        denied_start = cases["dinner"][0].replace("보낼곳(받을끝)))", f"보낼곳(받을끝)),{fuel})")
        check(denied_start, '실패("보낼 작업을 시작하지 못함")', "TEXT 보낼 작업을 시작하지 못함",
              root, counters=(1, 1, 0, 0, 0))

    for source, why in [
        *rejected(),
        (prog(["return channel.send(rx,true)"]), "E_CHANNEL_TYPE"),
        (prog(["return channel.receive(tx)"]), "E_CHANNEL_TYPE"),
        (prog(["return channel.send(tx,3)"]), "E_CHANNEL_TYPE"),
        (prog(["return ok(true)"], item="integer"), "E_CHANNEL_TYPE"),
        (prog(["const forgotten value:channel.send(tx,true)", "return ok(true)"]), "E_UNHANDLED"),
        (cases["record-keeps-endpoint"][0], "E_VIRT_CHANNEL"),
        (fn(1, "main", [], "boolean", ["return task.cancel(1)"]), "E_TASK_TYPE"),
        (layers(17, True), "E_RV_DEPTH"),
    ]:
        bad = home / "bad.omni"
        bad.write_bytes(source.encode())
        out = home / "bad.elf"
        run(exe, "build", bad, out, TARGET, "--task", "main", error=why)
        assert not out.exists() and bad.read_bytes() == source.encode()
        denied += 1
    assert all(digest(p) == h for p, h in hashes.items())
    counts = total, vm_cases, denied, cancel_cases, scope_cases, history_cases
    assert counts == (316, 257, 12, 36, 64, 19), counts
    print(f"독립 연결 · 파일 {total}개 재현, 일반 실행 {vm_cases}건, 거부 {denied}건과 원본 보존, "
          + (f"QEMU 부팅 {total}건, 상태 전이 25건, 폭 경계 연결·작업표 각 192건, 검산 {checksum}, 전달 32조합 수신 {reads}건, 재사용 8건, 참조 보존 13건, 작업표 67건, 취소와 겹친 결과 {cancel_cases}건, 구역과 정리 {scope_cases}건, 문제 기록 재사용 {history_cases}건과 유지 대조 통과"
             if qemu else "QEMU 미지정, 가상 기기 실행 미실시"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--qemu", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--positions-only", action="store_true", help="64개 중 재사용할 자리 한 개를 옮겨 가며 검사")
    mode.add_argument("--cancel-slices", action="store_true", help="전환 간격에 따른 취소와 완료 순서 대조")
    args = parser.parse_args()
    if args.cancel_slices and not args.qemu:
        parser.error("--cancel-slices에는 --qemu가 필요합니다.")
    with TemporaryDirectory() as folder:
        suite(args.exe.resolve(strict=True), Path(folder),
              args.qemu.resolve(strict=True) if args.qemu else None, args.positions_only, args.cancel_slices)
