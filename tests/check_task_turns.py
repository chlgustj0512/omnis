"""Distinguish ordered transfers from order-dependent cancellation races."""
import argparse
from collections import Counter
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import ROOT, digest, run
from check_virt import TARGET
from check_virt_channels import nested_send, ok
from check_virt_tasks import TRACE, machine, request
from test_channels import RX, TX, call, check_trace, choose, fn, match, prog, programs
from test_tasks import WORK
from source_fixture import fixed_id, pin
from test_channel_records import DECL, OPEN, READY, SAMPLE
from test_chunk_budget import cancel_parked_reader, retained
from virt_ticket_cases import channel_wait

QUANTUM = "--task-quantum"
SLICES = (1, 2, 3, 7, 13, 31, 32, 33, 97, 16000000)
N = 173
FIRST = 37
TOTAL = N * (N + 1) // 2
EXPECTED = f"성공(성공({TOTAL + FIRST}))"


def transfer(direct, check_reason=False):
    # One sender and a completely independent computation. A separate
    # rendezvous proves the first message has committed in either mode.
    # There is no permit for the second send, even with a very long turn.
    counter = fn(1, "count0", [], "result<integer,text>", [
        "var k type:integer value:0", "var total type:integer value:0",
        f"loop mode:times count:{N}\n@-1 set target:k value:k+1\n@-2 set target:total value:total+k",
        "return ok(total)"])
    sender = fn(2, "sender0", [("tx", TX), ("ack", TX)], "result<boolean,channel.error>", [
        f"const sent value:propagate(channel.send(tx,unsigned<8>.of({FIRST})))",
        "const notified value:propagate(channel.send(ack,unsigned<8>.of(1)))",
        "return channel.send(tx,unsigned<8>.of(99))"])
    stopped = fn(3, "stopped0", [("h", "task<boolean,channel.error>")], "boolean", [
        "대조 값:task.wait(h)\n@-1 경우 패턴:실패(작업중단(why))\n@-1-1 return task.cancelled(why)"
        "\n@-2 경우 패턴:실패(실행실패(e))\n@-2-1 return false\n@-3 경우 패턴:성공(x)\n@-3-1 return false"])
    read = fn(4, "read0", [("h", "task<integer,text>")], "integer", [
        match("task.wait(h)", ["return -1"], ["return v"])])
    after = [
        "const cancelled value:task.cancel(worker)",
        "const stopped value:stopped0(h:worker)",
        "const repeat0 value:stopped0(h:worker)",
        "const a value:read0(h:other)",
        "const b value:read0(h:other)"]
    condition = ('channel.error_code(empty0) = "empty" 그리고 cancelled 그리고 stopped '
                 f"그리고 repeat0 그리고 (a = b) 그리고 (a = {TOTAL})"
                 f" 그리고 (integer.widen(signal0) = 1) 그리고 (integer.widen(first) = {FIRST})")
    if check_reason:
        condition += ' 그리고 (channel.error_code(why0) = "peer_cancelled")'
    verified = choose(condition, "return ok(a+integer.widen(first))", "return ok(-5)")
    if check_reason:
        verified = match("channel.receive(rx)", [verified], ["return ok(-7)"], "late", "why0")
    # Keep the buffered value in its closed cell until the sibling has
    # actually completed. The direct value is kept in a local instead.
    once = match("channel.recover(rx)", [verified], ["return ok(-6)"], "duplicate", "empty0")
    finish = after + ([once] if direct else [
        match("channel.recover(rx)", ["return ok(-4)"], [once], "first", "lost")])
    controller = fn(5, "control", [("rx", RX), ("ack", RX)], "result<integer,task.start_error>", [
        "const other value:propagate(task.start(count0()))",
        "const worker value:propagate(task.start(sender0(tx:channel.sender(rx),ack:channel.sender(ack))))",
        match("channel.receive(rx)" if direct else "channel.arm(rx)", ["return ok(-2)"], [
            match("channel.receive(ack)", ["return ok(-3)"], finish, "signal0", "unconfirmed")
        ], "first" if direct else "armed", "unready")])
    root = fn(6, "main", [], "result<result<integer,task.start_error>,channel.error>", [
        f"const rx value:propagate(channel.{'direct' if direct else 'open'}<unsigned<8>>())",
        "const ack value:propagate(channel.direct<unsigned<8>>())", "return ok(control(rx:rx,ack:ack))"])
    return counter + sender + stopped + read + controller + root


