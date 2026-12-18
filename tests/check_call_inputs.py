"""Check named inputs across the host, OM-RV1 and virtual tasks."""
import json
from shutil import copyfile
import subprocess

from check_call_values import rows
from check_common_semantics import ICOUNT, TARGET, TRACE, guest, ok, some
from check_linked_units import libraries
from check_refactor import digest, run
from check_target import MAX, inspect
from check_task_inputs import all_masks, mixed
from check_task_states import state, symbol
from check_virt_channels import nested_send
from check_virt_wide import arguments as wide_arguments
from check_virt_wide import inspect_layout, packet
from source_fixture import fixed_id, pin
from test_channels import fn, match

TASK = [TARGET, "--task", "main", TRACE]
BOARD = ["--rv64", "main"]
EXACT = ["--exact", "--exact-small", "--exact-opt"]


def params(n):
    return [(f"p{k}", "정수" if k % 2 else "integer") for k in range(n)]


def arguments(n):
    return ",".join(f"p{k}:{k+1}" for k in reversed(range(n)))


def program(n, *, body=None, args=None):
    total = body or "+".join(f"p{k}*{k+1}" for k in range(n))
    return (fn(1, "합산", params(n), "integer", ["반환 " + total]) +
            fn(2, "main", [], "정수", [f"return 100+합산({args or arguments(n)})"]))


def source(work, name, text):
    path = work / (name + ".omni")
    path.write_bytes(pin(text, name, 0, True).encode())
    return path


def build(exe, raw, flags, suffix, *, error=None):
    image = raw.with_name(raw.stem + suffix + (".elf" if flags else ".obc"))
    report = inspect(exe, raw, *flags, error=error)
    if error:
        result = subprocess.run([exe, "build", raw, image, *flags], capture_output=True, timeout=120)
        assert result.returncode == (3 if error == "E_RESOURCE" else 2) and not result.stdout
        message = result.stderr.decode()
        assert error in message and f'[id={report["error"]["id"]}]' in message, message
        assert not image.exists()
        return image, report, None
    output = run(exe, "build", raw, image, *flags)
    assert digest(image) == report["sha256"]
    return image, report, output


def compare(exe, raw, qemu, expected, device, *, boards=(), libs=()):
    host = raw.with_suffix(".obc")
    run(exe, "build", raw, host, *libs)
    assert run(exe, "run", host, "main") == expected
    for option in boards:
        flags = BOARD + ([option] if option else []) + list(libs)
        image, _, _ = build(exe, raw, flags, "-board" + option)
        assert run(exe, "run-rv64", image) == expected
    image, _, info = build(exe, raw, TASK + list(libs), "-task")
    if qemu:
        answer, _ = guest(qemu, image, ICOUNT)
        assert answer == device, (raw, answer, device)
    return json.loads(info)


def invalid(exe, work):
    for label, text, error, path in [
            ("too-many", program(17), "E_RESOURCE", "1-17"),
            ("unknown", program(16, args="other:16," + arguments(15)), "E_ARGUMENT", "2-2"),
            ("repeat", program(16, args="p0:16," + arguments(15)), "E_ARGUMENT", "2-2"),
            ("wrong", program(16, args="p15:true," + arguments(15)), "E_TYPE", "2-2")]:
        raw = source(work, label, text)
        before = digest(raw)
        for k, flags in enumerate(([], BOARD, TASK)):
            _, report, _ = build(exe, raw, flags, f"-{k}", error=error)
            problem = report["error"]
            assert report["phase"] == "source" and problem["path"] == path
            assert problem["id"] == fixed_id(f"{label}/0/{path}") and digest(raw) == before
            if error == "E_TYPE":
                assert problem["contract"]["id"] == fixed_id(f"{label}/0/1-16")


def numeric(exe, work, qemu):
    # Input sixteen would overwrite a state register under a naive extension.
    raw = source(work, "overflow", program(16, body="p15+1", args=f"p15:{MAX}," + arguments(15)))
    assert run(exe, "run", raw, "main") == str(MAX+101)
    for option in EXACT:
        image, _, _ = build(exe, raw, BOARD+[option], option)
        assert run(exe, "run-rv64", image) == str(MAX+101)
    for flags, task in [(BOARD, None), (TASK, 1)]:
        image, report, _ = build(exe, raw, flags, f"-{task}")
        site, hit = rows(report)[task]
        assert site["id"] == fixed_id("overflow/0/1-18")
        assert hit["calls"][0]["integers"] == [
            {"name": f"p{k}", "value": str(k+1 if k < 15 else MAX),
             "id": fixed_id(f"overflow/0/1-{k+1}")} for k in range(16)]
        if not task:
            run(exe, "verify-rv64", image, raw, "main", error="E_RV_RANGE")
        elif qemu:
            answer, _ = guest(qemu, image, ICOUNT, status=6)
            assert answer.startswith("ERR 03 ")
            fault = inspect(exe, raw, *flags, "--fault", report["faultKey"], "OMNIS TASK 01 " + answer)
            assert fault["fault"]["site"] == site


