"""A target check must predict exactly the image or rejection that build produces."""
import argparse
from fractions import Fraction
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from check_refactor import SHOP, digest, named, read, run
from check_virt import CASES, TARGET
from check_virt_file import byte
from source_fixture import pin
from probe_language_limits import fixtures
from test_channels import fn
from test_circuits import fn as circuit

MAX = (1 << 63) - 1
MIN = -(1 << 63)
SHOP_APP = """1 함수 주함수
1-1 출력 정수
1-2 반환 (가격::정산(기준::기본값()) + 가격::차감(원가:10,할인:4) - 별도::차감(원가:10,할인:4))
"""


def main(expr, kind="integer"):
    return fn(1, "main", [], kind, ["return " + expr])


def inspect(exe, source, *flags, error=None):
    result = subprocess.run([exe, "check-target", source, *map(str, flags), "--json"],
                            capture_output=True, timeout=90, cwd=source.parent)
    assert result.returncode == (3 if error == "E_RESOURCE" else 2 if error else 0), (flags, result)
    assert not result.stderr, result
    report = json.loads(result.stdout)
    assert report["format"] == "omnis-check-target/1"
    assert report["executed"] is report["published"] is False
    if error and report["phase"] == "fault":
        assert "--fault" in flags and report["buildable"] and report["faultMatched"] is False, report
    else:
        assert report["buildable"] is (error is None), report
    if error:
        assert report["error"]["code"] == error and "sha256" not in report, report
    else:
        assert report["phase"] == "image" and "error" not in report
    return report


