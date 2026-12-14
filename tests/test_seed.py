"""Native executable integration tests; Python is only the development harness.

Expected arithmetic is independently calculated with Python integers/Fraction.
Every case uses an isolated source file and starts the native executable.
"""
from __future__ import annotations

import argparse
from fractions import Fraction
import hashlib
import json
from pathlib import Path
import random
import sys
import tempfile
import time
import unicodedata
from runtime_compare import run_cli, obc_counts

ROOT = Path(__file__).resolve().parents[1]
RECORDS: list[dict] = []


def program(expr: str, kind: str = "rational") -> str:
    return f'1 function name:"main"\n1-1 output type:{kind}\n1-2 return value:({expr})\n'


def display(value: Fraction | int) -> str:
    value = Fraction(value)
    return str(value.numerator) if value.denominator == 1 else f"{value.numerator}/{value.denominator}"


def second_function(source: str) -> str:
    return source.replace("1 function", "2 function", 1).replace("\n1-", "\n2-")


def check(exe: Path, directory: Path, name: str, source: str | bytes,
          expected: str | None = None, error: str | None = None,
          command: str = "run", entry: str | None = None, location: str | None = None) -> None:
    path = directory / "한글 경로 예제.omni"
    path.write_bytes(source.encode("utf-8") if isinstance(source, str) else source)
    args = [str(exe), command, str(path)] + ([entry] if entry else [])
    started = time.monotonic()
    result = run_cli(args, timeout=12)
    # The C console stream uses Windows CRLF; normalize transport newlines only.
    out = result.stdout.decode("utf-8", errors="strict").replace("\r\n", "\n").rstrip("\r\n")
    err = result.stderr.decode("utf-8", errors="strict")
    ok = result.returncode == (3 if error == "E_RESOURCE" else 2 if error else 0)
    if error:
        ok = ok and error + ":" in err and not out
    else:
        ok = ok and not err and (expected is None or out == expected)
    if location:
        ok = ok and location in err
    RECORDS.append({"name": name, "passed": bool(ok), "exit": result.returncode, "compared_ir": command == "run",
                    "seconds": round(time.monotonic() - started, 4)})
    if not ok:
        raise AssertionError(f"{name}: expected={expected!r}, error={error!r}, "
                             f"exit={result.returncode}, stdout={out!r}, stderr={err!r}\n{source!r}")


