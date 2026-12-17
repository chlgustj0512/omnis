"""Compare call-specific notices with unbounded arithmetic and the actual guest."""
import argparse
from itertools import product
import json
import operator
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import ROOT, digest, group, named, read, run, sub
from check_target import inspect, MAX, MIN
from check_virt import TARGET, boot
from check_virt_tasks import ICOUNT, request
from source_fixture import pin
from test_channels import fn


# Include the multiply boundary, the signed minimum and a non-exact double.
VALUES = (MIN, MIN+1, -3037000500, -2, -1, 0, 1, 2, 3037000499, 3037000500, MAX-1, MAX)
ARGS = [("a", "integer"), ("b", "integer")]


def expected(op, a, b):
    if op == "%":
        if not b:
            return ("zero-divisor", 10)
        # Remainder follows the dividend, including when the divisor is negative.
        return (-1 if a < 0 else 1) * (abs(a) % abs(b))
    value = {"+": a+b, "-": a-b, "*": a*b}[op]
    return value if MIN <= value <= MAX else ("integer-range", 3)


def rows(report):
    info = report["valueChecks"]
    assert not info["limited"] and not info["partial"] and not info["unresolved"], info
    result = {}
    for item in info["failures"]:
        task = item.get("task")
        assert task not in result and item["condition"] == "fails-if-reached"
        assert 0 <= item["runtimeIndex"] < len(report["runtimeChecks"])
        site = report["runtimeChecks"][item["runtimeIndex"]]
        assert site["condition"] == "value-dependent"
        result[task] = (site, item)
    return result