def program(exe, home, name, source):
    src = home / f"{name}.omni"
    src.write_text(pin(source, "turns/" + name, 0, True), encoding="utf8")
    package, image = src.with_suffix(".ons"), src.with_suffix(".obc")
    run(exe, "pack", package, src)
    run(exe, "build", package, image)
    return src, package, image


def trace(exe, path, *args, error=None):
    return [json.loads(line) for line in call(exe, "trace-tasks", path, *args, error=error).splitlines()]


def by_id(rows, ids):
    # Packaging may change document order. Compare a resume point by its
    # stable source ID and instruction offset, never its display number.
    sites = {}
    for row in rows:
        if row["event"] == "site":
            assert row["id"] in ids and row["site"] not in sites
            sites[row["site"]] = row["id"]
        elif "site" in row:
            assert row["depth"] > 0 and row["pc"] >= 0
            yield dict(row, site=sites[row["site"]])
        else:
            yield row


def ordered(exe, paths, direct):
    ids = {node["id"] for node in json.loads(paths[1].read_bytes())["nodes"]}
    hashes = list(map(digest, paths))
    results = []
    default = trace(exe, paths[0])
    assert default[-1]["value"] == EXPECTED
    for q in SLICES:
        args = (QUANTUM, str(q))
        reference = None
        for path in paths:
            assert run(exe, "run", path, *args) == EXPECTED
            events = list(by_id(trace(exe, path, "--turns", *args), ids))
            if reference is None:
                reference = events
            assert events == reference, (q, path)
        assert events[0] == dict(event="schedule", scheduled=True, quantum=q)
        turns = [e for e in events if e["event"] == "turn"]
        result = events[-1]
        assert result["value"] == EXPECTED and result["started"] == 2
        assert len(turns) == result["turns"]
        assert sum(t["dispatches"] for t in turns) == result["dispatches"]
        for i, t in enumerate(turns, 1):
            assert t["turn"] == i and 0 <= t["dispatches"] <= q
            if t["state"] == "yield":
                assert t["dispatches"] == q and "site" in t
        assert {t["actor"] for t in turns} == {0, 1, 2}
        if q == 1:
            assert {t["actor"] for t in turns if t["state"] == "yield"} == {0, 1, 2}
            assert max(t.get("depth", 0) for t in turns) >= 3
        compact = [e for e in events[1:] if e["event"] != "turn"]
        if q == 32:
            assert compact[:-1] == default[:-1]
            assert compact[-1] == dict(default[-1], dispatches=result["dispatches"])
        check_trace(compact)
        names = [r["event"] for r in compact]
        assert [e["ticket"] for e in compact if e["event"] == "read"] == [2, 2, 1, 1]
        assert [(e["event"], e["actor"]) for e in compact if e["event"] in ("done", "cancelled")
                and e["actor"] == 2] == [("cancelled", 2)]
        assert names.count("cancel") == names.count("done") == 1
        assert names.index("cancel") < names.index("cancelled")
        assert [r["channel"] for r in compact if r["event"] == "channel-handoff"] == ([1, 2] if direct else [2])
        assert names.index("channel-read", names.index("channel-handoff")) < names.index("cancel")
        assert names.count("channel-accept") == names.count("channel-recover") == int(not direct)
        if not direct:
            assert names.index("channel-accept") < names.index("cancel") < names.index("channel-recover")
        results.append((len(turns), names.index("done") < names.index("cancel"),
                        any(t["state"] == "send" and t["channel"] == 1 and t.get("peer") == 0 for t in turns)))
    assert {r[1] for r in results} == {True, False} and any(r[2] for r in results)
    assert list(map(digest, paths)) == hashes
    return [n for n, _, _ in results]


