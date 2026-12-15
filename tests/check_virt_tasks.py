"""Exercise the single-hart timer scheduler with real virt machine interrupts."""
import argparse
from collections import deque
from itertools import chain, product
import json
from pathlib import Path
from random import Random
import re
import struct
import subprocess
from tempfile import TemporaryDirectory

from check_refactor import SHOP, digest, named, read, run, sub
from check_virt import BASE, BYTE, CASES, EX, HEADER, TARGET, UART

SOURCE = EX / "systems/작업전환.omni"
STACK = 128 * 1024
ICOUNT = ("-icount", "shift=6,align=off,sleep=off")
TRACE = "--trace-switches"
WAVE, MOVE = "파형검산", "이동검산"


def request(names):
    return list(chain.from_iterable(("--task", name) for name in names))


def checksum(seed, step, count):
    for _ in range(count):
        seed = (seed * 17 + step) % 65521
    return seed


def verify_layout(image, report, names):
    data = image.read_bytes()
    size = len(data) - HEADER
    assert report["target"] == "rv64-virt" and report["profile"] == "omnis-virt-tasks/1"
    assert report["sha256"] == digest(image) and report["bytes"] == len(data)
    assert report["base"] == BASE and 0 < size <= 1 << 20 and not size % HEADER
    assert struct.unpack_from("<Q", data, 24) == (BASE,)
    assert struct.unpack_from("<IIQQQQQQ", data, 64) == (1, 5, HEADER, BASE, BASE, size, size, HEADER)
    lo, hi = report["userBase"], report["userEnd"]
    assert BASE < lo < hi == BASE + size <= report["contextBase"]
    assert lo % HEADER == 0 and report["faultHandler"] == lo + 4
    assert struct.unpack_from("<II", data, HEADER + lo - BASE) == (0x73, 0x73)
    assert report["contextBase"] + report["contextBytes"] <= report["stackBase"]
    assert report["contextBytes"] >= len(names) * 32 * 8
    cursor = BASE
    frames = {}
    for row in report["ranges"]:
        assert cursor == row["start"] < row["end"] and not row["end"] % 4
        if row["kind"] == "frame":
            frames[cursor] = row
        if row["kind"] == "padding":
            assert not any(data[HEADER+cursor-BASE:]) and row["end"] == hi
        cursor = row["end"]
    assert cursor == hi
    tasks = report["tasks"]
    assert [t["name"] for t in tasks] == names
    for k, t in enumerate(tasks):
        assert t["slot"] == k+1 and t["stackBytes"] == STACK
        assert t["stackBase"] == report["stackBase"] + k * STACK
        assert lo + 8 <= t["entry"] < hi and t["entry"] in frames
        frame = frames[t["entry"]]
        assert frame.get("id") == t.get("id") and frame["unit"] == t["unit"]
        assert frame["function"] == t["name"].split("::")[-1]
    assert len({t["entry"] for t in tasks}) == len(set(names))


def machine(qemu, image, code, options=ICOUNT):
    # No guest disk, network or external firmware. QEMU's own interrupt log
    # is a second witness, independent of the scheduler's serial counters.
    log = image.with_suffix(".log")
    cmd = [qemu, "-machine", "virt", "-accel", "tcg", "-m", "64M", "-smp", "1",
           "-bios", "none", "-kernel", image.name, "-display", "none", "-monitor", "none",
           "-serial", "stdio", "-nic", "none", "-no-reboot", "-d", "int", "-D", log.name,
           *options]
    proc = subprocess.run(cmd, cwd=image.parent, input=b"", capture_output=True, timeout=30)
    assert proc.returncode == code and not proc.stderr, (image, proc.returncode, proc.stdout, proc.stderr)
    events = re.findall(rb"async:([01]), cause:([0-9a-f]+), epc:0x([0-9a-f]+)", log.read_bytes())
    events = [(int(a), int(b, 16), int(pc, 16)) for a, b, pc in events]
    return proc.stdout.decode("ascii").splitlines(), events


