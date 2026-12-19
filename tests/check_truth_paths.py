"""Three truth values are observable inputs. An untracked value has none of them."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from check_byte_cases import expand, fixture
from check_call_values import rows
from check_common_semantics import (DISK, FILE, ICOUNT, MAX, TARGET, TRACE, boot, device, digest,
                                    fn, forms, guest, ok, options, pack, pack_disk, preview, run)
from check_refactor import ROOT, group, named, read, sub
from check_virt_tasks import request


# Rows are left=false/true/unknown, columns right=false/true/unknown.
# These explicit tables do not reuse the implementation's evaluation rules.
TABLES = [
    ("아님 x",       "TTTFFFUUU"),
    ("x and y",     "FFFFTUFUU"),
    ("x 또는 y",     "FTUTTTUTU"),
    ("x = y",       "TFUFTUUUU"),
    ("x != y",      "FTUTFUUUU"),
    ("not (x != y)", "TFUFTUUUU"),
    ("x and (y or 참)", "FFFTTTUUU"),
]
LITERAL = {"F": "거짓", "T": "true", "U": "논리.모름"}
FIELD = {"F": "false", "T": "true", "U": "unknown"}


def branch(expr):
    return (f"조건 값:({expr})\n@-1 모름일때\n@-1-1 반환 n+1\n"
            "@-2 거짓일때\n@-2-1 return 20\n@-3 참일때\n@-3-1 return 10")


def built(exe, doc, flags, previous):
    before = group(doc.parent)
    report = preview(exe, doc, *flags)
    prior = None
    if previous:
        other = preview(previous, doc, *flags)
        prior = other.pop("valueChecks")
        assert other == {k: v for k, v in report.items() if k != "valueChecks"}
    assert before == group(doc.parent)
    image = doc.with_suffix(".elf")
    run(exe, "build", doc, image, *flags)
    assert digest(image) == report["sha256"]
    return report, image, prior


def table(exe, work, qemu, previous):
    total = stops = prior_gaps = prior_hits = boots = 0
    for number, (expr, answers) in enumerate(TABLES):
        helper = fn(1, "choose", [("x", "logic"), ("y", "logic"), ("n", "integer")],
                    "integer", [branch(expr)])
        inputs = [(x, y) for x in "FTU" for y in "FTU"]
        names = [f"case{k}" for k in range(len(inputs))]
        code = helper
        for k, (x, y) in enumerate(inputs):
            code += fn(k+2, names[k], [], "integer",
                       [f"return choose(y:{LITERAL[y]},n:{MAX},x:{LITERAL[x]})"])
        paths = forms(exe, work, f"logic{number}", code)
        doc = paths[1]
        package = read(doc)
        left, right, limit, *_ = sub(package, named(package, "choose"))
        flags = [TARGET, *request(names)]
        report, image, prior = built(exe, doc, flags, previous)
        hits = rows(report)
        assert set(hits) == {k for k, result in enumerate(answers, 1) if result == "U"}, expr
        source_hits = rows(preview(exe, paths[0], *flags))
        assert source_hits.keys() == hits.keys()
        for task, (site, detail) in hits.items():
            # Packing can reorder roots and changes filenames and line numbers.
            raw, witness = source_hits[task]
            assert raw["id"] == site["id"] and raw["functionId"] == site["functionId"]
            for key in ("id", "functionId", "calleeId", "truths", "integers"):
                assert witness["calls"][0][key] == detail["calls"][0][key]
        if prior:
            prior_gaps += len(prior["incompleteTasks"])
            prior_hits += len(prior["failures"])
        if hits:
            message = run(exe, "check-target", doc, *flags)
            assert "x=모름" in message and "y=" in message and "n=" + str(MAX) in message
        lines = []
        if qemu:
            lines = boot(qemu, image, b"", 6 if hits else 0, options=ICOUNT, max_output=2048).decode().splitlines()
            assert len(lines) == len(inputs)
            boots += 1
        for task, ((x, y), answer) in enumerate(zip(inputs, answers, strict=True), 1):
            name = names[task-1]
            expected = {"U": MAX+1, "T": 10, "F": 20}[answer]
            for path in paths:
                assert run(exe, "run", path, name) == str(expected), (expr, x, y, path)
            if task in hits:
                site, detail = hits[task]
                assert (site["operation"], site["reason"]) == ("+", "integer-range")
                call, = detail["calls"]
                assert call["id"] == sub(package, named(package, name))[-1]["id"]
                assert call["integers"] == [dict(name="n", id=limit["id"], value=str(MAX))]
                assert call["truths"] == [dict(name="x", id=left["id"], value=FIELD[x]),
                                          dict(name="y", id=right["id"], value=FIELD[y])]
            if qemu:
                line = lines[task-1]
                prefix = f"OMNIS TASK {task:02x} "
                if task in hits:
                    assert line.startswith(prefix + "ERR 03 "), line
                    fault = preview(exe, doc, *flags, "--fault", report["faultKey"], line)["fault"]
                    assert fault["site"] == hits[task][0] and fault["task"] == task
                else:
                    assert line == prefix + f"OK 00 {expected:016x}", line
        total += len(inputs)
        stops += len(hits)
    print("논리 분기 · 전체", total, "중단", stops, "정상", total-stops, "기기 부팅", boots)
    if previous:
        print("직전판 · 추적 중단", prior_gaps, "호출별 중단 경고", prior_hits)


def short(exe, work, qemu, previous):
    # unknown needs the right operand for both operators. A decisive left
    # operand must skip the very same arithmetic error.
    for op, skip in (("and", "F"), ("or", "T")):
        code = fn(1, "choose", [("x", "logic"), ("n", "integer")], "integer",
                  [branch(f"x {op} ((1 % n) = 0)")])
        names = ["no", "yes", "maybe"]
        for k, val in enumerate("FTU"):
            code += fn(k+2, names[k], [], "integer", [f"return choose(n:0,x:{LITERAL[val]})"])
        paths = forms(exe, work, "short-" + op, code)
        flags = [TARGET, *request(names)]
        report, image, _ = built(exe, paths[1], flags, previous)
        hits = rows(report)
        assert set(hits) == {i for i, value in enumerate("FTU", 1) if value != skip}
        if qemu:
            lines = boot(qemu, image, b"", 6, options=ICOUNT, max_output=2048).decode().splitlines()
            assert len(lines) == 3
        for task, name in enumerate(names, 1):
            for path in paths:
                if task in hits:
                    run(exe, "run", path, name, error="E_ZERO_DIVIDE")
                else:
                    assert run(exe, "run", path, name) == ("10" if skip == "T" else "20")
            if task in hits:
                assert hits[task][0]["reason"] == "zero-divisor"
            if qemu:
                line = lines[task-1]
                if task in hits:
                    assert line.startswith(f"OMNIS TASK {task:02x} ERR 0a "), line
                    site = preview(exe, paths[1], *flags, "--fault", report["faultKey"], line)["fault"]
                    assert site["site"] == hits[task][0] and site["task"] == task
                else:
                    assert line == f"OMNIS TASK {task:02x} OK 00 {10 if skip == 'T' else 20:016x}"
    print("오른쪽 식 · 참·거짓으로 생략 2건, 모름 포함 나머지 연산 오류 4건")


def gap(exe, work):
    # Text comparisons are outside this scalar walk. Do not turn the missing
    # operand into a tracked false or a tracked third truth value.
    code = fn(1, "choose", [("n", "integer")], "integer",
              [branch('논리.모름 and ("a" != "b")')])
    code += fn(2, "main", [], "integer", [f"return choose({MAX})"])
    _, doc, _ = forms(exe, work, "gap", code)
    info = preview(exe, doc, TARGET, "--task", "main")
    summary = info["valueChecks"]
    assert info["runtimeChecks"] and not summary["failures"] and not summary["passed"]
    assert summary["partial"] and summary["incompleteTasks"] == [1]
    assert run(exe, "run", doc, "main") == str(MAX+1)


def example(exe, work, qemu, previous):
    source = ROOT / "examples/rv64/미확인집계.omni"
    names = ["미확인", "취소됨", "한도초과", "한도안"]
    for name, expected in zip(names, [str(MAX+1), str(MAX), '실패("E_RANGE")', "성공(42)"], strict=True):
        assert run(exe, "run", source, name) == expected
    _, doc, _ = forms(exe, work, "example", source.read_text(encoding="utf8"))
    flags = [TARGET, *request(names)]
    report, image, _ = built(exe, doc, flags, previous)
    summary = report["valueChecks"]
    hit, = summary["failures"]
    assert hit["task"] == 1 and not summary["incompleteTasks"] and summary["passed"] == 1
    assert not summary["partial"]
    results = summary["outcomes"]
    assert [row["kind"] for row in results] == ["fault", "value", "error", "ok"]
    assert results[0]["runtimeIndex"] == hit["runtimeIndex"] and results[1]["value"] == str(MAX)
    package = read(doc)
    origin = results[2]["origin"]
    addition, = [node for node in sub(package, named(package, "한도누적"))
                 if node["attributes"].get("name") == "다음값"]
    assert origin["id"] == addition["id"]
    assert origin["operation"] == "+" and results[2]["code"] == "E_RANGE"
    assert results[3]["value"] == "42"
    site = report["runtimeChecks"][hit["runtimeIndex"]]
    assert site["function"] == "미확인누적" and site["operation"] == "+"
    if qemu:
        lines = boot(qemu, image, b"", 6, options=ICOUNT, max_output=2048).decode().splitlines()
        assert lines[0].startswith("OMNIS TASK 01 ERR 03 ")
        assert lines[1:] == ["OMNIS TASK 02 " + ok(0, MAX), "OMNIS TASK 03 FAIL 08 E_RANGE",
                             "OMNIS TASK 04 " + ok(8, 42)]
        assert preview(exe, doc, *flags, "--fault", report["faultKey"], lines[0])["fault"]["site"] == site
    for name, opts, expected in [("미확인", [], None), ("취소됨", [], MAX), ("미확인", ["--exact"], MAX+1)]:
        board = preview(exe, doc, "--rv64", name, *opts)
        if opts:
            assert "valueChecks" not in board and not board["runtimeChecks"]
        else:
            assert bool(rows(board)) == (expected is None)
        result = work / (name + ("-exact" if opts else "") + ".elf")
        run(exe, "build", doc, result, "--rv64", name, *opts)
        assert digest(result) == board["sha256"]
        if expected is None:
            run(exe, "verify-rv64", result, doc, name, error="E_RV_RANGE")
        else:
            assert int(run(exe, "verify-rv64", result, doc, name, *opts)) == expected
    print("미확인 집계 · 취소·범위 초과·처리 가능한 실패·정확 연산 대조")


def bytes_in(exe, work, qemu, previous, exhaustive):
    expr = "(x < 128) and (논리.모름 또는 ((x % 2) = 0))"
    helper = fn(1, "choose", [("x", "integer")], "integer",
                [f"const n value:{MAX}", branch(expr)])
    data = work / "byte.dat"
    samples = range(256) if exhaustive else (0, 1, 2, 125, 126, 127, 128, 129, 255)
    for target in (FILE, DISK):
        _, doc, code = forms(exe, work, "logic" + target, fixture(helper))
        flags = [TARGET, target, "main", TRACE]
        report, image, prior = built(exe, doc, flags, previous)
        values = report["valueChecks"]
        assert values["partial"] and values["incompleteTasks"] == [1] and not values["failures"]
        view = values["byteCases"]
        assert (view["returned"], view["failed"], view["unknown"]) == (192, 64, 0)
        pieces = expand(view)
        for x, piece in enumerate(pieces):
            assert piece["outcome"] == ("fault" if x < 128 and x % 2 else "return"), (x, piece)
        if prior:
            old = prior["byteCases"]
            print(target, "직전판 반환·중단·미확인", old["returned"], old["failed"], old["unknown"])
        boots = 0
        for x in [None, *samples]:
            buf = b"" if x is None else bytes([x])
            data.write_bytes(buf)
            value = -10 if x is None else 20 if x >= 128 else MAX+1 if x % 2 else 10
            assert run(exe, "run", code, "--read-file", data) == f"성공(성공({value}))"
            if qemu:
                blob = work / f"byte{target}-{x}.bin"
                assert (pack if target == FILE else pack_disk)(data, blob) == len(buf)
                opts = options(blob) if target == FILE else (*ICOUNT, *device(blob.name))
                result, _ = guest(qemu, image, opts, 6 if value > MAX else 0)
                if value > MAX:
                    assert result.startswith("ERR 03 "), result
                    site = report["runtimeChecks"][pieces[x]["runtimeIndex"]]
                    assert site["reason"] == "integer-range" and site["function"] == "choose"
                    fault = preview(exe, doc, *flags, "--fault", report["faultKey"], "OMNIS TASK 01 " + result)
                    assert fault["fault"]["site"] == site
                else:
                    assert result == ok(8, value), (x, result)
                boots += 1
        assert digest(image) == report["sha256"]
        print(target, "바이트 256종 · 반환 192, 중단 64, 미확인 0 · 빈 파일 포함 기기 부팅", boots)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--qemu", type=Path)
    parser.add_argument("--exhaustive", action="store_true")
    options_ = parser.parse_args()
    with TemporaryDirectory(prefix="옴니스 논리 ") as folder:
        paths = (options_.exe.resolve(), Path(folder), options_.qemu.resolve() if options_.qemu else None,
                 options_.previous.resolve() if options_.previous else None)
        table(*paths)
        short(*paths)
        gap(*paths[:2])
        example(*paths)
        bytes_in(*paths, options_.exhaustive)