def guest(exe, home, source, direct, qemu):
    ticks = []
    for us in (100, 200, 1000, 1000000):
        image = home / f"transfer-{int(direct)}-{us}.elf"
        info = json.loads(run(exe, "build", source, image, TARGET, *request(("main",)), TRACE,
                              "--slice-us", us, "--stats"))
        assert digest(image) == info["sha256"]
        if not qemu:
            continue
        lines, events = machine(qemu, image, 0)
        result, sched, cancels, waits, channel = lines
        assert result == "OMNIS TASK 01 " + ok(8, TOTAL + FIRST)
        assert sched.startswith("OMNIS SCHED 01 ")

        def counters(label, line):
            kind, name, *values = line.split()
            assert (kind, name) == ("OMNIS", label)
            return tuple(int(v, 16) for v in values)

        assert counters("CANCEL", cancels) == (1, 1, 1)
        reads, parks = counters("WAIT", waits)
        assert reads == 4
        assert counters("CHANNEL", channel)[:5] == (2, 3, int(not direct), 1 + int(direct), 2)
        # Check attempts using QEMU's trap log independently of the guest's totals.
        operations = {s["pc"]: s["operation"] for s in info["channels"]["sites"]}
        operations[info["userBase"]] = "end"
        assert all(cause == (7 if irq else 8) for irq, cause, _ in events)
        obs = [operations[pc] for irq, _, pc in events if not irq]
        assert obs.count("start") == 2 and obs.count("cancel") == 1
        assert obs.count("wait") == reads + parks and obs.count("recover") == 2 - int(direct)
        assert obs.index("send") < obs.index("cancel") < obs.index("recover")
        ticks.append(sum(irq for irq, _, _ in events))
    if qemu:
        assert min(ticks) == 0 < max(ticks)
    return ticks


def retained_record():
    sender = fn(2, "deliver", [("tx", "channel.send_end<Packet>")], "result<boolean,channel.error>",
                [SAMPLE, "return channel.send(tx,sample)"])
    fail = ["return channel.recover(rx)"]
    retry = ["const got value:propagate(channel.recover(rx))",
             "const reuse0 value:propagate(channel.open<Packet>())", "return ok(got)"]
    pressure = match("channel.open<Packet>()", retry, fail, "other", "full")
    done = match("task.wait(worker)", fail, [pressure], "sent0", "stopped0")
    return DECL + sender + fn(3, "main", [], "result<Packet,channel.error>", [
        OPEN, READY, match("task.start(deliver(tx:channel.sender(rx)))", fail, [done], "worker")])


def check_pressure(exe, home):
    paths = program(exe, home, "packet", retained_record())
    size = trace(exe, paths[0])[0]["reservedSlotBytes"]
    for path in paths:
        for q in (1, 32, 16000000):
            events = trace(exe, path, QUANTUM, str(q), "--channel-bytes", str(size))
            check_trace(events)
            assert events[-1]["value"] == "성공(Packet(byte0: 37, spare: 있음(0)))"
            refused, = (e for e in events if e["event"] == "slot-refused")
            assert refused["requiredSlotBytes"] == refused["accountedSlotBytes"] == size
            names = [e["event"] for e in events]
            assert names.count("channel-open") == 2
            assert names.index("channel-close") < names.index("slot-refused") < names.index("channel-recover")
            assert names[-2] == "channel-open"
            short = trace(exe, path, "--channel-bytes", str(size - 1), QUANTUM, str(q))
            assert short[-1]["value"] == "실패(no_space)" and not short[-1]["started"]
    return size


