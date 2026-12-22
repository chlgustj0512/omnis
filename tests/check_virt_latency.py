"""Reproduce gaps between instructions of a second runnable task on RV64 virt."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import digest, run
from check_virt import BASE, TARGET, boot
from check_virt_channels import check_image, ok
from check_virt_file import some
from check_virt_lists import INTS, counts, main, pressure, root, waited
from check_virt_tasks import ICOUNT, TRACE, request
from test_channels import fn, match


def fill(n=4096, kind="integer", value="list.length(a)"):
    return [f"var a type:list<{kind}> value:[]",
            f"loop mode:times count:{n}\n@-1 set target:a value:list.append(a,{value})"]


def replaced():
    lookup = some("list.at(item,list.length(a))", "return found", name="found", none="return 0")
    return main(fill() + [some("list.replace(a,list.length(a),-7)", lookup, none="return 1")])


def compared():
    # Compare distinct buffers of equal size and contents.
    return main(fill() + [some("list.replace(a,1,0)", "return a = item", none="return false")], "boolean")


def cancelled_copy():
    worker = fn(1, "worker", [("incoming", INTS)], "result<integer,text>", [
        some("list.replace(incoming,1,7)", "return ok(list.length(item))", none="return ok(0)")])
    return cancel_worker(worker)


def cancel_worker(worker):
    return worker + fn(2, "main", [], "result<integer,task.start_error>", fill() + [
        "const h value:propagate(task.start(worker(incoming:a),4000000))",
        "const quit0 value:task.cancel(h)",
        match("task.wait(h)", ["loop mode:times count:130\n@-1 const d value:[7,8]",
                              "return ok(list.length(a))"], ["return ok(-1)"])])


def truth(last):
    return main(["var a type:list<논리> value:[모름]", "var b type:list<논리> value:[거짓]",
                 "loop mode:times count:1536\n@-1 set target:a value:list.append(a,참)"
                 "\n@-2 set target:b value:list.append(b,참)",
                 f"return list.append(a,참) = list.append(b,{last})"], "논리")


def diverge(n, kind):
    # Append to an old prefix, including the unaligned last bytes.
    return main(fill(n, kind, "1") + ["const old value:list.append(a,3)",
                "return list.append(a,2)"], f"list<{kind}>")


def mismatch(n, kind, index, op):
    # The new value can differ in an early block or the last partial word.
    return main(fill(n, kind, "1") + [
        some(f"list.replace(a,{index},2)", f"return a {op} item", none="return false")], "boolean")


def parallel():
    # More forks than physical slots. Each task must retain both source
    # and partially written buffer when another task forces a collection.
    return main(fill(1024) + ["var z type:integer value:0",
        "loop mode:times count:11\n@-1 대조 값:list.replace(a,1,42)"
        "\n@-1-1 경우 패턴:없음\n@-1-1-1 return -1"
        "\n@-1-2 경우 패턴:있음(b)\n@-1-2-1 대조 값:list.at(b,list.length(a))"
        "\n@-1-2-1-1 경우 패턴:없음\n@-1-2-1-1-1 return -2"
        "\n@-1-2-1-2 경우 패턴:있음(v)\n@-1-2-1-2-1 set target:z value:z+v", "return z"])


def snapshot(prepare):
    source = fill(255)
    sample = "list.append(a,255)"
    if prepare:
        source.append(f"const ready value:{sample}")
        sample = "ready"
    return main(source + ["var total type:integer value:0",
        f"loop mode:times count:192\n@-1 대조 값:list.at({sample},256)"
        "\n@-1-1 경우 패턴:없음\n@-1-1-1 return -1"
        "\n@-1-2 경우 패턴:있음(item)\n@-1-2-1 set target:total value:total+item",
        "return total"])


def build(exe, folder, name, source, tasks, us=100, trace=True, *, devices=()):
    src = folder / f"{name}.omni"
    src.write_bytes(source.encode())
    image = src.with_suffix(".elf")
    flags = [TARGET, *request(tasks), *devices, "--slice-us", us]
    if trace:
        flags.append(TRACE)
    info = json.loads(run(exe, "build", src, image, *flags, "--stats"))
    assert image.is_file() and digest(image) == info["sha256"] and src.read_bytes() == source.encode()
    check_image(image, info)
    return src, image, info


def tasks_only(rows):
    return [r for r in rows if r.startswith("OMNIS TASK ")]


def pauses(rows):
    line, = (r for r in rows if r.startswith("OMNIS PAUSE "))
    copy, compare = (int(x, 16) for x in line.split()[2:])
    return copy, compare


def suite(exe, folder, qemu):
    total = 0

    def check(source, expected, value, us=100, roots=1, trace=True):
        nonlocal total
        total += 1
        src, image, info = build(exe, folder, str(total), source, ["main"] * roots, us, trace)
        assert run(exe, "run", src, "main") == expected
        if not qemu:
            return
        rows = boot(qemu, image, b"", 0, options=ICOUNT, max_output=100000).decode().splitlines()
        assert tasks_only(rows) == [f"OMNIS TASK {i+1:02x} {value}" for i in range(roots)]
        assert digest(image) == info["sha256"]
        if not trace:
            assert all(not r.startswith(("OMNIS LIST ", "OMNIS PAUSE ")) for r in rows)
            return
        return counts(rows), pauses(rows), rows

    for us in (100, 1000000):
        copy = check(replaced(), "-7", ok(0, -7), us)
        both = check(compared(), "참", ok(1, 1), us)
        if qemu:
            assert copy[0] == both[0] == (2, 4095, 1, 0, 4096)
            assert copy[1][1] == 0
            assert all((n > 0) == (us == 100) for n in (copy[1][0], *both[1]))
    check(compared(), "참", ok(1, 1), trace=False)
    for last, expected, code in [("참", "모름", 2), ("거짓", "거짓", 0)]:
        answer = check(truth(last), expected, ok(2, code))
        if qemu:
            assert answer[1][0] == 0 and answer[1][1] > 0
    for kind in ("unsigned<8>", "signed<16>", "unsigned<32>", "integer"):
        for n in (63, 64, 65, 2039):
            values = [1] * n + [2]
            branch = check(diverge(n, kind), str(values), root(values))
            if qemu:
                assert branch[0] == (2, n, 1, 0, n)
    for kind in ("unsigned<8>", "signed<16>", "unsigned<32>", "integer"):
        for index, op, code in ((33, "=", 0), (2039, "!=", 1)):
            check(mismatch(2039, kind, index, op), "참" if code else "거짓", ok(1, code))
    for prepare, slots, forks in ((False, 192, 191), (True, 1, 0)):
        result = check(snapshot(prepare), "48960", ok(0, 48960))
        if qemu:
            assert result[0][:3] == (slots, 255, forks) and result[0][4] == forks * 255
    multi = check(parallel(), "11253", ok(0, 11253), roots=8)
    stopped = check(cancelled_copy(), "성공(4096)", ok(8, 4096))
    worker = fn(1, "worker", [("incoming", INTS)], "result<boolean,text>",
                ["return ok(some(incoming)=some(incoming))"])
    cancelled = check(cancel_worker(worker), "성공(4096)", ok(8, 4096))
    worker = fn(1, "worker", [("incoming", INTS)], "result<boolean,text>",
                ["return ok(Box(a:incoming)=Box(a:incoming))"])
    boxed = check(cancel_worker(worker) + "3 record Box\n3-1 field a type:list<integer>\n",
                  "성공(4096)", ok(8, 4096))
    check(main(fill() + ["return list.replace(a,4096,-1)!=some(a)"], "boolean"), "참", ok(1, 1))
    if qemu:
        assert multi[0][:3] == (96, 8 * 1023, 88) and multi[0][3] > 0
        assert multi[0][4] == 88 * 1024 and multi[1][0] > 0
        assert stopped[0][3] >= 2 and 0 < stopped[0][4] < 4096 and stopped[1][0] > 0
        assert cancelled[0][3] >= 2 and cancelled[1][1] > 0
        assert boxed[0][3] >= 2 and boxed[1][1] > 0
        for result in (stopped, cancelled, boxed):
            assert "OMNIS CANCEL" + " 0000000000000001" * 3 in result[2]
    # Eight independent roots keep allocating while the first root is
    # suspended inside replace. Without the private pending root the
    # collector can reissue the destination to one of those peers.
    churn = fn(2, "churn", [], "integer", [
        "loop mode:times count:3400\n@-1 const tmp value:[9,8]", "return 42"])
    # The two payloads of the comparison also have to survive on their
    # own. The right-hand temporary has no local keeping it alive.
    optional = main(fill() + ["return some(a)=list.replace(a,1,0)"], "boolean")
    # Neither of the two short lists has a local root. Peers force a
    # collection while the first pair of 4096 elements is still paused.
    pair = main(fill() + [some("list.replace(a,1,0)",
                "return Pair0(a:a,b:[5,7])=Pair0(a:item,b:[5,7])", none="return false")], "boolean")
    pair += "3 record Pair0\n3-1 field a type:list<integer>\n3-2 field b type:list<integer>\n"
    for name, code, host, value in (("overlap", replaced(), "-7", ok(0, -7)),
                                    ("pair", pair, "참", ok(1, 1)),
                                    ("optional", optional, "참", ok(1, 1))):
        total += 1
        src, image, _ = build(exe, folder, name, code + churn, ["main"] + ["churn"] * 8)
        assert run(exe, "run", src, "churn") == "42"
        assert run(exe, "run", src, "main") == host
        if qemu:
            rows = boot(qemu, image, b"", 0, options=ICOUNT, max_output=16384).decode().splitlines()
            assert tasks_only(rows) == [f"OMNIS TASK {i+1:02x} {ok(0, 42) if i else value}" for i in range(9)]
            alloc, extend, forks, scans, copied = counts(rows)
            assert (alloc, extend, forks, copied) == (27204 if name == "pair" else 27202, 4095, 1, 4096)
            assert scans > 400 and pauses(rows)[0] > 0
            if name in ("optional", "pair"):
                assert pauses(rows)[1] > 0
    print(f"목록 지연 검사 · 일반 실행 {total}건, " +
          (f"QEMU 부팅 {total}건, 복사·비교 재개, 취소와 회수" if qemu else "기기 미지정"))


def gaps(qemu, image, info, expected, *, skip_requests=False, trace=True):
    """Count guest trace entries strictly between consecutive peer PCs.
    Exclude startup and reporting from the gap, include both in the total.
    This intentionally measures one runnable peer, not scheduler counters."""
    blocks = [r for r in info["ranges"] if r.get("function") == "peer"]
    lo, hi = blocks[0]["start"], blocks[-1]["end"]
    assert all(r.get("function") == "peer" for r in info["ranges"] if lo <= r["start"] < hi)
    sites = {s["pc"]: s["operation"] for s in info["channels"]["sites"]}
    with TemporaryDirectory(dir=image.parent) as scratch:
        log = Path(scratch) / "trace.log"
        opts = (*ICOUNT, "-d", "exec,nochain", "-D", str(log.relative_to(image.parent)))
        rows = boot(qemu, image, b"", 0, options=opts, one_instruction=True,
                    max_output=16384).decode().splitlines()
        assert tasks_only(rows) == expected and digest(image) == info["sha256"]
        longest = count = last = span = first = 0
        hits = {}
        start = None
        user, end = info["userBase"], info["userEnd"]
        with log.open("rb") as src:
            for row in src:
                if not row.startswith(b"Trace "):
                    continue
                pc = int(row.split(b"/", 2)[1], 16)
                if not BASE <= pc < end:
                    continue
                count += 1
                # During a collector slice an ECALL can stop immediately
                # and be retried. Count only actual peer computation when
                # requested, so retries cannot look like forward progress.
                if lo <= pc < hi and not (skip_requests and pc in sites):
                    if last:
                        longest = max(longest, count - last - 1)
                    else:
                        first = count
                    last = count
                if user <= pc:
                    if start is not None:
                        hits[key] = max(hits.get(key, 0), count - start - 1)
                        start = None
                    if pc in sites:
                        start = count
                        if not lo <= pc < hi:
                            span = count
                        key = sites[pc]
        # The peer must be alive across the last site. Avoid reporting a
        # deceptively short gap if the companion loop finished too early.
        assert longest and hits and first < span < last, (
            image.name, "peer did not span the last request", first, span, last)
        if not trace:
            assert not any(r.startswith(("OMNIS LIST ", "OMNIS RESERVE ")) for r in rows)
        return dict(gap=longest, total=count, service=hits, lists=counts(rows) if trace else None,
                    bytes=image.stat().st_size)


def measure(exe, folder, qemu, baseline, us):
    same = main(fill() + ["return a = a"], "boolean")
    for name, source, expected, iterations in [
        ("copy", replaced(), ok(0, -7), 26000),
        ("compare", same, ok(1, 1), 26000),
        ("distinct", compared(), ok(1, 1), 26000),
        ("gc", pressure(420), root([42, 43, 420]), 6500),
        ("ticket", waited(420), root([11, 22, 99]), 6500),
        ("repeat", snapshot(False), ok(0, 48960), 16000),
        ("prepare", snapshot(True), ok(0, 48960), 16000),
    ]:
        peer = fn(3 if name == "ticket" else 2, "peer", [], "integer", ["var x type:integer value:0",
                  f"loop mode:times count:{iterations}\n@-1 set target:x value:x+1", "return x"])
        cases = {}
        for key, runner in (("before", baseline), ("after", exe)):
            if not runner:
                continue
            _, image, info = build(runner, folder, name + key, source + peer, ("main", "peer"), us)
            cases[key] = gaps(qemu, image, info, [f"OMNIS TASK 01 {expected}",
                                f"OMNIS TASK 02 {ok(0, iterations)}"])
        if baseline:
            assert cases["before"]["lists"] == cases["after"]["lists"]
        print(json.dumps(dict(case=name, us=us, **cases)), flush=True)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--qemu", type=Path)
    cli.add_argument("--measure", action="store_true")
    cli.add_argument("--baseline", type=Path)
    cli.add_argument("--slice-us", type=int)
    args = cli.parse_args()
    if args.measure and not args.qemu:
        cli.error("명령 수 측정에는 --qemu가 필요합니다.")
    if (args.baseline or args.slice_us is not None) and not args.measure:
        cli.error("비교할 실행기와 전환 간격은 --measure와 함께 지정하세요.")
    runner = args.exe.resolve(strict=True)
    machine = args.qemu.resolve(strict=True) if args.qemu else None
    with TemporaryDirectory() as home:
        if args.measure:
            before = args.baseline.resolve(strict=True) if args.baseline else None
            measure(runner, Path(home).resolve(), machine, before,
                    100 if args.slice_us is None else args.slice_us)
        else:
            suite(runner, Path(home).resolve(), machine)