def recursive(depth=16):
    # Both old and new frames stay live across calls. The last slot also
    # changes each time, including in the base case.
    args = "p15:p15-1," + ",".join(f"p{k}:p{k}" for k in range(15))
    return fn(1, "walk", params(16), "integer", [
        "if (p15 = 0)\n@-1 then\n@-1-1 return p8\n@-2 else\n"
        f"@-2-1 return p15 + walk({args}) + p14"]) + fn(
            2, "main", [], "integer", [f"return walk(p15:{depth}," + arguments(15) + ")"])


def packages(exe, work, qemu):
    def unit(n):
        return fn(1, "계산 module:M visibility:public", params(16), "integer",
                  [f"return p15*{n} + p8"])
    libs = libraries(exe, work, [unit(10), unit(1)])
    args = arguments(16)
    raw = source(work, "client", fn(1, "main", [], "integer", [
        f"return A::계산({args}) - B::계산({args})"]))
    compare(exe, raw, qemu, "144", ok(0, 144), boards=[""], libs=libs)


def child(value, first):
    # A ticket, a tagged value and a two-word payload all live beyond
    # physical argument registers. Test both register and stack roots.
    pair = "1 record Pair0\n1-1 field lo type:unsigned<64>\n1-2 field hi type:unsigned<64>\n"
    make = fn(2, "make0", [], "result<integer,text>", ["return ok(99)"])
    inputs = params(13) + [("n", "option<integer>"), ("h", "task<integer,text>"), ("w", "Pair0")]
    use = fn(3, "take0", inputs, "result<integer,text>", [
        match("task.wait(h)", ['return err("task")'], [
            "const total value:integer.widen(w.lo)+integer.widen(w.hi)+v+p12",
            some("n", "return ok(total + item)", none="return ok(total - 10)")])])
    extra = f"w:Pair0(lo:11,hi:300),n:{value},h:t"
    args = [extra, arguments(13)]
    call = "take0(" + ",".join(args if first else reversed(args)) + ")"
    return pair + make + use + fn(
        4, "main", [], "result<result<integer,task_reason<text>>,task.start_error>", [
            "const t value:propagate(task.start(make0()))",
            f"const h value:propagate(task.start({call},10000))", "return ok(task.wait(h))"])


def channel():
    worker = fn(1, "deliver", params(15)+[("tx", "channel.send_end<boolean>")],
                "result<boolean,channel.error>", ["return channel.send(tx,p14 = 15)"])
    call = f"deliver(tx:channel.sender(rx),{arguments(15)})"
    return worker + fn(2, "main", [], "result<boolean,channel.error>", [
        "const rx value:propagate(channel.open<boolean>())",
        match(f"task.start({call})", ["return ok(false)"], ["return channel.receive(rx)"])])


def tagged(value, spawn):
    kind = "option<integer>"
    worker = fn(1, "take0", params(15) + [("last", kind)], "result<option<integer>,text>",
                ["return ok(last)"])
    call = f"take0(last:{value},{arguments(15)})"
    if not spawn:
        return worker + fn(2, "main", [], "result<option<integer>,text>", ["return " + call])
    return worker + fn(2, "main", [], "result<result<option<integer>,task_reason<text>>,task.start_error>", [
        f"const h value:propagate(task.scope({call}))", "return ok(task.wait(h))"])


