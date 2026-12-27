"""A finished calculation must survive output. Compare answers independently of the Omnis tool."""
import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from check_call_storage import fn, pin
from check_refactor import ROOT, run
from check_usage import command

X = 2**1024 + 11
LIMITS = range(7296, 7937, 128)


def program():
    args = [("x", "integer")]
    ordered = "digits(a:x+1,b:x+2,c:x+3)"
    return "".join([
        fn(1, "digits", [(k, "integer") for k in "abc"], "integer", ["return a*100+b*10+c"]),
        fn(2, "ordered", args, "integer", ["return " + ordered]),
        fn(3, "rotated", args, "integer", ["return digits(b:x+2,c:x+3,a:x+1)"]),
        fn(4, "middle", args, "integer", ["return x*5+" + ordered + "+x"]),
        fn(5, "siblings", args, "integer", ["return ordered(x)+rotated(x)"]),
        fn(6, "opposite", args, "integer", ["return rotated(x)+ordered(x)"]),
    ])


def budget_run(tool, limit, *args):
    p = subprocess.run([tool, "--run-memory", str(limit), "--memory-stats", *map(str, args)],
                       capture_output=True, timeout=30)
    errors = p.stderr.decode().splitlines()
    usage = json.loads(errors.pop())
    assert usage["runPeakBytes"] <= usage["runLimitBytes"] == limit and usage["runsStarted"] == 1
    if p.returncode:
        assert p.returncode == 3 and not p.stdout and any(
            "E_RESOURCE" in line and "--run-memory" in line for line in errors), errors
        return None
    assert not errors
    return p.stdout.decode().strip()


def observe(tool, image, entry, x, limit):
    answer = budget_run(tool, limit, "run-many", image, "--usage", "--case", entry, "--arg", x)
    if answer is None:
        return None
    row, = json.loads(answer)["results"]
    expected = 111*x+123
    if entry == "middle":
        expected += 6*x
    elif entry in ("siblings", "opposite"):
        expected *= 2
    assert row["value"] == str(expected) and row["state"]
    return row["state"]


def inspect(exe, checker, pairs):
    def record(n, value):
        state = "없음" if value is None else "있음(" + json.dumps(value, ensure_ascii=False) + ")"
        return f"측정(한도:{n},결과값:{state})"

    data = "[" + ",".join(record(*row) for row in pairs) + "]"
    return run(exe, "run", checker, "확인", "--arg", data)


def check_series(exe, checker, pairs):
    first = next((n for n, value in pairs if value is not None), None)
    expected = "성공(없음)" if first is None else f"성공(있음({first}))"
    reply = inspect(exe, checker, pairs)
    assert reply == expected, (reply, expected)


def compare(exe, prior, checker, image, source):
    old = image.with_suffix(".previous.obc")
    run(prior, "build", source, old)
    assert old.read_bytes() == image.read_bytes()
    totals = Counter()
    for name in ("ordered", "middle", "siblings", "opposite"):
        for x, limits in ((2, range(768, 2113, 64)), (X, range(3072, 8449, 128))):
            pairs = []
            for n in limits:
                a, b = (observe(tool, image, name, x, n) for tool in (prior, exe))
                assert a is None or a == b, (name, x, n, a, b)
                totals[a is not None, b is not None] += 1
                pairs.append((n, b))
            check_series(exe, checker, pairs)
    previous = [(n, observe(prior, image, "ordered", X, n)) for n in LIMITS]
    print("직전판 경계 진단", inspect(exe, checker, previous))
    print("양쪽 성공, 새로 성공, 새로 실패, 양쪽 거절",
          *(totals[k] for k in ((True, True), (False, True), (True, False), (False, False))))


def returned_list(exe, home):
    # Preserve an indirectly referenced list and its big integers across
    # return, failure propagation and the final collection in a batch.
    source, image = home / "nested.omni", home / "nested.obc"
    kind = "result<list<integer>,text>"
    body = fn(1, "pack0", [("values", "list<integer>"), ("on0", "boolean")], kind, [
        'if value:on0\n@-1 then\n@-1-1 return ok(values)\n@-2 else\n@-2-1 return err("정지")'])
    body += fn(2, "main", [("x", "integer"), ("on0", "boolean")], kind, [
        "return ok(propagate(pack0(values:[x*2,x*3,x-1],on0:on0)))"])
    # Indexing an optional item adds another tag. A missing slot is
    # different from a present slot whose value is absent.
    body += fn(3, "hold", [("n", "integer")], "list<option<option<integer>>>", [
        "var xs type:list<option<integer>> value:[none]",
        "loop mode:times count:n-1\n@-1 set target:xs value:list.append(xs,some(list.length(xs)+1))",
        "return [list.at(xs,1),list.at(xs,2),list.at(xs,n),list.at(xs,n+1)]"])
    source.write_bytes(body.encode())
    run(exe, "build", source, image)
    for verb, path in (("go", source), ("run", image)):
        answer = budget_run(exe, 128*1024, verb, path, "hold", "--arg", 1024)
        assert answer == "[있음(없음), 있음(있음(2)), 있음(있음(1024)), 없음]", answer
    cases = [["main", str(X), k] for k in ("true", "false", "true")]
    for limit in ("16KiB", "64KiB"):
        rows = json.loads(run(exe, "--run-memory", limit, "run-many", image, "--usage", *command(cases)))
        a, b, c = [r["value"] for r in rows["results"]]
        assert a == c and a.startswith("성공(") and a.endswith(")") and b == '실패("정지")'
        assert json.loads(a[3:-1]) == [X*2, X*3, X-1]