def check_readers(exe, home):
    data = home / "input.bin"
    data.write_bytes(bytes(range(256)) * 33)
    before = digest(data)
    paths = program(exe, home, "cancel-read", cancel_parked_reader())
    samples = trace(exe, paths[0], "--read-file", data, "--chunk-bytes", "16384")
    size = next(r["reservedBytes"] for r in samples if r["event"] == "file-read-chunk")
    options = ("--read-file", data, "--chunk-bytes", str(size))
    for path in paths:
        parks = set()
        for q in (1, 32, 16000000):
            events = trace(exe, path, "--turns", QUANTUM, str(q), *options)
            result = events[-1]
            assert result["value"] == "성공(성공(4096))" and result["chunkRefusals"] == 0
            assert result["chunkPeakBytes"] == size
            read, = (r for r in events if r["event"] == "file-read-chunk")
            assert read["offset"] == 0 and read["bytes"] == 4096
            names = [e["event"] for e in events]
            assert names.count("file-close") == names.count("cancelled") == 1
            assert names.index("cancelled") < names.index("file-close")
            assert result["chunkParks"] == sum(e.get("state") == "chunk" for e in events)
            parks.add(result["chunkParks"])
        assert parks == {0, 1}
    for keep in (False, True):
        image = program(exe, home, f"live-{int(keep)}", retained(4096, keep))[2]
        for q in (1, 32, 16000000):
            rows = trace(exe, image, QUANTUM, str(q), *options)
            assert rows[-1]["chunkRefusals"] == rows[-1]["chunkParks"] == int(keep)
            assert rows[-1]["value"] == ("성공(실패(실행실패(조각예산부족)))" if keep else "성공(성공(4096))")
    assert digest(data) == before
    return size


def missing_sender():
    return WORK + fn(2, "main", [], "result<boolean,channel.error>", [
        "const rx value:propagate(channel.open<boolean>())",
        match("task.start(work(n:30))", ["return ok(false)"], ["return channel.receive(rx)"])])


def blocked_scope():
    worker = fn(1, "worker", [("tx", TX)], "result<boolean,channel.error>", [
        "return channel.send(tx,unsigned<8>.of(7))"])
    group = fn(2, "body", [("tx", TX)], "result<boolean,task.start_error>", [
        "const child value:propagate(task.start(worker(tx:tx)))", "return ok(true)"])
    return worker + group + fn(3, "main", [], "result<boolean,channel.error>", [
        "const rx value:propagate(channel.direct<unsigned<8>>())",
        match("task.scope(body(tx:channel.sender(rx)))", ["return ok(false)"], [
            match("task.wait(h)", ["return ok(false)"], ["return ok(done0)"], "done0", "err0")
        ], "h")])