def wide(count, spawn, tagged_last=False):
    # 8 packets * 15 upper words + 8 low words exactly fill 1024 bytes.
    # A tag adds one more word. A normal call transfers the low words
    # directly to the receiver's frame and still fits.
    decl, sample, _ = packet()
    inputs = [(f"x{i}", "Packet") for i in range(count)] + params(16-count)
    if tagged_last:
        inputs[-1] = ("p7", "option<integer>")
    body = "+".join(f"integer.widen(x{i}.x15)*{i+1}" for i in range(count))
    worker = fn(2, "sum0", inputs, "result<integer,text>", [f"return ok({body})"])
    prefix = ("p7:none," + arguments(7)) if tagged_last else arguments(16-count)
    args = ",".join(f"x{i}:record.copy(sample,x15:unsigned<64>.of({i+1}))"
                    for i in reversed(range(count)))
    call = f"sum0({prefix},{args})"
    if not spawn:
        return decl + worker + fn(3, "main", [], "result<integer,text>", [sample, "return " + call])
    return decl + worker + fn(3, "main", [], "result<result<integer,task_reason<text>>,task.start_error>", [
        sample, f"const h value:propagate(task.start({call}))", "return ok(task.wait(h))"])


def limits(exe, work, qemu):
    # main plus the initial call plus 62 recursive calls fit; the next one
    # must stop before a spilled argument can overwrite private scratch.
    raw = source(work, "depth-ok", recursive(62))
    compare(exe, raw, qemu, "2892", ok(0, 2892), boards=[""])
    raw = source(work, "depth-stop", recursive(63))
    run(exe, "run", raw, "main", error="E_RESOURCE")
    image, _, _ = build(exe, raw, BOARD, "-board")
    run(exe, "run-rv64", image, error="E_RESOURCE")
    image, _, _ = build(exe, raw, TASK, "-task")
    if qemu:
        answer, _ = guest(qemu, image, ICOUNT, status=6)
        assert answer.startswith("ERR 05 "), answer

    kind = "result<integer,text>"
    worker = fn(1, "relay", params(15) + [("last", kind)], kind, ["return last"])
    call = f'relay({arguments(15)},last:err("실패"))'
    raw = source(work, "failure", worker + fn(2, "main", [], kind, ["return " + call]))
    assert run(exe, "run", raw) == '실패("실패")'
    image, _, _ = build(exe, raw, BOARD, "-board")
    assert run(exe, "run-rv64", image) == '실패("실패")'
    image, _, output = build(exe, raw, TASK, "-task")
    if qemu:
        answer, _ = guest(qemu, image, ICOUNT)
        assert answer == f'FAIL 08 TEXT {symbol(json.loads(output), "실패"):016x}'
    # A refused spawn would lose this error without a retained local copy.
    raw = source(work, "lost", worker + fn(
        2, "main", [], "result<result<integer,task_reason<text>>,task.start_error>", [
            f"const h value:propagate(task.start({call}))", "return ok(task.wait(h))"]))
    for flags in ([], TASK):
        _, report, _ = build(exe, raw, flags, "-lost", error="E_UNHANDLED")
        assert report["error"]["id"] == fixed_id("lost/0/2-2")


def tasks(exe, work, qemu):
    for first in (False, True):
        for value, result in [("none", 413), ("some(0)", 423), ("some(33)", 456)]:
            raw = source(work, f"child-{first}-{result}", child(value, first))
            compare(exe, raw, qemu, f"성공(성공({result}))", ok(8, result))
    compare(exe, source(work, "channel", channel()), qemu, "성공(참)", ok(1, 1))
    for spawn in (False, True):
        for tag, value, expected in [(1, "none", "없음"), (0, "some(0)", "있음(0)")]:
            raw = source(work, f"tag-{spawn}-{tag}", tagged(value, spawn))
            text = f"성공({expected})"
            compare(exe, raw, qemu, f"성공({text})" if spawn else text, state(tag),
                    boards=() if spawn else [""])
        raw = source(work, f"wide-{spawn}", wide(8, spawn, not spawn))
        info = compare(exe, raw, qemu, "성공(성공(204))" if spawn else "성공(204)", ok(8, 204))
        assert inspect_layout(info, scratch_limit=1024)[0] == (1024 if spawn else 960)
        name = f"excess-{spawn}"
        raw = source(work, name, wide(8 if spawn else 9, spawn, spawn))
        assert run(exe, "run", raw, "main") == ("성공(성공(204))" if spawn else "성공(285)")
        _, report, _ = build(exe, raw, TASK, "-bad", error="E_VIRT_RECORD_FRAME")
        assert report["error"]["id"] == fixed_id(f"{name}/0/3-3"), report["error"]
        assert str(1032 if spawn else 1080) in report["error"]["message"]
        assert "1024" in report["error"]["message"]


