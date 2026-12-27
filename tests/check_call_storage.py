"""Keep the logical call and its diagnostics even when its values can move."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from check_refactor import digest, run
from check_usage import command
from source_fixture import fixed_id, pin
from test_channels import fn


def program():
    single = [("x", "integer")]
    wide = [(f"a{i}", "integer") for i in range(10)]
    fields = ",".join(f"{k}:x" for k, _ in wide)
    triple = [(name, "integer") for name in ("n", "left", "right")]
    stop = ("if value:n=0\n@-1 then\n@-1-1 return left*100+right\n"
            "@-2 else\n@-2-1 return ")
    return "".join([
        fn(1, "flip", triple, "integer", [stop + "flip(right:left,n:n-1,left:right)"]),
        # Pending arithmetic needs the caller's original local on return.
        fn(2, "pending", single, "integer", [
            "if value:x=0\n@-1 then\n@-1-1 return 10\n@-2 else\n@-2-1 return pending(x-1)+x"]),
        fn(3, "wide", wide, "integer", ["return a0+a9"]),
        fn(4, "small", single, "integer", ["return x+2"]),
        fn(5, "both", single, "integer", [f"const y value:wide({fields})", "return small(y)"]),
        fn(6, "alternate", single, "integer", [
            "var total type:integer value:0",
            "loop mode:times count:x\n@-1 set target:total value:total+both(x)", "return total"]),
        # Heap-backed integers are still live while their argument slots move.
        fn(7, "grow", triple, "integer", [stop + "grow(right:left*3,n:n-1,left:right*2)"]),
        fn(8, "divide", single, "integer", ["return 13%x"]),
        fn(9, "outer", single, "integer", ["return divide(x)"]),
        # No spare local to stage the two arguments, even though this is a return.
        fn(10, "overlap", [], "integer", ["return flip(n:3,right:43,left:11)"]),
        fn(11, "user", single, "integer", ["return small(x)*2+small(x+1)"]),
        fn(12, "nested", single, "integer", ["return small(x)+1"]),
        fn(13, "nestedAlternate", single, "integer", [
            "var total type:integer value:0",
            "var scratch type:list<integer> value:[1,2,3]",
            "set target:scratch value:[]",
            "loop mode:times count:x\n@-1 set target:total value:total+both(x)+nested(x)",
            "return total"]),
        # Keep both lists live through alternating calls, even at a collection.
        fn(14, "alternatingData", single, "integer", [
            "var total type:integer value:0",
            "loop mode:times count:x\n@-1 const first value:[total,x]\n"
            f"@-2 const y value:wide({fields})\n@-3 const second value:[x,y,total]\n"
            "@-4 set target:total value:total+small(y)+list.length(first)+list.length(second)",
            "return total"]),
        fn(15, "medium", wide[:5], "integer", ["return a4+1"]),
        fn(16, "threeSizes", single, "integer", [
            "var total type:integer value:0",
            "loop mode:times count:x\n@-1 const first value:[total,x]\n"
            f"@-2 const y value:wide({fields})\n@-3 const second value:[x,y,total]\n"
            "@-4 const z value:medium(a4:x,a3:y,a2:0,a1:0,a0:y)\n@-5 const third value:[z,x,total]\n"
            "@-6 set target:total value:total+small(y)+z+list.length(first)+list.length(second)+list.length(third)",
            "return total"]),
        # A small frame is displaced by relay. Reusing it for the last
        # call must not prevent relay from lending its own cells instead.
        fn(17, "size0", single, "integer", [
            "if value:x=0\n@-1 then\n@-1-1 return 0\n@-2 else\n"
            "@-2-1 var xs type:list<integer> value:[]\n"
            "@-2-2 loop mode:times count:512\n@-2-2-1 set target:xs value:list.append(xs,x)\n"
            "@-2-3 return list.length(xs)"]),
        fn(18, "relay", wide, "integer", ["return size0(a0)"]),
        fn(19, "forward", single, "integer", [
            "var temp type:integer value:0",
            "loop mode:times count:500\n@-1 set target:temp value:list.length([x,x,x])",
            "const first value:size0(0)", f"return x+first+relay({fields})"]),
    ])


def calls(exe, image, cases, limit=None):
    opts = ["--run-memory", limit] if limit else []
    out = json.loads(run(exe, *opts, "run-many", image, "--usage", *command(cases)))
    assert out["imageSha256"] == digest(image)
    return [int(r["value"]) for r in out["results"]], out["usage"]["samples"]


def failure(exe, image, roots, args, code, site):
    p = subprocess.run([exe, "run-many", image, "--case", "small", "--arg", "5", *command([args])],
                       capture_output=True, timeout=30)
    error = p.stderr.decode()
    # Stored root positions follow package IDs. Compute the expected address
    # independently, while the source statement's identity stays unchanged.
    root, rest = site.split("-", 1)
    address = 1 + roots.index(fixed_id("call-storage/0/" + root))
    assert p.returncode and not p.stdout and code in error and f"[{address}-{rest}]" in error, error
    assert fixed_id("call-storage/0/" + site) in error, error
    return error


def main(exe, prior, home):
    source = home / "calls.omni"
    source.write_bytes(pin(program(), "call-storage", 0, True).encode())
    saved, image = home / "calls.ons", home / "calls.obc"
    run(exe, "pack", saved, source)
    run(exe, "build", saved, image)
    key = digest(image)
    depths = (0, 1, 31, 62, 63)
    counts = (4, 4000)
    cases = [["flip", str(n), "17", "29"] for n in depths]
    cases += [["alternate", str(n)] for n in counts]
    cases += [["pending", "41"], ["overlap"], ["user", "9"]]
    expected = [2917 if n % 2 else 1729 for n in depths]
    expected += [(n*2+2)*n for n in counts] + [10+sum(range(42)), 4311, 34]
    values, samples = calls(exe, image, cases)
    assert values == expected
    assert len({s["gcPeakBytes"] for s in samples[:len(depths)]}) == 1
    short, long = samples[len(depths):len(depths)+2]
    assert short["gcPeakBytes"] == long["gcPeakBytes"] and not long["collections"]
    # A collection, even one that freed earlier scratch space, must not
    # turn alternating stack-only calls into a fresh allocation per call.
    for name, answer in (("alternate", lambda n: (2*n+2)*n),
                         ("nestedAlternate", lambda n: (3*n+5)*n)):
        got, (few, many) = calls(exe, image, [[name, str(n)] for n in counts], "4KiB")
        assert got == [answer(n) for n in counts]
        for metric in ("collections", "gcPeakBytes"):
            assert many[metric] == few[metric], (name, metric, few, many)
    assert calls(exe, image, cases[:len(depths)], "2KiB")[0] == expected[:len(depths)]
    # Source, package, and the verified instruction stream all use the same
    # argument order. The CLI also runs without the batch measurement path.
    for path in (source, saved, image):
        assert run(exe, "run", path, "flip", "--arg", "63", "--arg", "17", "--arg", "29") == "2917"
        assert run(exe, "run", path, "pending", "--arg", "41") == "871"
    a, b = -(2**201+7), 2**272+3
    grown, measurements = calls(exe, image, [["grow", "60", str(a), str(b)]], "4KiB")
    assert grown == [(a*100+b)*6**30] and measurements[0]["collections"] > 0
    # wide returns 2*x, small adds 2, medium returns x+1. Keep lists with
    # lengths 2, 3 and (in the three-callee case) 3 alive across calls.
    n = 2000
    data = [["alternatingData", str(n)], ["threeSizes", str(n)]]
    for limit in ("4KiB", "32KiB"):
        got, usage = calls(exe, image, data, limit)
        assert got == [n*(2*n+7), n*(3*n+11)] and all(s["collections"] > 0 for s in usage)
        if prior:
            old_values, old_usage = calls(prior, image, data, limit)
            assert old_values == got
            for case, was, now in zip(data, old_usage, usage, strict=True):
                assert was["instructions"] == now["instructions"]
                print(case[0], limit, "· 회수", was["collections"], "→", now["collections"])
    for limit in (5016, 5048, 5496):
        assert run(exe, "--run-memory", limit, "run", image, "forward", "--arg", 7) == "519"
    problems = [(["flip", "64", "1", "2"], "E_RESOURCE", "1-5-2-1"),
                (["outer", "0"], "E_ZERO_DIVIDE", "8-3")]
    roots = json.loads(saved.read_bytes())["roots"]
    errors = [failure(exe, image, roots, *probe) for probe in problems]
    assert "깊이 한도(64)" in errors[0]
    print("호출 공간 · 64단계", samples[len(depths)-1]["gcPeakBytes"], "바이트 · 4,000회 교차",
          long["gcPeakBytes"], "바이트 · 큰 정수 회수", measurements[0]["collections"], "회")
    if prior:
        old = home / "previous.obc"
        run(prior, "build", saved, old)
        assert digest(old) == key
        original, before = calls(prior, image, cases)
        assert original == expected and calls(exe, old, cases)[0] == expected
        assert [s["instructions"] for s in before] == [s["instructions"] for s in samples]
        assert errors == [failure(prior, image, roots, *probe) for probe in problems]
        print("직전판 대조 · 명령 파일·실행 수·오류 위치 일치 · 호출 깊이별 최고치",
              [s["gcPeakBytes"] for s in before[:len(depths)]], "→",
              [s["gcPeakBytes"] for s in samples[:len(depths)]])
    assert digest(image) == key


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--prior-exe", type=Path)
    options = parser.parse_args()
    with TemporaryDirectory(prefix="옴니스 호출 ") as temp:
        main(options.exe.resolve(), options.prior_exe, Path(temp))