def check_stalls(exe, home, seed=None):
    # The worker sends on the second physical line of its return. The
    # parent's wait and the worker's statement header are both wrong sites.
    send = "channel.send(tx,unsigned<8>.of(7))"
    code = pin(blocked_scope(), "multiline", 0, True).replace(send, "(\n    " + send + ")")
    line, = [i for i, text in enumerate(code.splitlines(), 1) if text.lstrip().startswith(send)]
    source = home / "multiline.omni"
    image = source.with_suffix(".obc")
    source.write_bytes(code.encode())
    run(exe, "build", source, image)
    for tool in (exe, seed) if seed else (exe,):
        for path in (source, image):
            run(tool, "run", path, error=f"{source.name}:{line} [1-3] E_TASK_CYCLE")
    p = subprocess.run([exe, "run-images", "--slice-instructions", "1", "--image", image, "main"],
                       capture_output=True, timeout=40)
    assert p.returncode == 1 and not p.stderr
    fault, = json.loads(p.stdout)["images"]
    assert (fault["code"], fault["file"], fault["line"], fault["path"], fault["id"]) == (
        "E_TASK_CYCLE", source.name, line, "1-3", fixed_id("multiline/0/1-3"))

    # The last instruction before quiescence can belong to a worker which
    # already finished. It must never be blamed for the blocked receive.
    path = home / "missing.omni"
    path.write_text(missing_sender(), encoding="utf8")
    for file in (path, path.with_suffix(".obc")):
        if file != path:
            run(exe, "build", path, file)
        run(exe, "run", file, error="[2-3-2-1] E_TASK_CYCLE")
        events = trace(exe, file, error="[2-3-2-1] E_TASK_CYCLE")
        assert events[-3]["event"] == "done" and events[-3]["actor"] == 1
        assert events[-2]["path"] == "2-3-2-1" and events[-2]["site"] == events[-1]["site"]
        assert events[-1]["state"] == "receive" and "peer" not in events[-1]
    full = prog(["const ready value:propagate(channel.arm(rx))",
                 "const accepted value:propagate(channel.send(tx,true))", "return channel.send(tx,false)"])
    for name, data, states in (("scope", blocked_scope(), ["wait", "children", "send"]),
                               ("pair", channel_wait(True), ["wait", "send"]),
                               ("full", full, ["send"])):
        paths = program(exe, home, name, data)
        ids = {n["id"] for n in json.loads(paths[1].read_bytes())["nodes"]}
        for q in (1, 32, 16000000):
            snapshots = []
            for path in paths:
                rows = trace(exe, path, "--turns", QUANTUM, str(q), error="E_TASK_CYCLE")
                assert all(r["event"] != "result" for r in rows)
                blocked = [r for r in by_id(rows, ids) if r["event"] == "blocked"]
                assert [r["state"] for r in blocked] == states
                assert [r["actor"] for r in blocked] == list(range(len(states)))
                assert blocked[-1]["channel"] == 1 and blocked[-1]["buffered"] == (name == "full")
                if name == "full":
                    assert blocked[-1]["peer"] == 0
                else:
                    assert blocked[0]["ticket"] == 1 and "peer" not in blocked[-1]
                if name == "scope":
                    assert blocked[1]["children"] == [2] and "site" not in blocked[1]
                snapshots.append(blocked)
            assert snapshots[0] == snapshots[1] == snapshots[2]


def check_early_cancel(exe, home):
    # These legacy programs use busy work as a delay. The big slice allows
    # cancellation before first use, or receiver exit before acceptance.
    cases = programs()
    for name in ("parked-cancel", "direct-parked-cancel", "buffered-cancel"):
        source, expected = cases[name]
        src = home / f"{name}.omni"
        src.write_text(source, encoding="utf8")
        standard = trace(exe, src)
        check_trace(standard)
        assert standard[-1]["value"] == expected
        closed, = (r for r in standard if r["event"] == "channel-close")
        assert closed["reason"] == "peer_cancelled"
        if name == "buffered-cancel":
            events = trace(exe, src, QUANTUM, "16000000")
            check_trace(events)
            close, = (r for r in events if r["event"] == "channel-close")
            assert close["reason"] == "closed" and not close["buffered"]
            assert not any(r["event"] in ("cancel", "channel-accept") for r in events)
            assert events[-1]["value"] == "성공(성공(1))"
        else:
            events = trace(exe, src, QUANTUM, "16000000", error="E_TASK_CYCLE")
            assert not any(r["event"] in ("channel-wait-send", "channel-close") for r in events)
            assert any(r["event"] == "cancelled" and r["actor"] == 1 for r in events)
            assert events[-1]["state"] == "receive" and "peer" not in events[-1]