def compare_previous(previous, exe, work):
    """Optional comparison with 964b694. Keep the default build independent."""
    folder = work / "baseline"
    folder.mkdir()
    # The compiler accounts for argument strings. Equalize both executable
    # and output path lengths before comparing its allocation counters.
    tools = {}
    for label, tool in [("old", previous), ("new", exe)]:
        target = folder / (label + ".exe")
        copyfile(tool, target)
        assert digest(tool) == digest(target)
        tools[label] = target

    def measure(raw, flags, label, refused=False):
        before = None
        peaks = []
        for name, tool in tools.items():
            path = folder / (label + name + (".elf" if flags else ".obc"))
            if name == "old" and refused:
                assert inspect(tool, raw, *flags, error="E_RV_LIMIT")["phase"] == "target"
                run(tool, "build", raw, path, *flags, error="E_RV_LIMIT")
                assert not path.exists()
                peaks.append(None)
                continue
            result = subprocess.run([tool, "--memory-stats", "build", raw, path, *flags],
                                    capture_output=True, check=True, timeout=120)
            peaks.append(json.loads(result.stderr)["buildPeakBytes"])
            if name == "old":
                before = path.read_bytes()
            elif before is not None:
                assert path.read_bytes() == before, (raw, flags)
        print(label, *peaks, path.stat().st_size)

    print("case beforeBuildPeakBytes afterBuildPeakBytes outputBytes")
    profiles = [[], BOARD, *[BOARD+[x] for x in EXACT], TASK]
    for n in range(8, 17):
        raw = source(folder, f"args-{n}", program(n))
        for i, flags in enumerate(profiles):
            measure(raw, flags, f"{n}-{i}", refused=n>8 and bool(flags))
    for k, code in enumerate([nested_send(), mixed("none"), mixed("some(0)"),
                              all_masks(list(reversed(range(8)))), wide_arguments(True), wide_arguments(False)]):
        measure(source(folder, f"task{k}", code), TASK, f"task{k}")


def plans(exe, plan):
    """Exercise the actual Omnis component, even inputs the front end refuses."""
    def check(name, args, want):
        flags = [part for arg in args for part in ("--arg", json.dumps(arg, separators=(",", ":")))]
        result = run(exe, "run", plan, "주소::"+name, *flags)
        assert result == (f'실패("E_RV_{want}")' if isinstance(want, str) else f"성공({want})"), result

    for n in range(8, 17):
        width = 8 if n == 8 else 16
        tags = [int(j % 2 == n % 2 or j == n-1) for j in range(n)]
        cells = n+1
        frame = [cells, cells, 16*cells, 10, 0]
        order = []
        call = [1, 10, 12, 0, 1, 28]
        for j, tag in enumerate(tags):
            value = 10+j if j < 8 else 40+(j-8)
            marker = (20+j if j < 8 else 56+(j-8)) * tag
            frame.extend([j+1, value, (cells+j+1)*tag, marker])
            order.insert(0, j+width*tag)
            call[6:6] = [n-j, value, marker]
        check("함수틀", [n, 0, 0, 0, 0, tags], frame)
        check("호출순서", [n+1, 0, 1, order], call)
    for invalid_order in [list(range(8)) + [16], list(range(8)) + [9], list(range(15)) + [32]]:
        check("호출순서", [16, 0, 0, invalid_order], "CALL")
    check("함수틀", [16, 0, 0, 0, 0, [0]*15+[2]], "FRAME")
    check("함수틀", [17, 0, 0, 0, 0, [0]*17], "LIMIT")
    check("호출순서", [17, 0, 0, list(range(17))], "LIMIT")
    print("옴니스 입력 배치 · 수신과 발신 18건, 중복·잘못된 표시·한도 초과 6건 대조")


def signatures(exe, work, qemu):
    work = work / "inputs"
    work.mkdir()
    for n in range(8, 17):
        raw = source(work, f"args-{n}", program(n))
        value = 100 + sum(i*i for i in range(1, n+1))
        compare(exe, raw, qemu, str(value), ok(0, value), boards=["", *EXACT])
    invalid(exe, work)
    numeric(exe, work, qemu)
    limits(exe, work, qemu)
    compare(exe, source(work, "walk", recursive()), qemu, "385", ok(0, 385), boards=["", *EXACT])
    packages(exe, work, qemu)
    tasks(exe, work, qemu)
    print("함수 입력 · 8~16개 역순, 재귀·패키지·범위 오류, 상태·권한·1024바이트 경계와 거절 ID 대조")
