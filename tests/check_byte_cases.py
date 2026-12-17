"""Compare one-read conditional predictions with independent arithmetic and real guest stops."""
import argparse
from collections import Counter
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_common_semantics import (DISK, ERROR, FILE, ICOUNT, MAX, TARGET, TRACE, device, digest, fn,
                                    forms, guest, match, ok, options, pack, pack_disk, preview, run,
                                    some, with_reader)
from check_refactor import ROOT, group, named, read
from check_virt_file import ARG, LIMIT as MEMORY_SIZE
from test_files import entry
from check_virt_disk import LIMIT as DISK_SIZE


def paired(second=None):
    """Both operands depend on one byte. Reverse the named arguments in the call."""
    def select(test, pairs):
        lines = [f"if ({test})"]
        for arm, kind in enumerate(("then", "else"), 1):
            lines.append(f"@-{arm} {kind}")
            for j, (target, choices) in enumerate(pairs, 1):
                lines.append(f"@-{arm}-{j} set target:{target} value:({choices[arm-1]})")
        return "\n".join(lines)

    first = "x < 128"
    a, b = ("a", (MAX, MAX-1)), ("b", (0, 1))
    steps = [select(first, [a, b])] if second is None else [select(first, [a]), select(second, [b])]
    choose = fn(1, "choose", [("x", "integer")], "integer",
                ["var a type:integer value:0", "var b type:integer value:0", *steps, "return calc(b:b,a:a)"])
    return choose + fn(3, "calc", [("a", "integer"), ("b", "integer")], "integer", ["return a + b"])


def fixture(body, offset=0):
    access = match(f"file.byte_at(r,{offset})", ERROR, [some("v", "return ok(choose(item))")])
    return with_reader([access]) + body


def leaf(expression):
    return fn(1, "choose", [("x", "integer")], "integer", ["return " + expression])


