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


def observe(tool, image, entry, x, limit):
    p = subprocess.run([tool, "--run-memory", str(limit), "--memory-stats", "run-many", image,
                        "--usage", "--case", entry, "--arg", str(x)], capture_output=True, timeout=30)
    errors = p.stderr.decode().splitlines()
    usage = json.loads(errors.pop())
    assert usage["runPeakBytes"] <= usage["runLimitBytes"] == limit and usage["runsStarted"] == 1
    if p.returncode:
        assert p.returncode == 3 and not p.stdout and any(
            "E_RESOURCE" in line and "--run-memory" in line for line in errors), errors
        return None
    assert not errors
    row, = json.loads(p.stdout)["results"]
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
    source.write_bytes(body.encode())
    run(exe, "build", source, image)
    cases = [["main", str(X), k] for k in ("true", "false", "true")]
    for limit in ("16KiB", "64KiB"):
        rows = json.loads(run(exe, "--run-memory", limit, "run-many", image, "--usage", *command(cases)))
        a, b, c = [r["value"] for r in rows["results"]]
        assert a == c and a.startswith("성공(") and a.endswith(")") and b == '실패("정지")'
        assert json.loads(a[3:-1]) == [X*2, X*3, X-1]


def file_cases(exe, home, checker):
    # A child can run out of resources even when the host exits normally.
    # Count the two failure paths separately. Neither is a completed read.
    from check_seek_share import LIB, Suite, host_value, prepare
    project, edit = prepare(home)
    copied, _ = Suite(home, exe).edit("shared", *edit)
    for name, value in (("녹음", -32768), ("지형", 65535)):
        for folder in (project, copied):
            image = home / (name + folder.name + ".obc")
            run(exe, "build", folder/(name + ".omni"), image,
                "--lock", folder/(name + ".lock"), "--library", folder/LIB.name)
            for quantum in (1, 32):
                rows, totals = [], Counter()
                for n in range(4096, 12289, 256):
                    p = subprocess.run([exe, "--run-memory", str(n), "run", image, "조회",
                                        "--task-quantum", str(quantum), "--read-file", home/(name + ".bin")],
                                       capture_output=True, timeout=30)
                    answer = p.stdout.decode().strip()
                    if p.returncode:
                        assert p.returncode == 3 and not p.stdout and b"E_RESOURCE" in p.stderr
                        totals["실행기 중단"] += 1
                    elif answer == "성공(실패(작업중단(자원중단)))":
                        assert not p.stderr
                        totals["작업 중단"] += 1
                    else:
                        assert not p.stderr and answer == host_value(value), (n, answer)
                        totals["정상"] += 1
                    rows.append((n, answer if answer == host_value(value) else None))
                assert totals["정상"] > 0
                check_series(exe, checker, rows)
                print(name, folder.name, quantum, next(n for n, s in rows if s is not None), dict(totals))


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
    print("실행 한도 · 큰 정수 개별·일괄 6쌍, 결과 속 목록·실패, 한도 증가 후 중단·변경 판별")
    if prior:
        compare(exe, prior, checker, image, source)
    if files:
        file_cases(exe, home, checker)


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