def suite(exe, work, previous, qemu):
    n = warned = boots = checked = 0

    def review(src, *flags):
        report = inspect(exe, src, *flags)
        if previous:
            before = inspect(previous, src, *flags)
            assert {k: v for k, v in report.items() if k != "valueChecks"} == before
        return report

    def compare(src, flags, report, answers):
        nonlocal boots, checked
        if not qemu:
            return
        image = work / f"run{boots}.elf"
        rec = json.loads(run(exe, "build", src, image, *flags))
        assert rec["sha256"] == digest(image) == report["sha256"]
        assert rec["faultKey"] == report["faultKey"] and "valueChecks" not in rec
        hits = rows(report)
        log = boot(qemu, image, b"", 6 if hits else 0, options=ICOUNT, max_output=2048)
        lines = log.decode().splitlines()
        assert len(lines) == len(answers)
        for task, (line, answer) in enumerate(zip(lines, answers, strict=True), 1):
            prefix = f"OMNIS TASK {task:02x} "
            if isinstance(answer, int):
                assert line == prefix + f"OK 00 {answer % (1 << 64):016x}", (line, answer)
            else:
                reason, code = answer
                assert line.startswith(prefix + f"ERR {code:02x} "), (line, answer)
                fault = inspect(exe, src, *flags, "--fault", rec["faultKey"], line)["fault"]
                assert fault["task"] == task and fault["site"] == hits[task][0]
                assert fault["site"]["reason"] == reason
                checked += 1
        boots += 1

    pairs = list(product(VALUES, repeat=2))
    for op in "+-*%":
        for start in range(0, len(pairs), 16):
            code = fn(1, "calc", ARGS, "integer", [f"return a {op} b"])
            chunk = pairs[start:start+16]
            names = [f"case{i}" for i in range(len(chunk))]
            answers = [expected(op, a, b) for a, b in chunk]
            for j, (a, b) in enumerate(chunk):
                code += fn(j+2, names[j], [], "integer", [f"반환 calc(b:({b}),a:({a}))"])
            src = work / "한계.omni"
            src.write_bytes(code.encode())
            flags = [TARGET, *request(names)]
            report = review(src, *flags)
            predicted = rows(report)
            assert report["valueChecks"]["callsVisited"] == len(chunk)
            for j, ((a, b), answer) in enumerate(zip(chunk, answers, strict=True), 1):
                assert (j in predicted) == isinstance(answer, tuple), (op, a, b, answer, predicted)
                if j in predicted:
                    site, item = predicted[j]
                    call, = item["calls"]
                    assert (call["function"], call["callee"]) == (names[j-1], "calc")
                    assert call["integers"] == [{"name": "a", "value": str(a)}, {"name": "b", "value": str(b)}]
                    assert (site["function"], site["operation"], site["reason"]) == ("calc", op, answer[0])
                    assert [item["left"], item["operand"]] == [str(a), str(b)]
                    warned += 1
                n += 1
            assert report["valueChecks"]["passed"] == len(chunk) - len(predicted)
            compare(src, flags, report, answers)
    print(f"호출별 산술 · {n}건 중 중단 {warned}건, 정상 {n-warned}건, 가상 기기 부팅 {boots}회, 오류 위치 {checked}건 대조")

    code = f"""1 함수 선택계산
1-1 입력 x 종류:정수
1-2 출력 정수
1-3 조건 값:(x < 0)
1-3-1 참일때
1-3-1-1 반환 41
1-3-2 거짓일때
1-3-2-1 반환 (x + {MAX}) + 1

2 function relay
2-1 input n type:integer
2-2 output integer
2-3 변수 현재 종류:정수 값:n
2-4 바꾸기 대상:현재 값:(현재 - 1)
2-5 return 선택계산(현재)

3 함수 반전
3-1 입력 x 종류:정수
3-2 출력 정수
3-3 반환 (-x)

4 함수 횟수
4-1 입력 x 종류:정수
4-2 출력 정수
4-3 반복 방식:정해진횟수 횟수:x
4-3-1 반환 1
4-4 반환 0
"""
    expressions = ["relay(2)", "relay(1)", "relay(0)", f"반전({MIN})", "횟수(-1)",
                   "relay(0) + 1", f"relay(0) + {MAX}", "relay(반전(-1))"]
    overflow = ("integer-range", 3)
    answers = [overflow, overflow, 41, overflow, ("domain", 4), 42, overflow, overflow]
    names = [f"probe{j}" for j in range(len(expressions))]
    for j, expr in enumerate(expressions):
        code += fn(5+j, names[j], [], "integer", ["return " + expr])
    src = work / "경유.omni"
    doc = work / "경유.ons"
    src.write_text(pin(code, "경유", 0, True), "utf8")
    run(exe, "pack", doc, src)
    flags = [TARGET, *request(names)]
    saved = group(work)
    report = review(doc, *flags)
    hits = rows(report)
    assert set(hits) == {1, 2, 4, 5, 7, 8}
    data = read(doc)
    leaf = named(data, "선택계산")
    assert hits[1][0]["id"] == hits[2][0]["id"]
    assert hits[1][0]["instruction"] < hits[2][0]["instruction"]
    assert hits[2][0] == hits[8][0]
    for task in (1, 2, 8):
        first, second = hits[task][1]["calls"]
        root, relay = named(data, names[task-1]), named(data, "relay")
        assert first["functionId"] == root["id"] and first["calleeId"] == second["functionId"] == relay["id"]
        assert second["calleeId"] == hits[task][0]["functionId"] == leaf["id"]
        assert first["id"] == sub(data, root)[-1]["id"] and second["id"] == sub(data, relay)[-1]["id"]
        assert second["integers"] == [{"name": "x", "value": "1" if task == 1 else "0", "id": sub(data, leaf)[0]["id"]}]
    assert hits[4][1]["operand"] == str(MIN) and hits[5][1]["operand"] == "-1"
    assert hits[7][1]["calls"] == [] and hits[7][1]["left"] == "41"
    human = run(exe, "check-target", doc, *flags)
    assert "x=1" in human and "x=0" in human and second["id"] in human
    assert saved == group(work)
    compare(doc, flags, report, answers)

    for j, name in enumerate(names):
        board = review(doc, "--rv64", name)
        predicted = rows(board)
        assert bool(predicted) == (j+1 in hits)
        if predicted:
            assert predicted[None][0]["id"] == hits[j+1][0]["id"]
        image = work / f"board{j}.elf"
        run(exe, "build", doc, image, "--rv64", name)
        assert digest(image) == board["sha256"]
        fault = ("E_DOMAIN" if j == 4 else "E_RV_RANGE") if predicted else None
        output = run(exe, "verify-rv64", image, doc, name, error=fault)
        if not fault:
            assert int(output) == answers[j]
    # A separate simple program allows arbitrary precision in both profiles.
    src.write_text(fn(1, "step", ARGS, "integer", ["return a+b"]) +
                   fn(2, "main", [], "integer", [f"return step(a:{MAX},b:1)"]), "utf8")
    for opts in ((), ("--rv64", "main", "--exact")):
        exact = review(src, *opts)
        assert "valueChecks" not in exact and not exact["runtimeChecks"]

    sample = ROOT / "examples/rv64/호출경계.omni"
    flags = [TARGET, *request(["첫번째", "두번째", "주함수"])]
    demo = review(sample, *flags)
    hits = rows(demo)
    assert set(hits) == {1, 2} and hits[1][0]["line"] == hits[2][0]["line"] == 4
    assert hits[1][0]["instruction"] < hits[2][0]["instruction"]
    for label, value in (("첫번째", MAX+2), ("두번째", MAX+1), ("주함수", MAX)):
        assert run(exe, "run", sample, label) == str(value)
    compare(sample, flags, demo, [overflow, overflow, MAX])

    # Choose one of the same two calls using the compared values. In the
    # untaken branch the call may overflow, but this path must not inherit it.
    pairs = list(product((MIN, -1, 0, MAX), repeat=2))
    names = [f"branch{i}" for i in range(len(pairs))]
    operators = [("=", operator.eq), ("!=", operator.ne), ("<", operator.lt),
                 (">", operator.gt), ("<=", operator.le), (">=", operator.ge)]
    selected = 0
    for op, predicate in operators:
        code = f"""1 함수 조건검사
1-1 입력 a 종류:정수
1-2 입력 b 종류:정수
1-3 출력 정수
1-4 조건 값:(a {op} b)
1-4-1 참일때
1-4-1-1 반환 위험(1)
1-4-2 거짓일때
1-4-2-1 반환 위험(0)
"""
        code += fn(2, "위험", [("n", "integer")], "integer", [f"return {MAX} + n"])
        for j, (a, b) in enumerate(pairs):
            code += fn(3+j, names[j], [], "integer", [f"return 조건검사(b:({b}),a:({a}))"])
        src.write_bytes(code.encode())
        flags = [TARGET, *request(names)]
        report = review(src, *flags)
        hits = rows(report)
        assert hits.keys() == {j for j, pair in enumerate(pairs, 1) if predicate(*pair)}
        assert all(hit["calls"][1]["path"] == "1-4-1-1" for _, hit in hits.values())
        selected += len(hits)
        compare(src, flags, report, [overflow if predicate(*pair) else MAX for pair in pairs])
    print(f"정수 비교 · 여섯 조건 {len(operators)*len(pairs)}건 중 중단을 선택한 경로 {selected}건")

    # Depth and work exhaustion must leave all general checks intact.
    for kind in ("cycle", "tree"):
        if kind == "cycle":
            text = fn(1, "main", [], "integer", ["return main()+1"])
        else:
            text = fn(1, "main", [], "integer", ["return tree0(0)"])
            for j in range(12):
                expr = f"tree{j+1}(x) + tree{j+1}(x)" if j < 11 else "x + 1"
                text += fn(j+2, f"tree{j}", [("x", "integer")], "integer", ["return " + expr])
        src.write_bytes(text.encode())
        report = review(src, TARGET)
        summary = report["valueChecks"]
        assert report["runtimeChecks"] and summary["partial"] and summary["limited"], summary
        assert not summary["failures"]
        if kind == "tree":
            assert summary["instructions"] == 32768
            text += fn(14, "later", [], "integer", [f"return tree11({MAX})"])
            src.write_bytes(text.encode())
            more = review(src, TARGET, *request(["main", "later"]))["valueChecks"]
            assert more["limited"] and more["incompleteTasks"] == [1]
            hit, = more["failures"]
            assert hit["task"] == 2 and hit["calls"][0]["function"] == "later"
            assert 16384 < more["instructions"] <= 32768
        else:
            assert summary["callsVisited"] == 12
    print(f"입력 전달 · 분기·변수·반환과 고정 ID, 보드 {len(expressions)}건, 분석 한도 두 종류, 총 기기 부팅 {boots}회"
          + (" · 직전판의 기존 보고 항목 일치" if previous else ""))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--qemu", type=Path)
    a = parser.parse_args()
    with TemporaryDirectory() as folder:
        suite(a.exe.resolve(strict=True), Path(folder), a.previous.resolve(strict=True) if a.previous else None,
              a.qemu.resolve(strict=True) if a.qemu else None)
