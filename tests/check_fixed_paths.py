"""Compare checked program results with native stops. Keep reference answers external to the checker."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from check_byte_cases import expand
from check_common_semantics import (DISK, ERROR, FILE, ICOUNT, MAX, TARGET, TRACE, boot, device, digest,
                                    fn, forms, guest, match, ok, options, pack, pack_disk, preview,
                                    run, some, with_reader)
from check_refactor import group, named, read, sub
from check_virt_tasks import request
from source_fixture import fixed_id

U64 = (1 << 64) - 1


def inspect(exe, doc, flags, previous):
    before = group(doc.parent)
    report = preview(exe, doc, *flags)
    old = None
    if previous:
        prior = preview(previous, doc, *flags)
        old = prior.pop("valueChecks", None)
        assert prior == {key: val for key, val in report.items() if key != "valueChecks"}
    assert group(doc.parent) == before
    image = doc.with_suffix(".elf")
    run(exe, "build", doc, image, *flags)
    assert digest(image) == report["sha256"]
    return report, image, old


def transitions(exe, home, qemu, previous):
    # A conversion can fail before stepUp, inside stepUp, or not at all.
    text = fn(1, "stepUp", [("x", "result<unsigned<8>,text>")], "result<unsigned<8>,text>",
              ["const val value:propagate(x)", "return val + 1"])
    text += fn(2, "runStep", [("n", "integer")], "result<integer,text>", [
        "const checkedVal value:unsigned<8>.checked(n)",
        "const inputVal value:stepUp(checkedVal)", "return ok(integer.widen(propagate(inputVal)))"])
    text += fn(3, "unpack", [("raw", "unsigned<64>")], "integer", ["return integer.widen(raw)"])
    # Return type, expression, target tag, expected answer, failing operation if any.
    cases = [
        ("result<integer,text>", "runStep(-1)", 8, None, "checked"),
        ("result<integer,text>", "runStep(255)", 8, None, "+"),
        ("result<integer,text>", "runStep(254)", 8, 255, None),
        ("unsigned<64>", f"unsigned<64>.of({U64})", 7, U64, None),
        ("integer", f"unpack(unsigned<64>.of({U64}))", 0, U64, "widen"),
        ("result<signed<64>,text>", f"-signed<64>.of({-MAX-1})", 8, None, "-"),
        ("result<unsigned<64>,text>", f"unsigned<64>.of({U64})+1", 9, None, "+"),
        ("result<unsigned<64>,text>", f"unsigned<64>.of({U64})+0", 9, U64, None),
        ("result<signed<8>,text>", "signed<8>.of(-128)-1", 8, None, "-"),
        ("result<signed<8>,text>", "signed<8>.of(-128)*(-1)", 8, None, "*"),
        ("signed<8>", "signed<8>.wrap_mul(-128,-1)", 0, -128, None),
        ("signed<8>", "signed<8>.saturate_mul(-128,-1)", 0, 127, None),
        ("integer", f"unpack(unsigned<64>.of({MAX}))", 0, MAX, None),
        ("integer", f"unpack(unsigned<64>.of({MAX+1}))", 0, MAX+1, "widen"),
    ]
    names = [f"case{k}" for k in range(len(cases))]
    for k, (ty, expr, *_) in enumerate(cases):
        text += fn(k+4, names[k], [], ty, ["return " + expr])
    text += fn(len(names)+4, "recover", [], "integer", [match("runStep(-1)", ["return 12"], ["return v"])])
    names.append("recover")
    cases.append(("integer", None, 0, 12, None))
    src, doc, code = forms(exe, home, "edges", text)
    package = read(doc)
    flags = [TARGET, *request(names)]
    report, image, old = inspect(exe, doc, flags, previous)
    summary = report["valueChecks"]
    assert not summary["partial"] and not summary["limited"] and not summary["unresolved"]
    outcomes = summary["outcomes"]
    raw = preview(exe, src, *flags)["valueChecks"]["outcomes"]
    assert len(outcomes) == len(raw) == len(names)
    faults = {hit["task"]: hit for hit in summary["failures"]}
    assert set(faults) == {5, 14}
    if qemu:
        lines = boot(qemu, image, b"", 6, options=ICOUNT, max_output=2048).decode().splitlines()
        assert len(lines) == len(names)
    for j, (case, name, result, direct) in enumerate(zip(cases, names, outcomes, raw, strict=True), 1):
        ty, _, tag, answer, op = case
        assert result["task"] == j and direct["kind"] == result["kind"]
        expected = '실패("E_RANGE")' if answer is None else f"성공({answer})" if tag >= 8 else str(answer)
        for path in (src, doc, code):
            assert run(exe, "run", path, name) == expected, (j, path, expected)
        prefix = f"OMNIS TASK {j:02x} "
        if op == "widen":
            assert result == dict(task=j, kind="fault", runtimeIndex=faults[j]["runtimeIndex"])
            site = report["runtimeChecks"][result["runtimeIndex"]]
            assert site["operation"] == op and faults[j]["operand"] == str(answer)
            witness, = faults[j]["calls"][0]["fixedInputs"]
            assert witness == dict(name="raw", type="unsigned<64>", value=str(answer),
                                   id=sub(package, named(package, "unpack"))[0]["id"])
            if qemu:
                assert lines[j-1].startswith(prefix + "ERR 03 ")
                found = preview(exe, doc, *flags, "--fault", report["faultKey"], lines[j-1])["fault"]
                assert found["site"] == site and found["task"] == j
        elif answer is None:
            assert result["kind"] == "error" and result["code"] == "E_RANGE"
            origin = result["origin"]
            function = "runStep" if j == 1 else "stepUp" if j == 2 else name
            owner = named(package, function)
            statement = sub(package, owner)[2 if j == 1 else -1]
            assert origin["functionId"] == owner["id"] and origin["operation"] == op
            assert origin["id"] == direct["origin"]["id"] == statement["id"]
            if qemu:
                assert lines[j-1] == prefix + f"FAIL {tag:02x} E_RANGE"
        else:
            assert result["kind"] == ("ok" if tag >= 8 else "value")
            assert result["value"] == direct["value"] == str(answer)
            assert result["type"] == (ty[7:-6] if tag >= 8 else ty)
            if qemu:
                assert lines[j-1] == prefix + ok(tag, answer)
    # Recovered input must not leak a previous error site into a later task.
    assert outcomes[-1] == dict(task=15, kind="value", type="integer", value="12")
    if previous:
        print("직전판 · 처음부터 끝까지 추적하지 못한 작업", old["incompleteTasks"] if old else "분석 없음")
    print("고정 폭 · 입력·덧셈 실패의 출처, 복구, 부호와 두 넓히기 중단, 총", len(cases), "작업")


def guarded_only(exe, home, qemu, previous):
    # No native trap site exists in this program, even on overflow.
    names = ["below", "bottom", "top", "above"]
    text = "".join(fn(j, name, [], "result<signed<8>,text>", [f"return signed<8>.checked({x})"])
                   for j, (name, x) in enumerate(zip(names, (-129, -128, 127, 128)), 1))
    _, doc, _ = forms(exe, home, "guarded", text)
    report, image, old = inspect(exe, doc, [TARGET, *request(names)], previous)
    assert report["runtimeChecks"] == [] and not report["valueChecks"]["failures"]
    answers = report["valueChecks"]["outcomes"]
    assert [row["kind"] for row in answers] == ["error", "ok", "ok", "error"]
    assert [row.get("value") for row in answers] == [None, "-128", "127", None]
    if qemu:
        lines = boot(qemu, image, b"", 0, options=ICOUNT, max_output=256).decode().splitlines()
        assert lines == [f"OMNIS TASK {j:02x} " + result for j, result in
                         enumerate(["FAIL 08 E_RANGE", ok(8, -128), ok(8, 127), "FAIL 08 E_RANGE"], 1)]
    if previous:
        print("직전판 · 기기 중단 없는 계산에서 분석 제공 여부", old is not None)
    print("닫힌 범위 · 최솟값과 최댓값 성공, 양끝 바로 밖은 실패 반환")


def record_paths(exe, home, qemu, previous):
    # The constructor order differs from the schema. The original must
    # survive the copy, including an unsigned bit pattern above INT64_MAX.
    text = """1 record Point0