def check_race(exe, home):
    src = WORK + fn(2, "main", [], "result<boolean,task.start_error>", [
        "const h value:propagate(task.start(work(n:0)))", "const k value:1+2+3+4",
        "return ok(task.cancel(h))"])
    paths = program(exe, home, "race", src)
    results = Counter()
    for q in SLICES:
        traces = [trace(exe, p, QUANTUM, str(q)) for p in paths]
        assert traces[0] == traces[1] == traces[2]
        events = traces[0]
        accepted = any(e["event"] == "cancel" for e in events)
        assert events[-2]["event"] == ("cancelled" if accepted else "done")
        assert events[-1]["value"] == ("성공(참)" if accepted else "성공(거짓)")
        results[accepted] += 1
    assert results[True] and results[False]
    for path in paths:
        for bad in ([], ["0"], ["-1"], ["12x"], ["16000001"], ["9"*48], ["1", QUANTUM, "2"]):
            run(exe, "run", path, QUANTUM, *bad, error="E_ARGUMENT")
    return results


def check_turn_ownership(exe, home):
    # For an empty counted loop: setup + count, n+1 tests, return ok(integer).
    # The compiler emits 3 dispatches per pass plus 12 for entry/exit.
    def exercise(name, counts, jobs, intervals):
        source = "".join(fn(i, f"work{i}", [], "result<integer,text>", [
            f"loop mode:times count:{n}", f"return ok({11*i})"]) for i, n in enumerate(counts, 1))
        source += fn(3, "take0", [("h", "task<integer,text>")], "integer", [
            match("task.wait(h)", ["return -1"], ["return v"])])
        starts = [f"const h{k} value:propagate(task.start(work{i}(),{fuel}))"
                  for k, (i, fuel) in enumerate(jobs)]
        value = "+".join(f"take0(h:h{k})" for k in range(len(jobs)))
        source += fn(4, "main", [], "result<integer,task.start_error>", starts+[f"return ok({value})"])
        paths = program(exe, home, name, source)
        ids = {node["id"] for node in json.loads(paths[1].read_bytes())["nodes"]}
        for q in intervals:
            for path in paths:
                rows = trace(exe, path, "--turns", QUANTUM, str(q))
                lines = {r["id"]: r["line"] for r in rows if r["event"] == "site"}
                events = list(by_id(rows, ids))
                expected = 0
                for actor, (i, fuel) in enumerate(jobs, 1):
                    n = counts[i-1]
                    turns = [e for e in events if e["event"] == "turn" and e["actor"] == actor]
                    last = turns[-1]
                    assert last["ticks"] == n+6
                    # Both cutoffs hit the return expression. A failed dispatch
                    # is counted, including the one that jumps out of the VM.
                    over = n+6 > 1000000
                    assert sum(t["dispatches"] for t in turns) == 3*n+12 - (3 if over else 0)
                    if over or fuel < 3*n+12:
                        assert last["state"] == "resource" and last["depth"] == 1
                        assert last["site"] == fixed_id(f"turns/{name}/0/{i}-3")
                        assert last["line"] == lines[last["site"]]
                        expected -= 1
                    else:
                        assert last["state"] == "return"
                        expected += 11*i
                assert rows[-1]["value"] == f"성공({expected})"

    # Exact allowance, one instruction short, either start order and alone.
    for a, b in ((24, 68), (23, 69)):
        pair = [(1, a), (2, b)]
        for k, jobs in enumerate((pair[:1], pair[1:], pair, pair[::-1])):
            exercise(f"owner{a}_{k}", (4, 19), jobs, (1, 7, 32))
    exercise("ticks", (999994, 999995), [(2, 4000000), (1, 4000000)], (800000,))

    # 78 main + 7 * 2000000 + (1999922 - spare) attempted instructions.
    # mark takes six more. With no space left, blame its first instruction.
    for spare in (6, 0):
        starts = [f"const h{k} value:propagate(task.start(burn(),{fuel}))"
                  for k, fuel in enumerate([1999999]*7 + [1999921-spare])]
        source = fn(1, "burn", [], "result<integer,text>", ["loop mode:times count:900000", "return ok(0)"])
        source += fn(2, "mark", [], "result<integer,text>", ["return ok(1)"])
        source += fn(3, "main", [], "result<integer,task.start_error>", starts + [
            "const h8 value:propagate(task.start(mark(),100))", "return ok(0)"])
        src = home / f"scope{spare}.omni"
        src.write_text(pin(source, "scope", 0, True), encoding="utf8")
        if spare:
            end = trace(exe, src, "--turns", QUANTUM, "16000000")[-1]
            assert end["dispatches"] == 16000000 and end["value"] == "성공(0)"
        else:
            run(exe, "run", src, QUANTUM, 16000000, error="[2-2] E_RESOURCE")
            partial = trace(exe, src, "--turns", QUANTUM, "16000000", error=f"[id={fixed_id('scope/0/2-2')}]")
            assert sum(t["dispatches"] for t in partial if t["event"] == "turn") == 16000000
    print("작업 계산 · 단독·교대, 개별 명령과 계산 한도, 전체 명령 경계와 오류 위치 확인")