def scenarios():
    yield "together", paired(), lambda x: MAX
    yield "repeated", paired("x < 128"), lambda x: MAX
    yield "reversed", paired("x >= 128"), lambda x: MAX+1 if x < 128 else MAX-1
    yield "parity", paired("(x % 2) = 0"), lambda x: MAX - (x >> 7) + (x & 1)
    yield "two-sites", leaf(f"((x - 1) + {MAX}) + 1"), lambda x: MAX+x
    yield "product", leaf(f"x * {MAX // 10}"), lambda x: x * (MAX // 10)
    yield "negative", leaf(f"(-{MAX} - 1) - x"), lambda x: -MAX-1-x


def expand(view):
    assert view["condition"] == "scoped-open-and-byte-succeeded"
    assert 0 < view["instructions"] <= 32768
    result = [None] * 256
    for r in view["ranges"]:
        assert 0 <= r["first"] <= r["last"] < 256
        assert 1 <= r["step"] <= 255 and (r["last"] - r["first"]) % r["step"] == 0
        assert r["outcome"] in ("return", "fault", "unknown")
        assert ("runtimeIndex" in r) == (r["outcome"] == "fault")
        for value in range(r["first"], r["last"] + 1, r["step"]):
            assert result[value] is None, (value, r)
            result[value] = r
    assert None not in result
    counts = Counter(x["outcome"] for x in result)
    assert [view[k] for k in ("returned", "failed", "unknown")] == [counts[k] for k in ("return", "fault", "unknown")]
    return result


def edges(exe, work):
    p = work / "edges.omni"

    def evaluate(program, target=FILE):
        p.write_bytes(program.encode())
        report = preview(exe, p, TARGET, target, "main", TRACE)
        assert not report["valueChecks"]["failures"] and report["valueChecks"]["partial"]
        return report["valueChecks"].get("byteCases"), report["runtimeChecks"]

    # A valid signed offset need not be reachable on either transport.
    for size, target in ((MEMORY_SIZE, FILE), (DISK_SIZE, DISK)):
        for offset in (-1, size, MAX):
            assert evaluate(fixture(leaf("x+1"), offset), target)[0] is None
        last, _ = evaluate(fixture(leaf("x+1"), size-1), target)
        assert last["read"]["offset"] == str(size-1) and last["returned"] == 256
    assert evaluate(fixture(leaf("x+1"), MEMORY_SIZE), DISK)[0]["returned"] == 256

    division, sites = evaluate(fixture(leaf("1 % x")))
    zero, *tail = expand(division)
    assert sites[zero["runtimeIndex"]]["reason"] == "zero-divisor" and zero["outcome"] == "fault"
    assert all(r["outcome"] == "return" for r in tail)

    # No second effect may reuse the value from the first input.
    next_read = match("file.byte_at(r,1)", ["return err(file.error_code(err2))"],
                      [some("b", f"return ok(n + {MAX})", "n")], "b", "err2")
    twice = with_reader([match("file.byte_at(r,0)", ERROR, [some("v", next_read)])])
    untracked, _ = evaluate(twice)
    assert not untracked["limited"] and all(r["outcome"] == "unknown" for r in expand(untracked))
    # Propagation opens a successful result without an explicit match.
    propagated = fn(1, "body", ARG, "result<integer,file.error>", [
        "const r value:propagate(file.open_read(inputFile))",
        "const b value:propagate(file.byte_at(r,1))", some("b", f"return ok(item+{MAX})")]) + entry("integer")
    forwarded, _ = evaluate(propagated)
    assert forwarded["read"]["offset"] == "1" and forwarded["failed"] == 255
    assert expand(forwarded)[0]["outcome"] == "return"

    depth, _ = evaluate(fixture(leaf("choose(x) + 1")))
    assert depth["limited"] and all(r["outcome"] == "unknown" for r in expand(depth))
    slow = fn(1, "choose", [("x", "integer")], "integer",
              [f"const a{k} value:x" for k in range(64)] + [f"return x + {MAX}"])
    budget, _ = evaluate(fixture(slow))
    assert budget["limited"] and budget["instructions"] == 32768 and 0 < budget["unknown"] < 256
    assert expand(budget)[0]["outcome"] == "return" and expand(budget)[-1]["outcome"] == "unknown"
    assert budget["returned"] == 1 and budget["failed"] > 0

    odds, _ = evaluate(fixture(paired("(x % 2) = 0")))
    faults = [r for r in odds["ranges"] if r["outcome"] == "fault"]
    assert len(faults) == 1 and (faults[0]["first"], faults[0]["last"], faults[0]["step"]) == (1, 127, 2)
    notice = run(exe, "check-target", p, TARGET, FILE, "main", TRACE)
    assert "1~127 (2 간격)" in notice and "파일 끝과 읽기 실패 제외" in notice
    example = ROOT / "examples/rv64/바이트분기.omni"
    for target in (FILE, DISK):
        demo = preview(exe, example, TARGET, target, "주함수")
        assert [r["outcome"] for r in expand(demo["valueChecks"]["byteCases"])] == [
            "fault" if x < 128 and x % 2 else "return" for x in range(256)]
    assert demo["runtimeChecks"][0]["path"] == "1-7"
    raw = work / "example.dat"
    for x in (0, 1, 127, 128, 255):
        raw.write_bytes(bytes([x]))
        value = MAX - (x >> 7) + (x & 1)
        assert run(exe, "run", example, "--read-file", raw) == f"성공(성공({value}))"
    raw.write_bytes(b"")
    assert run(exe, "run", example, "--read-file", raw) == '성공(실패(실행실패("첫 바이트가 필요합니다")))'
    print("바이트 한계 · 두 저장 한도, 나머지, 추가 읽기, 실패 전달, 깊이·명령 예산, 홀수 구간 대조")


def check(exe, work, previous, qemu, exhaustive):
    cases = []
    for name, helper, exact in scenarios():
        source, doc, code = forms(exe, work, name, fixture(helper))
        package = read(doc)
        # For each byte the oracle uses Python integers, independent of both compilers.
        for target in (FILE, DISK):
            flags = (TARGET, target, "main", TRACE)
            before = group(work)
            report = preview(exe, doc, *flags)
            assert before == group(work)
            info = report["valueChecks"]
            assert info["partial"] and info["incompleteTasks"] == [1] and not info["failures"]
            view = info["byteCases"]
            assert view["rootTask"] == 1 and not view["limited"] and not view["unknown"], (name, view)
            assert view["read"]["offset"] == "0"
            assert view["launch"]["calleeId"] == view["read"]["functionId"] == named(package, "body")["id"]
            assert view["launch"]["functionId"] == named(package, "main")["id"]
            raw = preview(exe, source, *flags)["valueChecks"]["byteCases"]
            assert raw["read"]["id"] == view["read"]["id"] and raw["launch"]["id"] == view["launch"]["id"]
            assert raw["ranges"] == view["ranges"]
            stripped = deepcopy(report)
            del stripped["valueChecks"]["byteCases"]
            if previous:
                assert preview(previous, doc, *flags) == stripped
            image = work / f"{name}{target}.elf"
            built = json.loads(run(exe, "build", doc, image, *flags))
            assert "valueChecks" not in built
            assert built["sha256"] == digest(image) == report["sha256"]
            assert built["faultKey"] == report["faultKey"]
            if previous:
                prior = work / f"{name}{target}-old.elf"
                run(previous, "build", doc, prior, *flags)
                assert image.read_bytes() == prior.read_bytes()
            sites = report["runtimeChecks"]
            answers = expand(view)
            for n, item in enumerate(answers):
                value = exact(n)
                if -MAX-1 <= value <= MAX:
                    assert item["outcome"] == "return", (name, n, item)
                else:
                    assert item["outcome"] == "fault", (name, n, item)
                    hazard = sites[item["runtimeIndex"]]
                    assert hazard["reason"] == "integer-range"
                    if name == "two-sites":
                        adds = [x["instruction"] for x in sites if x["operation"] == "+"]
                        assert len(adds) == 2 and hazard["instruction"] == adds[1 if n == 1 else 0]
            boots = stops = 0
            samples = list(range(256)) if exhaustive else [0, 1, 2, 10, 11, 127, 128, 129, 255]
            for n in [None, *samples]:
                data = b"" if n is None else bytes([n])
                value = -10 if n is None else exact(n)
                inp = work / "input.dat"
                inp.write_bytes(data)
                if target == FILE:
                    assert run(exe, "run", code, "--read-file", inp) == f"성공(성공({value}))", (name, n)
                if not qemu:
                    continue
                blob = work / f"{name}{target}-{n}.bin"
                assert (pack if target == FILE else pack_disk)(inp, blob) == len(data)
                opts = options(blob) if target == FILE else (*ICOUNT, *device(blob.name))
                fails = not -MAX-1 <= value <= MAX
                line, _ = guest(qemu, image, opts, 6 if fails else 0)
                boots += 1
                if fails:
                    assert line.startswith("ERR 03 "), line
                    actual = preview(exe, doc, *flags, "--fault", built["faultKey"], "OMNIS TASK 01 " + line)
                    assert actual["fault"]["site"] == sites[answers[n]["runtimeIndex"]], (name, n)
                    stops += 1
                else:
                    assert line == ok(8, value), (name, n, line)
                assert inp.read_bytes() == data
            assert digest(image) == built["sha256"]
            cases.append(dict(name=name, target=target, sha256=built["sha256"], failed=view["failed"],
                              returned=view["returned"], ranges=len(view["ranges"]), steps=view["instructions"],
                              boots=boots, stops=stops))
            if exhaustive:
                print(name, target, view["failed"], boots, flush=True)
    assert len(cases) == 14
    return cases


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--qemu", type=Path)
    parser.add_argument("--exhaustive", action="store_true")
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    prior = args.previous.resolve(strict=True) if args.previous else None
    qemu = args.qemu.resolve(strict=True) if args.qemu else None
    with TemporaryDirectory() as temp:
        edges(exe, Path(temp))
        rows = check(exe, Path(temp), prior, qemu, args.exhaustive)
    print(f"바이트 조건 · {len(rows)*256}가지 대조, 기기 부팅 {sum(x['boots'] for x in rows)}회, "
          f"중단 원문 위치 {sum(x['stops'] for x in rows)}건")
    if args.report:
        record = dict(format="omnis-byte-cases/1", runner=digest(exe), previous=digest(prior) if prior else None,
                      qemu=digest(qemu) if qemu else None, exhaustive=args.exhaustive, cases=rows)
        with args.report.open("x", encoding="utf8", newline="\n") as f:
            print(json.dumps(record, indent=2, ensure_ascii=False), file=f)