def task_source():
    args = [("x", "integer")]
    result = "result<list<integer>,task_reason<text>>"
    text = fn(1, "work", args, "result<list<integer>,text>", [
        'if value:x=0\n@-1 then\n@-1-1 return err("보류")\n@-2 else\n@-2-1 return ok([x,x+1,x+2])'])
    for index, name in enumerate(("wrap", "scoped", "stopped", "twice"), 2):
        start = "task.scope" if name == "scoped" else "task.start"
        fuel = ",1" if name == "stopped" else ""
        kind, body = result, "task.wait(job)"
        if name == "twice":
            kind, body = f"list<{result}>", f"[{body},{body}]"
        text += fn(index, name, args, f"result<{kind},task.start_error>", [
            f"const job value:propagate({start}(work(x){fuel}))", f"return ok({body})"])
    text += f"6 record Saved\n6-1 field answer type:{result}\n6-2 field label type:integer\n"
    text += fn(7, "save0", args, "result<Saved,task.start_error>", [
        "const job value:propagate(task.start(work(x)))",
        "const saved0 value:Saved(answer:task.wait(job),label:1)",
        "return ok(record.copy(saved0,label:2))"])
    return pin(text, "handoff", 0, True)


STOP = "실패(작업중단(자원중단))"


def task_cases(exe, home, checker, prior):
    from check_task_states import cancel_blocked

    source, image = home/"handoff.omni", home/"handoff.obc"
    source.write_bytes(task_source().encode())
    run(exe, "build", source, image)
    cancel, blocked = home/"cancel.omni", home/"cancel.obc"
    cancel.write_bytes(cancel_blocked().encode())
    run(exe, "build", cancel, blocked)

    # The parent may receive a child stop before the actual work fits.
    # Both a delivered cause and a completed calculation are observable.
    done = "성공([7, 8, 9])"
    fail = '실패(실행실패("보류"))'
    cancelled = "성공(실패(작업중단(취소)))"
    for q in (1, 32):
        for verb, path in (("run", image), ("go", source)):
            def check(name, x, n, value):
                got = budget_run(exe, n, verb, path, name, "--arg", x, "--task-quantum", q)
                assert got == value, (verb, name, x, n, q, got, value)

            check("wrap", 7, 128, None)
            check("wrap", 7, 1024, "실패(시작공간부족)")
            for name in ("wrap", "scoped"):
                check(name, 7, 1792, f"성공({STOP})")
                check(name, 7, 1951, f"성공({STOP})")
                check(name, 7, 1952, f"성공({done})")
                check(name, 7, 2096, f"성공({done})")
                check(name, 0, 1792, f"성공({fail})")
            check("stopped", 7, 1728, f"성공({STOP})")
            check("stopped", 7, 32768, f"성공({STOP})")
            check("twice", 7, 2039, f"성공([{STOP}, {STOP}])")
            for limit in (2040, 2048, 2176):
                check("twice", 7, limit, f"성공([{done}, {done}])")
            check("save0", 7, 2127, f"성공(Saved(answer: {STOP}, label: 2))")
            for limit in (2128, 2144, 2272):
                check("save0", 7, limit, f"성공(Saved(answer: {done}, label: 2))")
            check("save0", X, 32768, f"성공(Saved(answer: 성공([{X}, {X+1}, {X+2}]), label: 2))")
            target = blocked if verb == "run" else cancel
            assert budget_run(exe, 1856, verb, target, "main", "--task-quantum", q) == cancelled
    print("작업 결과 인계 · 원문과 명령 파일, 교대 1·32, 시작 거절·자원 중단·취소·실패·반복 수신·묶음 복사")
    if not prior:
        return

    totals = Counter()
    old = image.with_suffix(".old.obc")
    run(prior, "build", source, old)
    assert old.read_bytes() == image.read_bytes()
    for name, x, outcome in (("wrap", 7, done), ("wrap", 0, fail), ("scoped", 7, done),
                             ("stopped", 7, STOP), ("twice", 7, f"[{done}, {done}]"),
                             ("save0", 7, f"Saved(answer: {done}, label: 2)")):
        for q in (1, 32):
            completed = []
            expected = f"성공({outcome})"
            limited = f"성공({outcome.replace(done, STOP)})" if done in outcome else f"성공({STOP})"
            for n in range(1824, 2529, 32):
                a, b = (budget_run(t, n, "run", image, name, "--arg", x, "--task-quantum", q)
                        for t in (prior, exe))
                assert b in (expected, limited) and a in (None, expected, limited), (name, n, a, b)
                assert a != expected or b == expected, (name, n, a, b)
                if a == b:
                    totals["동일"] += 1
                elif b == limited:
                    totals["중단 사유 복원"] += 1
                else:
                    totals["실패 사유 복원" if x == 0 else "목록 반환 복원"] += 1
                completed.append((n, b if b == expected else None))
            check_series(exe, checker, completed)
    print("작업 전달 대조", dict(totals))