def replay(events, info, expected, ticks, switches):
    """Reconstruct runnable order without using the guest counters.
    An interrupt in a shared helper cannot identify its caller. In these
    fixtures no entry function calls another entry, so their PCs can."""
    tasks = info["tasks"]
    names = {t["name"] for t in tasks}
    queue = deque(range(len(tasks)))
    clock = [0] * len(tasks)
    changed = [0] * len(tasks)
    witnessed = set()
    for irq, cause, pc in events:
        assert queue
        k = queue.popleft()
        if not irq:
            endpoint = "faultHandler" if expected[k][0] == "ERR" else "userBase"
            assert cause == 8 and pc == info[endpoint], (k, cause, pc)
            continue
        assert cause == 7 and info["userBase"] <= pc < info["userEnd"]
        row, = (r for r in info["ranges"] if r["start"] <= pc < r["end"])
        if row.get("function") in names:
            assert row["function"] == tasks[k]["name"], (k, row)
            witnessed.add(k)
        clock[k] += 1
        changed[k] += bool(queue)
        queue.append(k)
    assert not queue
    if info["traceSwitches"]:
        assert (clock, changed) == (ticks, switches)
    if [t["name"] for t in tasks] == [WAVE, MOVE] and info["sliceUs"] == 1000:
        assert witnessed == {0, 1}, witnessed


def execute(qemu, image, info, expected, options=ICOUNT):
    code = 6 if any(kind == "ERR" for kind, _, _ in expected) else 0
    lines, events = machine(qemu, image, code, options)
    assert len(expected) == len(info["tasks"])
    trace = info["traceSwitches"]
    assert len(lines) == len(expected) * (2 if trace else 1), lines
    ticks, switches, faults = [], [], []
    for k, (kind, tag, value) in enumerate(expected, 1):
        line = lines.pop(0)
        prefix = f"OMNIS TASK {k:02x} {kind} {tag:02x} "
        assert line.startswith(prefix), line
        payload = line[len(prefix):]
        if kind == "ERR":
            pc = int(payload, 16)
            row, = (r for r in info["ranges"] if r["start"] <= pc < r["end"])
            assert row["function"] == value and row["kind"] == "statement", row
            faults.append(row)
        elif kind == "FAIL":
            assert payload == "E_RANGE"
        else:
            assert payload == f"{value % (1<<64):016x}", line
        if trace:
            row = lines.pop(0).split()
            assert len(row) == 5 and row[:3] == ["OMNIS", "SCHED", f"{k:02x}"], row
            ticks.append(int(row[3], 16))
            switches.append(int(row[4], 16))
            assert ticks[-1] >= switches[-1] >= 0
    replay(events, info, expected, ticks, switches)
    return ticks, switches, faults


def protection_fixture(home, make, qemu):
    # Test-only functions exercise the privilege boundary in a disposable
    # guest. Keep the production monitor, table setup, trap vector and final
    # unaffected task byte-for-byte intact. No probe exists in the compiler.
    probes = [
        # Expected cause, fault location, user instructions at function entry.
        (5, 0, [0x00013283]),                 # ld t0,0(sp) in next stack
        (7, 0, [0x00013023]),                 # sd zero,0(sp) in next stack
        (7, 0, [0x0000b023]),                 # sd zero,0(ra) in user text
        (1, "stack", [0xff810067]),           # attempt to execute stack data
        (5, 4, [0x100002b7, 0x0052c303]),     # UART status read
        (1, "monitor", [0x00100293, 0x01f29293, 0x00028067]),
        (5, 16, [0x00100293, 0x01f29293, 0x00100337, 0x006282b3, 0x0002b303]),  # table read
        (8, 0, [0x00000073]),                 # ecall outside either ABI stub
        (2, 0, [0x340022f3]),                 # user read of machine scratch CSR
        (5, 8, [0xfffe02b7, 0x005102b3, 0xff82b303]),  # below current stack
    ]
    names = [f"probe{i}" for i in range(len(probes))] + ["control"]
    source = home / "probe.omni"
    source.write_text("\n\n".join(
        f"{j} 함수 {name}\n{j}-1 출력 정수\n{j}-2 반환 {100+j}"
        for j, name in enumerate(names, 1)), encoding="utf8")
    original, info = make(source, names)
    data = bytearray(original.read_bytes())
    tasks = info["tasks"]
    traps = []
    expected = []
    for k, (cause, offset, words) in enumerate(probes):
        task = tasks[k]
        pc = task["entry"]
        assert pc + len(words) * 4 <= tasks[k+1]["entry"]
        struct.pack_into(f"<{len(words)}I", data, HEADER + pc - BASE, *words)
        if offset == "stack":
            at = task["stackBase"] + STACK - 8
        elif offset == "monitor":
            at = BASE
        else:
            at = pc + offset
        traps.append((0, cause, at))
        expected.append(("TRAP", cause, at))
    expected.append(("OK", 0, 100+len(names)))
    fixture = home / "isolation.elf"
    fixture.write_bytes(data)
    assert digest(original) == info["sha256"] != digest(fixture)
    if qemu:
        lines, events = machine(qemu, fixture, 6)
        assert [ev for ev in events if not ev[0]] == [*traps, (0, 8, info["userBase"])], events
        assert lines == [f"OMNIS TASK {k:02x} {kind} {tag:02x} {n:016x}"
                         for k, (kind, tag, n) in enumerate(expected, 1)], lines
        lines, _ = machine(qemu, original, 6, ("-cpu", "rv64,pmp=false"))
        assert not lines, lines