1-1 field low type:signed<8>
1-2 field high type:unsigned<64>
2 record Box0
2-1 field pair0 type:Point0
2-2 field active type:boolean
"""
    text += fn(3, "create0", [], "Box0", [
        "return Box0(active:true,pair0:Point0(high:unsigned<64>.of(18446744073709551615),low:signed<8>.of(-128)))"])
    text += fn(4, "replace0", [("p", "Point0")], "Point0", [
        "return record.copy(p,low:signed<8>.of(42))"])
    text += fn(5, "split0", [], "integer", [
        "const root0 value:create0()", "const newer value:replace0(root0.pair0)",
        "return integer.widen(newer.low)-integer.widen(root0.pair0.low)"])
    text += fn(6, "wrap0", [], "result<unsigned<64>,text>", [
        "const root0 value:create0()", "const newer value:replace0(root0.pair0)", "return newer.high+1"])
    text += fn(7, "skip0", [], "integer", [
        "const root0 value:create0()", "if value:root0.active\n@-1 then\n@-1-1 return 7\n@-2 else\n@-2-1 return integer.widen(root0.pair0.high)"])
    names = ["split0", "wrap0", "skip0"]
    src, doc, code = forms(exe, home, "records", text)
    flags = [TARGET, *request(names)]
    report, image, _ = inspect(exe, doc, flags, previous)
    summary = report["valueChecks"]
    assert not any(summary[key] for key in ("partial", "limited", "failures", "unresolved"))
    for path in (src, doc, code):
        assert [run(exe, "run", path, name) for name in names] == ["170", '실패("E_RANGE")', "7"]
    # Package roots are ordered by ID. Only the source uses root 6.
    owner, statement = fixed_id("records/0/6"), fixed_id("records/0/6-4")
    position = read(doc)["roots"].index(owner) + 1
    for info, root in ((summary, position), (preview(exe, src, *flags)["valueChecks"], 6)):
        left, overflow, right = info["outcomes"]
        assert (left["value"], right["value"]) == ("170", "7")
        assert (overflow["kind"], overflow["code"]) == ("error", "E_RANGE")
        origin = overflow["origin"]
        assert (origin["function"], origin["operation"], origin["path"]) == ("wrap0", "+", f"{root}-4")
        assert (origin["functionId"], origin["id"]) == (owner, statement)
    if qemu:
        lines = boot(qemu, image, b"", 0, options=ICOUNT, max_output=512).decode().splitlines()
        assert lines == ["OMNIS TASK 01 " + ok(0, 170), "OMNIS TASK 02 FAIL 09 E_RANGE", "OMNIS TASK 03 " + ok(0, 7)]

    # 32 fields times (one original + 512 copies) exceed the first
    # task's cell allowance before its instruction budget is exhausted.
    text = "1 record Wide0\n" + "".join(f"1-{i+1} field v{i} type:unsigned<8>\n" for i in range(32))
    text += fn(2, "pair0", [("x", "Wide0")], "Wide0", ["return record.copy(x,v0:unsigned<8>.of(1))"])
    for i in range(1, 10):
        text += fn(2+i, f"pair{i}", [("x", "Wide0")], "Wide0", [f"return pair{i-1}(pair{i-1}(x))"])
    init = ", ".join(f"v{i}:unsigned<8>.of(0)" for i in range(32))
    text += fn(12, "lots", [], "integer", [f"const a value:Wide0({init})", "return integer.widen(pair9(a).v0)"])
    text += fn(13, "later0", [], "integer", ["return integer.widen(unsigned<8>.of(33))"])
    names = ["lots", "later0"]
    src, doc, code = forms(exe, home, "record-limit", text)
    report, image, _ = inspect(exe, doc, [TARGET, *request(names)], previous)
    info = report["valueChecks"]
    assert info["partial"] and info["limited"] and info["instructions"] < 16384
    assert info["incompleteTasks"] == [1] and not info["failures"]
    assert info["outcomes"][0]["kind"] == "unknown" and info["outcomes"][1]["value"] == "33"
    assert [run(exe, "run", code, name) for name in names] == ["1", "33"]
    if qemu:
        lines = boot(qemu, image, b"", 0, options=ICOUNT, max_output=512).decode().splitlines()
        assert lines == ["OMNIS TASK 01 " + ok(0, 1), "OMNIS TASK 02 " + ok(0, 33)]
    print("묶음 값 추적 · 중첩·역순·복사·미실행 분기와 칸 한도 뒤 작업 확인")


def optional_fields(exe, home, qemu, previous):
    # Absence is observable. A present zero must run the some branch.
    text = """1 record State0