def suite(exe, home, qemu, seed=None):
    check_turn_ownership(exe, home)
    for direct in (False, True):
        label = "직접" if direct else "한 칸"
        paths = program(exe, home, "direct" if direct else "buffer", transfer(direct))
        turns = ordered(exe, paths, direct)
        ticks = guest(exe, home, paths[0], direct, qemu)
        print(f"{label} · 차례 수 {turns} · 가상 기기 타이머 {ticks if qemu else '실행 생략'}")
    # Re-evaluating the nested argument on resume would send twice to a full cell.
    paths = program(exe, home, "nested", nested_send())
    for q in SLICES:
        rows = trace(exe, paths[2], QUANTUM, str(q))
        check_trace(rows)
        assert rows[-1]["value"] == "성공(참)"
        assert sum(e["event"] == "channel-accept" for e in rows) == 2
    check_stalls(exe, home, seed)
    check_early_cancel(exe, home)
    size = check_pressure(exe, home)
    chunk = check_readers(exe, home)
    race = check_race(exe, home)
    print(f"작업 전환 · 전달 2종 × 차례 간격 {len(SLICES)}종 × 원문·꾸러미·실행본 일치, "
          f"묶음 {size}바이트, 조각 {chunk}바이트, 대기 위치 확인, 취소 접수 {race[True]}건·완료 뒤 거절 {race[False]}건")


def compare_examples(exe, old, home):
    samples = ("systems/작업연결", "tasks/게임입력전달", "systems/작업표공유",
               "tasks/정리순서", "tasks/한칸전달")
    for i, name in enumerate(samples):
        src = ROOT / "examples" / (name + ".omni")
        before = digest(src)
        baseline = run(old, "run", src)
        prior, current = home / f"old{i}.obc", home / f"new{i}.obc"
        run(old, "build", src, prior)
        run(exe, "build", src, current)
        assert prior.read_bytes() == current.read_bytes()
        assert run(exe, "run", src) == run(exe, "run", prior) == baseline
        turns = []
        for q in range(1, 129):
            rows = trace(exe, prior, QUANTUM, str(q))
            check_trace(rows)
            assert rows[-1]["value"] == baseline, (q, name, rows[-1])
            if name == "systems/작업연결":
                stats = Counter(r["event"] for r in rows)
                assert stats["channel-handoff"] == stats["channel-accept"] == 256
                assert stats["channel-read"] == 512
            turns.append(rows[-1]["turns"])
        assert digest(src) == before
        print(name, baseline, len(turns), min(turns), max(turns))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--qemu", type=Path)
    parser.add_argument("--seed", type=Path)
    parser.add_argument("--previous-exe", type=Path, help="also run five older images at 128 intervals")
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        current = args.exe.resolve(strict=True)
        suite(current, Path(directory), args.qemu.resolve(strict=True) if args.qemu else None, args.seed)
        if args.seed:
            run(args.seed, "result-at", ROOT / "examples/tasks/표전달.omni", "주함수",
                "--member", "junk", error="[4-4] E_VIEW")
        if args.previous_exe:
            compare_examples(current, args.previous_exe.resolve(strict=True), Path(directory))