def suite(exe, home, qemu):
    count = denied = 0
    cases = home / "cases.omni"
    cases.write_text(CASES, encoding="utf8")
    package = home / "program.ons"
    run(exe, "pack", package, SOURCE)
    app = home / "store.omni"
    app.write_text("""1 함수 주함수
1-1 출력 정수
1-2 반환 가격::정산(기준::기본값())

2 함수 두번째
2-1 출력 정수
2-2 반환 별도::차감(원가:22,할인:5)
""", encoding="utf8")
    lock = SHOP/"가게.lock"
    libs = [SHOP/"가.ons", SHOP/"나.ons"]
    before = {p: digest(p) for p in [SOURCE, cases, package, BYTE, UART, app, lock, *libs]}
    wave = checksum(7, 113, 24000)
    move = checksum(19, 257, 18000)
    for name, number in ((WAVE, wave), (MOVE, move)):
        board = home / (name + ".elf")
        run(exe, "build", SOURCE, board, "--rv64", name)
        assert run(exe, "run", SOURCE, name) == str(number)
        assert run(exe, "verify-rv64", board, SOURCE, name) == str(number)

    def make(source, names, *flags):
        nonlocal count
        count += 1
        out = home / f"tasks{count}.elf"
        args = [TARGET, *request(names), *flags]
        info = json.loads(run(exe, "build", source, out, *args, "--stats"))
        assert info["traceSwitches"] == (TRACE in flags)
        assert info["sliceUs"] == (int(flags[flags.index("--slice-us")+1]) if "--slice-us" in flags else 1000)
        verify_layout(out, info, names)
        copy = out.with_suffix(".copy.elf")
        repeat = json.loads(run(exe, "build", source, copy, *args))
        assert repeat == {k: v for k, v in info.items() if k != "ranges"}
        assert digest(copy) == digest(out)
        return out, info

    pair = [("OK", 0, wave), ("OK", 0, move)]
    image, report = make(SOURCE, [WAVE, MOVE], TRACE)
    frames = [r["function"] for r in report["ranges"] if r["kind"] == "frame"]
    assert sorted(frames) == sorted([WAVE, MOVE, "다음값"])
    if qemu:
        ticks, switches, _ = execute(qemu, image, report, pair)
        assert min(switches) > 0 and sum(ticks) > sum(switches), (ticks, switches)
        print(f"두 작업 · 타이머 {ticks}, 다른 작업으로 전환 {switches}, 단독 계산과 일치")
    for duration in (100, 1000000):
        image, info = make(SOURCE, [MOVE, WAVE], TRACE, "--slice-us", duration)
        if qemu:
            t, s, _ = execute(qemu, image, info, pair[::-1])
            if duration == 100:
                assert sum(t) > sum(ticks) and min(s) > 0
            else:
                assert t == s == [0, 0]

    single, info = make(SOURCE, [MOVE], TRACE)
    if qemu:
        t, s, _ = execute(qemu, single, info, pair[1:])
        assert t[0] > 0 and s == [0]
    image, info = make(SOURCE, [WAVE, MOVE, WAVE])
    if qemu:
        execute(qemu, image, info, [*pair, pair[0]])
        execute(qemu, image, info, [*pair, pair[0]], options=())
    big, info = make(BYTE, ["포화예제", "순환예제"] * 8, TRACE)
    assert info["userBase"] >= BASE + 2*HEADER
    if qemu:
        execute(qemu, big, info, [("OK", 7, 255), ("OK", 7, 0)] * 8)

    names = ["잘못된계산", WAVE, "범위검사", MOVE]
    image, info = make(package, names, TRACE)
    doc = read(package)
    for slot in info["tasks"]:
        assert slot["id"] == named(doc, slot["name"])["id"]
    if qemu:
        _, switched, faults = execute(qemu, image, info,
            [("ERR", 10, names[0]), pair[0], ("FAIL", 9, None), pair[1]])
        assert switched[1] and switched[3]
        target, = (n for n in sub(doc, named(doc, names[0])) if n["kind"] == "return")
        assert faults[0]["id"] == target["id"]
    names = ["깊이", "확인", "한계", "미정", "음수반복", "최댓값", "반복초과", "최솟값"]
    image, info = make(cases, names, TRACE)
    if qemu:
        execute(qemu, image, info, [
            ("ERR", 5, "깊이"), ("OK", 9, 251), ("ERR", 3, "한계"), ("OK", 2, 2),
            ("ERR", 4, "음수반복"), ("OK", 7, (1<<64)-1),
            ("ERR", 5, "반복초과"), ("OK", 0, -(1<<63))])

    image, info = make(app, ["주함수", "두번째"], "--lock", lock,
                       "--library", libs[0], "--library", libs[1])
    ids = {r["id"] for r in info["ranges"] if r.get("function") == "차감" and r["kind"] == "frame"}
    assert len(ids) == 2 and ids == {named(read(lib), "차감")["id"] for lib in libs}
    if qemu:
        execute(qemu, image, info, [("OK", 0, 24), ("OK", 0, 17)])
    protection_fixture(home, make, qemu)

    # Repeat roots, mix checked failure and early termination, and vary
    # dispatch intervals independently. The expected values never depend
    # on elapsed time or the guest's own activity counters.
    rng = Random(719391)
    answers = {MOVE: pair[1], WAVE: pair[0], "범위검사": ("FAIL", 9, None),
               "잘못된계산": ("ERR", 10, "잘못된계산")}
    total = 0
    for n, us in product((1, 2, 3, 5, 9, 16), (137, 1000, 7901, 1000000)):
        names = rng.choices(list(answers), k=n)
        image, info = make(SOURCE, names, TRACE, "--slice-us", us)
        if qemu:
            execute(qemu, image, info, [answers[name] for name in names])
        total += n
    assert total == 144
    saved = digest(single)
    run(exe, "build", SOURCE, single, TARGET, "--task", WAVE, error="E_IO")
    assert digest(single) == saved

    def reject(source, *args, error="E_ARGUMENT"):
        nonlocal denied
        dest = home / "denied.elf"
        run(exe, "build", source, dest, TARGET, *args, error=error)
        assert not dest.exists()
        denied += 1

    reject(SOURCE, "--task")
    reject(SOURCE, *request([MOVE] * 17))
    reject(SOURCE, MOVE, "--task", WAVE)
    reject(SOURCE, "--task", WAVE, "--uart-block", "1")
    reject(SOURCE, "--task", WAVE, "--require-region", WAVE)
    reject(SOURCE, "--task", MOVE, "--exact")
    reject(SOURCE, "--task", MOVE, TRACE, TRACE)
    reject(SOURCE, "--task", MOVE, "--slice-us", 100, "--slice-us", 100)
    reject(SOURCE, MOVE, TRACE)
    reject(SOURCE, MOVE, "--slice-us", 100)
    for invalid in ("-1", "99", "1000001", "100.0", "1e3", "9999999999999999"):
        reject(SOURCE, "--task", MOVE, "--slice-us", invalid)
    reject(SOURCE, "--task", WAVE, "--task", "다음값", error="E_ENTRY")
    reject(SOURCE, "--task", MOVE, "--task", "없는이름", error="E_NAME")
    reject(cases, "--task", "확인", "--task", "글", error="E_VIRT_TYPE")
    assert all(digest(p) == d for p, d in before.items())
    assert (count, denied) == (34, 19)
    print(f"독립 작업 · 실행 파일 {count}개 재현, 거부 {denied}건과 원본 보존, "
          + ("QEMU 작업 전환 24조합 144건, 보호 위반 10건과 후속 정상 실행, 보호 장치 누락 차단 통과"
             if qemu else "QEMU 미지정, 작업 전환과 메모리 보호 미실시"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--qemu", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        suite(args.exe.resolve(strict=True), Path(folder),
              args.qemu.resolve(strict=True) if args.qemu else None)