1-1 field carry0 type:option<unsigned<8>>
1-2 field active type:boolean
2 function observe0
2-1 input s type:State0
2-2 output integer
2-3 match value:s.carry0
2-3-1 case pattern:none
2-3-1-1 return -1
2-3-2 case pattern:some(v)
2-3-2-1 return integer.widen(v)
"""
    cases = [
        ("State0(active:true)", None),
        ("State0(active:true,carry0:none)", None),
        ("State0(carry0:some(unsigned<8>.of(0)),active:false)", 0),
        ("State0(active:true,carry0:some(unsigned<8>.of(255)))", 255),
        ("record.copy(seed0,active:false)", 17),
        ("record.copy(seed0,carry0:none)", None),
        ("record.copy(seed0,carry0:some(unsigned<8>.of(0)))", 0),
    ]
    names = []
    for j, (expression, _) in enumerate(cases):
        names.append(f"sample{j}")
        text += fn(3+j, names[-1], [], "integer", [
            "const seed0 value:State0(active:true,carry0:some(unsigned<8>.of(17)))",
            f"return observe0({expression})"])
    text += fn(10, "narrow0", [("x", "integer")], "result<option<unsigned<8>>,text>",
               ["const item value:propagate(unsigned<8>.checked(x))", "return ok(some(item))"])
    text += fn(11, "forward0", [("x", "integer")], "result<integer,text>", [
        "const received value:propagate(narrow0(x))",
        "return ok(observe0(State0(active:true,carry0:received)))"])
    for j, x in enumerate((-1, 0, 255, 256)):
        names.append(f"limit{j}")
        text += fn(12+j, names[-1], [], "result<integer,text>", [f"return forward0({x})"])

    src, doc, code = forms(exe, home, "carry", text)
    flags = [TARGET, *request(names)]
    report, image, old = inspect(exe, doc, flags, previous)
    values = [-1 if x is None else x for _, x in cases]
    boundary = [None, 0, 255, None]
    host = [str(x) for x in values] + ['실패("E_RANGE")' if x is None else f"성공({x})" for x in boundary]
    for path in (src, doc, code):
        assert [run(exe, "run", path, name) for name in names] == host
    for info in (report, preview(exe, src, *flags)):
        summary = info["valueChecks"]
        assert not any(summary[k] for k in ("incompleteTasks", "limited", "partial", "unresolved", "failures"))
        outcomes = summary["outcomes"]
        assert outcomes[:len(cases)] == [
            dict(task=j, kind="value", type="integer", value=str(x)) for j, x in enumerate(values, 1)]
        for j, (row, x) in enumerate(zip(outcomes[len(cases):], boundary, strict=True), len(cases)+1):
            if x is None:
                assert (row["task"], row["kind"], row["code"]) == (j, "error", "E_RANGE")
                site = row["origin"]
                assert site["operation"] == "checked" and site["id"] == fixed_id("carry/0/10-3")
            else:
                assert row == dict(task=j, kind="ok", type="integer", value=str(x))
    if qemu:
        lines = boot(qemu, image, b"", 0, options=ICOUNT, max_output=1024).decode().splitlines()
        want = [ok(0, x) for x in values] + ["FAIL 08 E_RANGE" if x is None else ok(8, x) for x in boundary]
        assert lines == [f"OMNIS TASK {j:02x} " + value for j, value in enumerate(want, 1)]
    if old:
        print("직전판 · 선택 칸에서 추적을 끝내지 못한 작업", old["incompleteTasks"])
    print("선택 칸 · 생략·없음·0·255·복사와 초기화, 범위 실패의 원래 선언 확인")


def gaps(exe, home, qemu, previous):
    # The same text can also be supplied by the user. Never invent a
    # conversion failure or branch direction when we cannot track a value.
    kind = "result<signed<8>,text>"
    source = fn(1, "written", [], kind, ['return err("E_RANGE")'])
    source += fn(2, "choice", [], kind, [
        'if value:("a" != "b")\n@-1 then\n@-1-1 return signed<8>.checked(9)\n'
        '@-2 else\n@-2-1 return signed<8>.checked(128)'])
    source += fn(3, "known", [], kind, ["return signed<8>.checked(128)"])
    _, doc, _ = forms(exe, home, "gaps", source)
    names = ["written", "choice", "known"]
    report, image, _ = inspect(exe, doc, [TARGET, *request(names)], previous)
    summary = report["valueChecks"]
    assert summary["partial"] and summary["incompleteTasks"] == [1, 2] and not summary["failures"]
    assert summary["outcomes"][:2] == [dict(task=j, kind="unknown") for j in (1, 2)]
    assert summary["outcomes"][2]["origin"]["function"] == "known"
    assert [run(exe, "run", doc, name) for name in names] == ['실패("E_RANGE")', '성공(9)', '실패("E_RANGE")']
    if qemu:
        lines = boot(qemu, image, b"", 0, options=ICOUNT, max_output=256).decode().splitlines()
        assert lines == ["OMNIS TASK 01 FAIL 08 E_RANGE", "OMNIS TASK 02 " + ok(8, 9),
                         "OMNIS TASK 03 FAIL 08 E_RANGE"]
    print("미확인 보존 · 사용자가 적은 실패 이유와 추적하지 않은 분기에 연산 위치를 붙이지 않음")


def stream(exe, home, qemu, previous, exhaustive):
    calc = fn(1, "measure", [("x", "integer")], "result<integer,text>", [
        "const small value:propagate(signed<8>.checked(x))",
        "const nxt value:propagate(small + 1)",
        f"if value:x=0\n@-1 then\n@-1-1 return ok({MAX} + integer.widen(nxt))\n@-2 else\n@-2-1 return ok(integer.widen(nxt))"])
    source = with_reader([match("file.byte_at(r,0)", ERROR, [some("v", "return measure(item)")])]) + calc
    data = home / "byte.dat"
    for target in (FILE, DISK):
        _, doc, code = forms(exe, home, "ranges" + target, source)
        flags = [TARGET, target, "main", TRACE]
        report, image, old = inspect(exe, doc, flags, previous)
        summary = report["valueChecks"]
        assert summary["outcomes"] == [dict(kind="unknown", task=1)] and summary["partial"]
        assert not summary["failures"]
        view = summary["byteCases"]
        assert (view["returned"], view["rangeErrors"], view["failed"], view["unknown"]) == (255, 129, 1, 0)
        assert not view["limited"]
        package = read(doc)
        sites = sub(package, named(package, "measure"))
        parts = expand(view)
        for x, piece in enumerate(parts):
            assert piece["outcome"] == ("fault" if x == 0 else "return")
            if x >= 127:
                where = piece["origin"]
                assert piece["error"] == "E_RANGE"
                assert where["id"] == sites[3 if x == 127 else 2]["id"]
                assert where["operation"] == ("+" if x == 127 else "checked")
            else:
                assert "error" not in piece and "origin" not in piece
        samples = range(256) if exhaustive else [0, 1, 126, 127, 128, 129, 255]
        boots = 0
        for x in [None, *samples]:
            body = b"" if x is None else bytes([x])
            data.write_bytes(body)
            answer = -10 if x is None else MAX+1 if x == 0 else x+1 if x < 127 else None
            expected = '성공(실패(실행실패("E_RANGE")))' if answer is None else f"성공(성공({answer}))"
            assert run(exe, "run", code, "--read-file", data) == expected
            if qemu:
                blob = home / f"byte-{target}-{x}.bin"
                assert (pack if target == FILE else pack_disk)(data, blob) == len(body)
                opts = options(blob) if target == FILE else (*ICOUNT, *device(blob.name))
                result, _ = guest(qemu, image, opts, 6 if x == 0 else 0)
                if x == 0:
                    assert result.startswith("ERR 03 ")
                    fault = preview(exe, doc, *flags, "--fault", report["faultKey"], "OMNIS TASK 01 " + result)
                    assert fault["fault"]["site"] == report["runtimeChecks"][parts[x]["runtimeIndex"]]
                else:
                    assert result == ("FAIL 08 EXEC E_RANGE" if answer is None else ok(8, answer))
                boots += 1
        if old:
            print(target, "직전판 미확인", old["byteCases"]["unknown"])
        print(target, "입력별 결과 · 정상 126, 실패 반환 129, 기기 중단 1 · 빈 파일 포함 부팅", boots)


def widths(exe, home, qemu):
    # Reuse the historical matrix without importing its optional Windows test
    # dependencies in the standard build.
    from test_fixed import matrix
    total = boots = 0
    for width in range(1, 65):
        for signed in (False, True):
            source, count = matrix(width, signed)
            path = home / f"width-{width}-{int(signed)}.omni"
            path.write_bytes(source.encode())
            assert run(exe, "run", path) == "0"
            for flags in [("--rv64", "main"), (TARGET, "--task", "main")]:
                report = preview(exe, path, *flags)
                values = report["valueChecks"]
                assert not values["partial"] and not values["failures"] and not values["limited"]
                answer, = values["outcomes"]
                assert answer["kind"] == "value" and answer["value"] == "0", (width, signed, answer)
                if qemu and flags[0] == TARGET:
                    image = path.with_suffix(".elf")
                    run(exe, "build", path, image, *flags)
                    assert digest(image) == report["sha256"]
                    assert guest(qemu, image, ICOUNT)[0] == ok(0, 0)
                    boots += 1
            total += count
    print("고정 폭 전수 · 폭과 부호 128종, 각 계산의 독립 기대값", total, "건, 기기 부팅", boots)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--qemu", type=Path)
    parser.add_argument("--exhaustive", action="store_true")
    parser.add_argument("--widths", action="store_true")
    opts = parser.parse_args()
    with TemporaryDirectory(prefix="옴니스 한도 ") as d:
        exe = opts.exe.resolve(strict=True)
        qemu = opts.qemu.resolve(strict=True) if opts.qemu else None
        prior = opts.previous.resolve(strict=True) if opts.previous else None
        base = Path(d)
        transitions(exe, base, qemu, prior)
        guarded_only(exe, base, qemu, prior)
        record_paths(exe, base, qemu, prior)
        optional_fields(exe, base, qemu, prior)
        gaps(exe, base, qemu, prior)
        stream(exe, base, qemu, prior, opts.exhaustive)
        if opts.widths:
            widths(exe, base, qemu)