def file_cases(exe, home, checker, prior):
    # A child can run out of resources even when the host exits normally.
    # Count the two failure paths separately. Neither is a completed read.
    from check_seek_share import LIB, Suite, host_value, prepare
    project, edit = prepare(home)
    copied, _ = Suite(home, exe).edit("shared", *edit)
    empty = home/"empty.bin"
    empty.write_bytes(b"")
    counts = Counter()
    for name, value in (("녹음", -32768), ("지형", 65535)):
        raw = home/(name + ".bin")
        labels = {None: "실행기 중단", f"성공({STOP})": "작업 중단", host_value(value): "정상"}
        for folder in (project, copied):
            image = home / (name + folder.name + ".obc")
            run(exe, "build", folder/(name + ".omni"), image,
                "--lock", folder/(name + ".lock"), "--library", folder/LIB.name)
            for quantum in (1, 32):
                rows = []

                def read(tool, limit, path):
                    return budget_run(tool, limit, "run", image, "조회", "--task-quantum", quantum,
                                      "--read-file", path)

                assert read(exe, 12288, empty) == host_value(None)
                for n in range(4096, 12289, 256):
                    answer = read(exe, n, raw)
                    assert answer in labels and answer is not None, (n, answer)
                    before = read(prior, n, raw) if prior else None
                    assert before in labels and (before != host_value(value) or before == answer)
                    counts[(labels[before] if prior else "비교 생략", labels[answer])] += 1
                    rows.append((n, answer if answer == host_value(value) else None))
                assert any(s is not None for _, s in rows)
                check_series(exe, checker, rows)
                print(name, folder.name, quantum, next(n for n, s in rows if s is not None))
    print("파일 작업 대조", dict(counts))


def main(exe, prior, home, files):
    source, image, checker = home/"calls.omni", home/"calls.obc", home/"check.obc"
    source.write_bytes(pin(program(), "output-budget", 0, True).encode())
    run(exe, "build", source, image)
    run(exe, "build", ROOT/"src/tools/실행한도검사.omni", checker)
    check_series(exe, checker, [(1, None), (2, None)])
    check_series(exe, checker, [(1, None), (2, ""), (3, "")])
    for last, code in [((2, "a"), "E_ORDER"), ((1, "a"), "E_ORDER"),
                       ((3, None), "E_LOST"), ((3, "b"), "E_CHANGED")]:
        answer = inspect(exe, checker, [(2, "a"), last])
        assert answer == f'실패(한도문제(코드: "{code}", 직전: 2, 현재: {last[0]}))', answer

    # One allowance above a passing limit used to fail. Check the full
    # answer too, since a stable wrong answer would pass the trend check.
    assert observe(exe, image, "ordered", X, 1024) is None
    rows = []
    for n in LIMITS:
        rows.append((n, observe(exe, image, "ordered", X, n)))
        assert rows[-1][1] is not None
        assert run(exe, "--run-memory", n, "run", image, "ordered", "--arg", X) == str(111*X+123)
    check_series(exe, checker, rows)
    returned_list(exe, home)
    task_cases(exe, home, checker, prior)
    print("실행 한도 · 큰 정수 개별·일괄 6쌍, 결과 속 목록·실패, 한도 증가 후 중단·변경 판별")
    if prior:
        compare(exe, prior, checker, image, source)
    if files:
        file_cases(exe, home, checker, prior)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--prior-exe", type=Path)
    cli.add_argument("--files", action="store_true")
    opts = cli.parse_args()
    with TemporaryDirectory(prefix="실행 한도 ") as folder:
        main(opts.exe.resolve(strict=True), opts.prior_exe, Path(folder), opts.files)