def suite(exe: Path, directory: Path) -> None:
    def case(name, source, expected=None, **kwargs):
        check(exe, directory, name, source, expected, **kwargs)

    examples = [("01-혼용-더하기.omni", "5"), ("02-정확한-계산.omni", "참"),
                ("03-함수와-분기.omni", "10"), ("04-큰-정수.omni", str(2**100))]
    for name, expected in examples:
        case("example/" + name, (ROOT / "examples" / name).read_text(encoding="utf-8"), expected)
    case("example/error", (ROOT / "examples/05-오류-위치.omni").read_text(encoding="utf-8"),
         error="E_ZERO_DIVIDE", location=":3 [1-2]")
    basics = [("0.1 + 0.2", "3/10"), ("1/3 + 1/3 + 1/3", "1"),
              ("-2^2", "-4"), ("(-2)^2", "4"), ("2^3^2", "512"),
              ("2^-3", "1/8"), ("(-2)^-3", "-1/8"), ("0 - 7", "-7"),
              ("1/-2", "-1/2"), ("0/9", "0"), ("-7%3", "-1"),
              ("7%-3", "1"), ("-7%-3", "-1"), ("1.25e-3", "1/800"),
              ("12e2 + 0.0005e3", "2401/2"), ("0.0000", "0"),
              ("99999999*99999999", "9999999800000001")]
    for expr, expected in basics:
        case("arithmetic/" + expr, program(expr), expected)
    for i,(expr, expected) in enumerate([
        ("1/6 + 1/6", "1/3"), ("(-1/7) + 1/7", "0"), ("(-5/7) - (-2/7)", "-3/7"),
        ("(2^64 - 1) + 1", "18446744073709551616"),
        ("(9007199254740993/7) - (9007199254740992/7)", "1/7"),
    ]):
        case(f"equal-denominator/{i}", program(expr), expected)
    case("equal-denominator/compare-negative", program("(-5/7) < (-2/7)", "boolean"), "참")
    case("large/1000-digits", program("9" * 1000 + " + 1", "integer"), str(10**1000))
    case("large/division", program(f"{10**300 + 10**100}/{10**100}"), str(10**200 + 1))
    case("large/gcd", program(f"{37 * (10**200+1)}/{91 * (10**200+1)}"), "37/91")

    rng = random.Random(20261029)
    for i in range(120):
        a, b = rng.randrange(-10**40, 10**40), rng.randrange(1, 10**30)
        c, d = rng.randrange(-10**40, 10**40), rng.randrange(1, 10**30)
        x, y = Fraction(a, b), Fraction(c, d)
        op = ["+", "-", "*", "/"][i % 4]
        expected = {"+": lambda: x + y, "-": lambda: x - y,
                    "*": lambda: x * y, "/": lambda: x / y}[op]()
        case(f"differential/fraction/{i}", program(f"({a}/{b}) {op} ({c}/{d})"), display(expected))
    for i in range(30):
        a, b = rng.randrange(-10**100, 10**100), rng.randrange(1, 10**50)
        if i % 2:
            b = -b
        remainder = (abs(a) % abs(b)) * (-1 if a < 0 else 1)
        case(f"differential/remainder/{i}", program(f"({a}) % ({b})", "integer"), str(remainder))
    for i in range(20):
        a = Fraction(rng.randrange(-100, 100) or 1, rng.randrange(1, 100))
        e = rng.randrange(-12, 13)
        case(f"differential/power/{i}", program(f"({a.numerator}/{a.denominator})^{e}"), display(a**e))

    case("boolean/short-and", program("false and (1/0 = 0)", "boolean"), "거짓")
    case("boolean/short-or", program("true or (1/0 = 0)", "boolean"), "참")
    case("boolean/grouped", program("(true or false) and true", "boolean"), "참")
    case("boolean/unary", program("아님(false)", "boolean"), "참")
    case("boolean/bilingual", program("true(참) and false(거짓)", "boolean"), "거짓")
    case("boolean/bilingual-operators", program("not(아님) false(거짓) and(그리고) true(참)", "boolean"), "참")
    for expr in ["true or false and true", "true and false or true", "1 < 2 < 3"]:
        case("syntax/grouping/" + expr, program(expr, "boolean"), error="E_SYNTAX")
    for expr, expected in [("1 = 1.0", "참"), ("-2 < -1", "참"), ("1/3 > 0.3", "참"),
                           ('"안녕" = "안녕"', "참"), ('"a" != "b"', "참"), ("true = false", "거짓")]:
        case("compare/" + expr, program(expr, "boolean"), expected)
    case("text/escape", program(r'"안녕\n옴니스 \"hello\" \\ \uAC00"', "text"), '안녕\n옴니스 "hello" \\ 가')
    case("text/no-normalization", program('"e\u0301"', "text"), "e\u0301")
    case("text/multiline", program('"첫 줄\n다음 줄"', "text"), "첫 줄\n다음 줄")
    for text in ["+", "-", "(", ")", "and", "true", "=", ":", ""]:
        case("text/punctuation/" + text, program(json.dumps(text), "text"), text)
    case("syntax/quoted-operator", program('1 "+" 2'), error="E_SYNTAX")
    case("syntax/quoted-logic", program('true `and` false', "boolean"), error="E_SYNTAX")

    add = (ROOT / "examples/01-혼용-더하기.omni").read_text(encoding="utf-8")
    case("call/reordered-named", add.replace("a:2, b:3", "b:9, a:4"), "13")
    case("call/unknown-name", add.replace("a:2, b:3", "c:2, b:3"), error="E_ARGUMENT")
    case("call/duplicate-name", add.replace("a:2, b:3", "a:2, a:3"), error="E_ARGUMENT")
    case("call/positional-multiple", add.replace("a:2, b:3", "2, 3"), error="E_ARGUMENT")
    case("call/arity", add.replace("a:2, b:3", "a:2"), error="E_ARGUMENT")
    case("call/type", add.replace("a:2, b:3", 'a:"2", b:3'), error="E_TYPE")
    case("check/no-entry-needed", add.split("2 함수")[0], command="check")
    case("entry/explicit", program("8").replace('"main"', '"시연"'), "8", entry="시연")
    case("entry/missing", program("8").replace('"main"', '"시연"'), error="E_ENTRY")
    case("entry/needs-input", add, error="E_ENTRY", entry="더하기")
    case("entry/ambiguous", program("1") + second_function(program("2")).replace('"main"', '"주함수"'), error="E_ENTRY")
    case("name/nfc", add.replace("이름:\"더하기\"", '이름:"' + unicodedata.normalize("NFD", "더하기") + '"'), "5")
    case("name/duplicate-nfc", program("1").replace('"main"', '"가"') +
         second_function(program("2")).replace('"main"', '"' + unicodedata.normalize("NFD", "가") + '"'), error="E_NAME")
    case("name/backtick", '1 함수 이름:"main"\n1-1 출력 종류:정수\n1-2 상수 이름:"나의 수" 값:7\n1-3 반환 값:`나의 수`', "7")
    case("order/numeric", '1 함수 이름:"main"\n1-10 반환 값:x\n1-2 변수 이름:x 종류:정수 값:1\n1-3 바꾸기 대상:x 값:9\n1-1 출력 종류:정수', "9")
    case("order/child-before-parent", '\n'.join(reversed(add.splitlines())), "5")
    case("syntax/continued", program("1 +\n 2 *\n 3", "integer"), "7")
    case("syntax/bom-crlf", b"\xef\xbb\xbf" + program("7", "integer").replace("\n", "\r\n").encode(), "7")

    factorial = '''1 함수 이름:"팩토리얼"
1-1 입력 이름:n 종류:정수
1-2 출력 종류:정수
1-3 조건 값:(n = 0)
1-3-1 참일때
1-3-1-1 반환 값:1
1-3-2 거짓일때
1-3-2-1 반환 값:(n * 팩토리얼(n:(n - 1)))
2 함수 이름:"main"
2-1 출력 종류:정수
2-2 반환 값:팩토리얼(n:20)
'''
    case("recursion/factorial", factorial, "2432902008176640000")
    case("recursion/limit", factorial.replace("n:20", "n:1000"), error="E_RESOURCE")
    case("static/unselected-branch", factorial.replace("반환 값:1", '반환 값:"오류"'), error="E_TYPE", command="check")
    case("static/unknown-unselected", factorial.replace("반환 값:1", '반환 값:미선언'), error="E_NAME", command="check")
    case("static/all-paths-return", factorial.replace("1-3-1-1 반환 값:1", ""), error="E_RETURN")
    case("static/branch-scope", '''1 함수 이름:"main"
1-1 출력 종류:정수
1-2 조건 값:참
1-2-1 참일때
1-2-1-1 상수 이름:x 값:1
1-2-2 거짓일때
1-2-2-1 상수 이름:x 값:2
1-3 반환 값:x''', error="E_NAME")

    errors = [
        ("1/0", "rational", "E_ZERO_DIVIDE"), ("0/0", "rational", "E_ZERO_DIVIDE"),
        ("0^-1", "rational", "E_ZERO_DIVIDE"), ("0^0", "integer", "E_DOMAIN"),
        ("1%0", "integer", "E_ZERO_DIVIDE"), ("null", "integer", "E_NAME"),
        ("1.5", "integer", "E_TYPE"), ("2^(1/2)", "rational", "E_TYPE"),
        ("1.1%2", "integer", "E_TYPE"), ('"1"+2', "integer", "E_TYPE"),
        ("1 == 1", "boolean", "E_SYNTAX"), ("unknown_value", "boolean", "E_TYPE"),
        ("undeclared_value", "boolean", "E_NAME"),
        ("1e", "integer", "E_NUMBER"), ("[1,2]", "integer", "E_TYPE"),
        ("[1,,2]", "list<integer>", "E_SYNTAX"),
        ("1e99999", "rational", "E_RESOURCE"), ("2^100000", "integer", "E_RESOURCE"),
        ("1@\"some-id\"", "integer", "E_UNSUPPORTED"),
        ('"\\u0000"', "text", "E_STRING"), ('"\\uD800"', "text", "E_STRING"),
    ]
    for expr, kind, error in errors:
        case("error/" + expr, program(expr, kind), error=error)
    case("static/constant-set", '1 함수 이름:"main"\n1-1 출력 종류:정수\n1-2 상수 이름:x 값:1\n1-3 바꾸기 대상:x 값:2\n1-4 반환 값:x', error="E_IMMUTABLE")
    case("static/shadow", '1 함수 이름:"main"\n1-1 출력 종류:정수\n1-2 상수 이름:x 값:1\n1-3 변수 이름:x 종류:정수 값:2\n1-4 반환 값:x', error="E_NAME")
    case("static/unreachable", program("1", "integer") + "1-3 반환 값:2", error="E_UNREACHABLE")
    case("static/uninitialized", program("x", "integer"), error="E_NAME")
    case("schema/missing-value", '1 함수 이름:"main"\n1-1 출력 종류:정수\n1-2 반환', error="E_FIELD")
    case("schema/duplicate-field", program("1").replace("value:", "value:2 값:"), error="E_FIELD")
    case("schema/extra-field", program("1").replace('name:"main"', 'name:"main" value:3'), error="E_FIELD")
    case("schema/unknown-field", program("1").replace("value:", "valu:"), error="E_FIELD")
    case("schema/unknown-kind", program("1").replace("return", "await"), error="E_UNSUPPORTED")
    case("schema/unknown-type", program("1").replace("rational", "task"), error="E_UNSUPPORTED")
    case("schema/input-order", add.replace("1-3 output", "1-0 output"), error="E_PATH")
    case("schema/leaf-child", program("1") + "1-2-1 반환 값:2", error="E_STRUCTURE")
    case("schema/toplevel", "1 반환 값:1", error="E_STRUCTURE")
    case("schema/duplicate-output", program("1").replace("1-2 return", "1-2 output type:rational\n1-3 return"), error="E_STRUCTURE")
    case("path/duplicate", program("1") + "1-2 반환 값:2", error="E_PATH")
    case("path/missing-parent", program("1").replace("1-2 return", "1-2-1 return"), error="E_PATH")
    case("path/zero", program("1").replace("1-2 return", "1-0 return"), error="E_PATH")
    case("path/leading-zero", program("1").replace("1-2 return", "1-02 return"), error="E_PATH")
    case("path/too-large", program("1").replace("1-2 return", "1-99999999999999 return"), error="E_PATH")
    case("syntax/unclosed", program("1").rstrip()[:-1], error="E_SYNTAX")
    case("syntax/extra-close", program("1") + ")", error="E_SYNTAX")
    case("syntax/empty", "", error="E_STRUCTURE")
    case("encoding/invalid", b"\xff", error="E_UTF8")
    case("encoding/nul", program("1").encode() + b"\0", error="E_UTF8")
    case("resource/source", b" " * (1024 * 1024 + 1), error="E_RESOURCE")
    case("resource/nesting", program("(" * 130 + "1" + ")" * 130), error="E_RESOURCE")


def main() -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT / "build/omnis.exe")
    parser.add_argument("--report", type=Path, default=ROOT / "build/test-report.json")
    args = parser.parse_args()
    args.exe = args.exe.resolve()
    started = time.monotonic()
    failure = None
    try:
        (ROOT / "tmp").mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="omnis-seed-", dir=ROOT / "tmp") as directory:
            suite(args.exe, Path(directory))
    except Exception as exc:
        failure = str(exc)
    report = {"executable": str(args.exe), "sha256": hashlib.sha256(args.exe.read_bytes()).hexdigest(),
              "passed": failure is None, "cases": len(RECORDS), "results": RECORDS,
              "ir_comparisons": sum(r["compared_ir"] for r in RECORDS),
              "obc_comparisons": obc_counts,
              "seconds": round(time.monotonic() - started, 2), "failure": failure,
              "limits": ["시험한 씨앗 실행기 범위만 검증한다.", "전체 언어·성능·메모리 안전성의 증명이 아니다."]}
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"{'PASS' if failure is None else 'FAIL'}: {len(RECORDS)} cases, {report['seconds']}s")
    if failure:
        print(failure)
    return 1 if failure else 0


if __name__ == "__main__":
    raise SystemExit(main())