def suite(exe, home, previous=None):
    accepted = rejected = 0

    def source(name, text):
        path = home / (name + ".omni")
        path.write_bytes(text.encode())
        return path

    def compare(path, *flags, target="rv64-virt", error=None):
        nonlocal accepted, rejected
        raw = digest(path)
        before = set(home.iterdir())
        report = inspect(exe, path, *flags, error=error)
        assert before == set(home.iterdir()) and digest(path) == raw
        ext = ".obc" if target == "obc" else ".v" if target == "verilog" else ".elf"
        index = str(accepted + rejected)
        image = home / (index + ext)
        run(exe, "build", path, image, *flags, error=error)
        assert digest(path) == raw
        if error:
            rejected += 1
            assert not image.exists()
        else:
            accepted += 1
            assert report["target"] == target and digest(image) == report["sha256"]
            assert image.stat().st_size == report["bytes"]
        if previous:
            archived = home / ("old-" + index + ext)
            run(previous, "build", path, archived, *flags, error=error)
            if error:
                assert not archived.exists()
            else:
                assert digest(archived) == digest(image)
        return report

    # Bind both a refusal and an arithmetic notice to the user's stable sites.
    raw = source("범위 계산", pin(main(f"{MAX} + 1"), "boundary", 0, True))
    packed = raw.with_suffix(".ons")
    run(exe, "pack", packed, raw)
    for path in (raw, packed):
        report = compare(path, TARGET, "--task", "main", "--trace-switches", "--stats")
        assert report["integer"] == "signed64-checked"
        assert (int(report["integerMin"]), int(report["integerMax"])) == (MIN, MAX)
        assert report["rational"] == "unsupported"
        site, = report["runtimeChecks"]
        assert (site["operation"], site["condition"], site["reason"]) == ("+", "fails-if-reached", "integer-range")
        assert site["functionId"] == named(read(packed), "main")["id"]
        assert site["id"] == next(n["id"] for n in read(packed)["nodes"] if n["kind"] == "return")
        assert site["path"] == "1-2" and site["file"] == str(path)
        assert run(exe, "run", path) == str(MAX+1)
        assert not compare(path, target="obc")["runtimeChecks"]
    human = run(exe, "check-target", packed, TARGET)
    assert "도달하면 중단" in human and site["id"] in human and "1-2" in human
    # An accidental destination must never be overwritten or interpreted as source.
    occupied = home / "reserved.elf"
    occupied.write_bytes(b"keep")
    inspect(exe, raw, occupied, TARGET, error="E_ARGUMENT")
    assert occupied.read_bytes() == b"keep"
    for flags in [(TARGET, "--exact"), ("--rv64", "--exact", "--exact-small"),
                  (TARGET, "--task", "main", "--list-reserve", "65"), ("--json",)]:
        assert inspect(exe, raw, *flags, error="E_ARGUMENT")["phase"] == "arguments"

    # Do not make today's document and parameter ceilings permanent.
    for name, program, value, larger in fixtures():
        if not larger:
            continue
        path = source(name, program)
        image = path.with_suffix(".obc")
        build = subprocess.run([exe, "build", path, image], capture_output=True, timeout=120)
        if build.returncode:
            assert build.returncode == 3 and b"E_RESOURCE" in build.stderr and not image.exists()
            for flags in [(), (TARGET,)]:
                issue = inspect(exe, path, *flags, error="E_RESOURCE")
                assert issue["phase"] == "source" and "hint" in issue["error"]
        else:
            assert inspect(exe, path)["sha256"] == digest(image)
            assert run(exe, "run", image) == value
    cases = source("경로", CASES)
    guard, = compare(cases, TARGET, "중단", "--uart-block", "2")["runtimeChecks"]
    assert (guard["function"], guard["reason"], guard["condition"]) == ("중단", "zero-divisor", "fails-if-reached")
    assert compare(cases, TARGET, "음수반복")["runtimeChecks"][0]["condition"] == "fails-if-reached"
    assert not compare(cases, TARGET, "최솟값")["runtimeChecks"]
    assert not compare(cases, TARGET, "최댓값")["runtimeChecks"]
    assert compare(cases, TARGET, "미정")["stateTypes"] == ["logic"]
    assert compare(cases, TARGET, "확인")["stateTypes"] == ["result"]
    compare(cases, TARGET, "글", error="E_VIRT_TYPE")
    multi = compare(cases, TARGET, "--task", "한계", "--task", "한계", "--task", "미정")
    assert [r["function"] for r in multi["runtimeChecks"]] == ["한계"]
    assert multi["stateTypes"] == ["logic"]

    frac = source("분수", pin(main("1 / 3", "rational"), "fraction", 0, True))
    doc = frac.with_suffix(".ons")
    run(exe, "pack", doc, frac)
    out_id, = [n["id"] for n in read(doc)["nodes"] if n["kind"] == "output"]
    for flag in (TARGET, "--rv64"):
        issue = compare(doc, flag, error="E_RV_TYPE")
        err = issue["error"]
        assert issue["phase"] == "target" and (err["path"], err["id"], err["declaredType"]) == ("1-1", out_id, "분수")
    assert compare(doc, target="obc")["rational"] == "exact-bounded"
    for flag in ("--exact", "--exact-small", "--exact-opt"):
        row = compare(doc, "--rv64", flag, target="rv64-" + flag[2:])
        assert row["rational"] == "exact-bounded" and not row["runtimeChecks"]
    param = source("매개변수", fn(1, "helper", [("x", "rational")], "integer", ["return 1"]) +
                   fn(2, "main", [], "integer", ["return helper(x:1 / 3)"]))
    issue = compare(param, TARGET, error="E_RV_TYPE")["error"]
    assert issue["declaredType"] == "분수" and issue["path"] == "1-1"
    literal = source("큰수", main(str(MAX+1)))
    err = compare(literal, TARGET, error="E_RV_RANGE")["error"]
    assert (err["path"], err["operation"]) == ("1-2", "constant")
    assert compare(literal, "--rv64", "--exact", target="rv64-exact")["integer"] == "exact-bounded"
    bad = source("오류", main("3", "text"))
    assert compare(bad, TARGET, error="E_TYPE")["phase"] == "source"

    # Python integers supply an independent answer even for products wider
    # than a machine word. Compare every site, including unreported safe ones.
    values = [MIN, MIN+1, -3037000500, -2, -1, 0, 1, 2, 3037000499, 3037000500, MAX-1, MAX]
    lines = ["var x type:integer value:0"]
    expected = []
    for a in values:
        for b in values:
            for op, value in [("+", a+b), ("-", a-b), ("*", a*b)]:
                lines.append(f"set target:x value:({a}) {op} ({b})")
                if not MIN <= value <= MAX:
                    expected.append((len(lines)+2, op, "fails-if-reached"))
    corpus = source("수치경계", fn(1, "main", [], "integer", lines + ["return x"]))
    for profile, flag in (("rv64-virt", TARGET), ("rv64", "--rv64")):
        checks = compare(corpus, flag, target=profile)["runtimeChecks"]
        assert [(s["line"], s["operation"], s["condition"]) for s in checks] == expected
    assert not compare(corpus, target="obc")["runtimeChecks"]
    print(f"정수 경계 · 산술 {len(lines)-1}식, 도달 시 범위 초과 {len(expected)}곳 대조")

    for i, (expr, fails) in enumerate([
        ("1 + 2", False), (f"({MIN}) + 1", False), (f"({MIN}) - 1", True),
        (f"1 - ({MIN})", True), (f"({MIN}) * (-1)", True), (f"({MIN}) * 1", False),
        (f"{MAX} * 2", True), (f"-({MIN})", True), ("33 % 0", True), ("33 % 7", False),
    ]):
        sample = source("int" + str(i), main(expr))
        sites = compare(sample, TARGET)["runtimeChecks"]
        assert [s["condition"] for s in sites] == (["fails-if-reached"] if fails else []), (expr, sites)
        board = sample.with_suffix(".elf")
        run(exe, "build", sample, board, "--rv64")
        fault = ("E_ZERO_DIVIDE" if "%" in expr else "E_RV_RANGE") if fails else None
        answer = run(exe, "verify-rv64", board, sample, error=fault)
        if not fault:
            assert answer == run(exe, "run", sample)
    for i, (expr, kind, reason) in enumerate([("1 / 0", "rational", "zero-divisor"), ("0 ^ 0", "integer", "power-domain")]):
        sample = source("exact" + str(i), main(expr, kind))
        for profile, args in [("obc", ()), ("rv64-exact-opt", ("--rv64", "--exact-opt"))]:
            hazard, = compare(sample, *args, target=profile)["runtimeChecks"]
            assert (hazard["reason"], hazard["condition"]) == (reason, "fails-if-reached")
        fault = "E_DOMAIN" if reason == "power-domain" else "E_ZERO_DIVIDE"
        run(exe, "run", sample, error=fault)
        board = sample.with_suffix(".elf")
        run(exe, "build", sample, board, "--rv64", "--exact-opt")
        run(exe, "verify-rv64", board, sample, "--exact-opt", error=fault)

    # Exercise both wide numerators and a wide denominator. Independent
    # results must fit; a genuinely oversized magnitude must still trap.
    a, b = Fraction(1, 10**2048), Fraction(1, 10**2049)
    for i, (expr, kind, want) in enumerate([
        ("1e-2048 + 1e-2049", "rational", str(a+b)),
        ("1e-2049 - 1e-2048", "rational", str(b-a)),
        ("(1 + 1e-2048) > (1 + 1e-2049)", "boolean", "참"),
        ("-(10^72 + 10^36 + 17) % (10^36 + 1)", "integer", "-17"),
        ("(10^72 + 10^36) / (10^36 + 1)", "rational", str(10**36)),
        ("1e-4095 + 1/11", "rational", "E_RESOURCE"),
        ("9 * 10^4095 + 10^4095", "integer", "E_RESOURCE"),
        # Cancel across either or both pairs, including denominator overflow
        # after the original numerator product already fit.
        ("1e3000 * (1 + 1e-3000)", "rational", str(10**3000 + 1)),
        ("1e-3000 * (1e3000 / (1e3000 + 1))", "rational", str(Fraction(1, 10**3000 + 1))),
        ("(-3 * (1 + 1e-2200)) / (7 * (1 + 1e-2200))", "rational", "-3/7"),
        # Both cross factors cancel. Computing the leading zero quotient
        # digits separately used to exhaust the board instruction budget.
        ("((3 * (1 + 1e-3908)) / 11) * ((13 / (1 + 1e-3908)) / 17)", "rational", "39/187"),
        ("1e-4095 / (1 + 1e-4095)", "rational", str(Fraction(1, 10**4095 + 1))),
        ("1e4095 * (9 + 1e-4095)", "rational", str(9 * 10**4095 + 1)),
        ("1e4095 * 10", "rational", "E_RESOURCE"),
        ("1e-4095 * 1e-1", "rational", "E_RESOURCE"),
        ("1e4095 / 0", "rational", "E_ZERO_DIVIDE"),
    ]):
        sample = source("common" + str(i), main(expr, kind))
        fault = "[1-2] " + want if want.startswith("E_") else None
        host = run(exe, "run", sample, error=fault)
        if not fault:
            assert host == want
        for flag in ("--exact", "--exact-small", "--exact-opt"):
            board = sample.with_suffix("."+flag[2:]+".bin")
            run(exe, "build", sample, board, "--rv64", flag)
            value = run(exe, "verify-rv64", board, sample, flag, error=fault)
            if not fault:
                assert value == want
    print("공통분모 · 분수 덧셈·뺄셈·비교와 실제 한도 초과 위치, 일반 실행과 세 정확 연산 경로 대조")
    print("교차 약분 · 분자·분모의 중간 곱과 실제 한도 초과, 나눗셈과 0 오류 위치 대조")

    # This existing workload was below the board's instruction limit before
    # wide-fraction recovery. Do not raise the limit to absorb its overhead.
    loop = source("분수누적", fn(1, "inc", [("x", "rational")], "rational", ["return x+1/3"]) +
                  fn(2, "main", [], "rational", ["var total type:rational value:(1/17)",
                     "loop mode:times count:40000\n@-1 set target:total value:inc(total)", "return total+1/17"]))
    board = loop.with_suffix(".bin")
    run(exe, "build", loop, board, "--rv64", "--exact-opt")
    assert run(exe, "verify-rv64", board, loop, "--exact-opt") == str(Fraction(2, 17)+Fraction(40000, 3))
    helpers = json.loads(run(exe, "explain-rv64", loop, "--exact-opt"))["helpers"]["rows"]
    names = {row["label"] for row in helpers}
    assert len(names) == len(helpers) and all(name.isidentifier() for name in names)
    print("분수 누적 · 기기 명령 한도에서 40,000회 계산과 연산 구간 이름 대조")

    unused = source("미사용", main("1") + fn(2, "frac", [], "rational", ["return 1 / 3"]))
    assert not compare(unused, TARGET)["runtimeChecks"]
    assert compare(unused, TARGET, "frac", error="E_RV_TYPE")["error"]["path"] == "2-1"
    text = source("미확인", main('unknown_value("아직")', "observation<integer>"))
    assert compare(text, target="obc")["stateTypes"] == ["observation"]
    data = source("읽기", byte(0))
    for flag in ("--file-in", "--disk-in"):
        assert compare(data, TARGET, flag, "main")["stateTypes"] == ["option", "result"]
    assert compare(data, target="obc")["stateTypes"] == ["option", "result"]
    chip = source("회로", circuit(["signed<64>"]*2, "result<signed<64>,text>", "a + b"))
    assert "integer" not in compare(chip, "--circuit", "calc", target="verilog")

    app = source("연결", SHOP_APP)
    libs = [SHOP/"가.ons", SHOP/"나.ons"]
    lock = SHOP/"가게.lock"
    originals = [digest(p) for p in (lock, *libs)]
    flags = ["--lock", lock, "--library", libs[0], "--library", libs[1]]
    linked = compare(app, TARGET, *flags)
    assert inspect(exe, app, TARGET, *flags, "--recheck-libraries") == linked
    calls = linked["runtimeChecks"]
    assert {s["functionId"] for s in calls if s["function"] == "차감"} == {named(read(p), "차감")["id"] for p in libs}
    assert all(s["condition"] == "value-dependent" for s in calls)
    # The linked image must keep both callees and deny a new external entry.
    stored, image = home / "shop.obc", home / "shop.elf"
    run(exe, "build", app, stored, *flags)
    board = inspect(exe, stored, "--from-obc", "--rv64")
    assert {s["functionId"] for s in board["runtimeChecks"] if s["function"] == "차감"} == {
        named(read(p), "차감")["id"] for p in libs}
    inspect(exe, stored, "--from-obc", "--rv64", "기준::기본값", error="E_NAME")
    run(exe, "build", stored, image, "--from-obc", "--rv64")
    assert run(exe, "verify-rv64", image, stored, "--from-obc") == str((30-1-5)+(10-4)-(10-4))
    linked = compare(app, *flags, target="obc")
    assert inspect(exe, app, *flags, "--recheck-libraries") == linked
    inspect(exe, app, "--recheck-libraries", error="E_ARGUMENT")
    compare(app, TARGET, *flags[:-2], error="E_IMPORT")
    assert originals == [digest(p) for p in (lock, *libs)]
    print(f"대상 사전 검사 · 실제 출력 지문 {accepted}건, 거부 {rejected}건 대조, 고정 ID와 두 패키지 동명 함수 확인")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--previous", type=Path)
    args = cli.parse_args()
    with TemporaryDirectory() as folder:
        suite(args.exe.resolve(strict=True), Path(folder), args.previous.resolve(strict=True) if args.previous else None)
