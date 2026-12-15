"""Check bounded list production against the normal executor and independent results."""
import argparse
from itertools import permutations
import json
from pathlib import Path
import random
from tempfile import TemporaryDirectory

from check_refactor import Suite, named, read
from check_regions import EXAMPLES, command, compare, digest, findings, inspect, measure, run

SOURCE = EXAMPLES / "systems/결과목록.omni"
AMPLIFY, ROUTE, FILTER = "파형조절", "이동경로", "유효표본"


def bounded(x, bits):
    half = 1 << (bits-1)
    return max(-half, min(x, half-1))


def case(name, items, factor=1):
    values = json.dumps(items, separators=(",", ":"))
    if name == AMPLIFY:
        return [name, values, str(factor)], [bounded(x*factor, 16) for x in items]
    if name == ROUTE:
        pos, result = factor, []
        for x in items:
            pos = bounded(pos+x, 32)
            result.append(pos)
        return [name, str(factor), values], result
    assert name == FILTER
    return [name, values], [x for x in items if x]


def batch(exe, w, image, cases):
    args, expected = zip(*cases)
    prefix = ["--memory-stats", "run-many", image, "--expect", digest(image), "--usage"]
    def invoke(*option):
        status, out, err, _ = measure(w, exe, [*prefix, *option, *command(args)])
        assert status == 0, err
        result = json.loads(out)
        stats = json.loads(err)
        assert stats["runsStarted"] == len(cases)
        samples = result.pop("usage")["samples"]
        return result, samples, stats
    plain, before, _ = invoke()
    protected, after, memory = invoke("--region")
    plan = protected.pop("region")
    assert plain == protected and plan["guardedCalls"] == len(cases)
    assert [json.loads(v["value"]) for v in plain["results"]] == list(expected)
    assert [u["instructions"] for u in before] == [u["instructions"] for u in after]
    assert all(u["allocations"] == u["allocatedBytes"] == 0 for u in after)
    assert plan["outputItems"] == sum(map(len, expected))
    capacity = max(len(json.loads(a[2 if a[0] == ROUTE else 1])) for a in args)
    assert plan["outputCapacity"] == capacity
    payload = max(len(json.loads(a[2]))*4 if a[0] == ROUTE else len(json.loads(a[1]))*2 for a in args)
    assert plan["outputBytes"] == (plan["outputHeaderBytes"]+payload if capacity else 0)
    assert plan["outputEntries"] == len(set(a[0] for a in args))
    assert memory["runPeakBytes"] >= plan["outputBytes"] + plan["frameBytes"]
    return plan


def examples(w, exe):
    image, old = w/"목록.obc", w/"일반.obc"
    original = digest(SOURCE)
    names = (AMPLIFY, ROUTE, FILTER)
    flags = [s for name in names for s in ("--require-region", name)]
    first = json.loads(run(exe, "build", SOURCE, old))
    current = json.loads(run(exe, "build", SOURCE, image, *flags))
    proof = current.pop("region")
    assert proof["outputEntries"] == 3 and first == current
    assert digest(image) == digest(old) == proof["imageSha256"]
    for name, slot in zip(names, (1, 2, 1)):
        spec = inspect(exe, image, name)
        assert spec["eligible"] and spec["outputBoundByInput"] == slot
        assert spec["outputItemBytes"] == (4 if name == ROUTE else 2)
    data = [case(AMPLIFY, [-32768, 0, 253, 32767], -3),
            case(ROUTE, [2147483647, -3, -2147483648, -17, 2], 17),
            case(FILTER, [0, 0, 1, -4, 0, 0, 9, 0])]
    for order in permutations(data):
        batch(exe, w, image, order)
    batch(exe, w, image, [case(name, []) for name in names])
    batch(exe, w, image, [case(FILTER, [0]*64), case(FILTER, [0]), case(AMPLIFY, [], -1)])
    # A larger later entry sets the shared capacity. Prior output snapshots
    # and different list types must remain independent.
    varied = [case(FILTER, [0, -1, 0, 1]*128), case(AMPLIFY, [-32768]*257, -1),
              case(ROUTE, [12, -1]*4, 50), case(FILTER, [])]
    batch(exe, w, image, data+varied+data)
    many = [case(names[i%3], [(-1)**i, 0, i], i) for i in range(128)]
    batch(exe, w, image, many)
    plan = batch(exe, w, image, data)
    base = ["run-many", image, "--region"]
    size = plan["frameBytes"] + plan["outputBytes"]
    code, out, err, _ = measure(w, exe, ["--memory-stats", "--run-memory", str(size-1),
                                        *base, *command([item for item, _ in data])])
    assert code == 3 and not out and b"--run-memory" in err
    assert json.loads(err.splitlines()[-1])["runsStarted"] == 0
    run(exe, "--run-memory", "256KiB", *base, *command([item for item, _ in data]))
    code, out, err, _ = measure(w, exe, ["--memory-stats", *base, *command(
        [data[0][0], [FILTER, "[1,999999]"]])])
    assert code and not out and json.loads(err.splitlines()[-1])["runsStarted"] == 0
    assert digest(SOURCE) == original and digest(image) == proof["imageSha256"]
    return image


def boundaries(w, exe, image):
    # Cross the ordinary list storage boundary at 1024 elements. Keep each
    # command below the host's argument length limit.
    for count in (1023, 1024, 1025, 2048):
        rows = [case(AMPLIFY, [(-1)**j*((j*5)%200) for j in range(count)], -11)]
        if count <= 1025:
            rows.extend([case(FILTER, [0]*count), case(ROUTE, [23]*count, -12)])
        batch(exe, w, image, rows)
    rng = random.Random(927)
    for _ in range(5):
        rows = []
        for _ in range(60):
            name = rng.choice([AMPLIFY, FILTER, ROUTE])
            half = 2**(31 if name == ROUTE else 15)
            samples = [rng.choice([-half, half-1, 0, rng.randrange(-half, half)])
                       for _ in range(rng.randrange(0, 32))]
            rows.append(case(name, samples, rng.randrange(-half, half)))
        batch(exe, w, image, rows)


def refactoring(w, exe):
    # Verify a real structural edit, including the identity of the exported
    # entry. The code and frame size can change without changing the bound.
    t = Suite(w, exe)
    src = w/"파형.ons"
    run(exe, "pack", src, SOURCE)
    before = digest(src)
    entry = named(read(src), AMPLIFY)["id"]
    cases = [case(AMPLIFY, [-1, 32767, 2], 2), case(AMPLIFY, [], 3)]
    args = [src, "inline", "음량조절", AMPLIFY, *(part for a, _ in cases for part in ["--case", *a])]
    preview = json.loads(run(*t.tool, *args))
    dest, report = t.edit("합친 파형", *args, "--expect", preview["basis"])
    assert digest(src) == before and report["change"]["calls"] == 1
    assert report["change"]["callerIds"] == [entry] and report["change"]["remaining"] == 0
    assert named(read(dest/src.name), AMPLIFY)["id"] == entry
    frames = []
    for index, path in enumerate((src, dest/src.name)):
        image = w/f"파형{index}.obc"
        plan = json.loads(run(exe, "build", path, image, "--require-region", AMPLIFY))["region"]
        assert plan["entries"][0]["id"] == entry
        frames.append(plan["frameBytes"])
        assert inspect(exe, image, AMPLIFY)["outputBoundByInput"] == 1
        result = json.loads(run(exe, "run-many", image, "--region", *command([a for a, _ in cases])))
        assert result["results"] == report["results"]
        batch(exe, w, image, cases)
    assert frames[0] > frames[1]


def program(w, exe, body, name):
    path = w/(name+".omni")
    path.write_bytes(body.encode())
    image = path.with_suffix(".obc")
    run(exe, "build", path, image)
    return path, image


COPY = """1 함수 모으기
1-1 입력 원본 종류:목록<정수>
1-2 출력 목록<정수>
1-3 변수 사본 종류:목록<정수> 값:[]
1-4 반복 방식:각각 모음:원본 이름:항목
1-4-1 바꾸기 대상:사본 값:목록.추가(사본,항목)
1-5 반환 사본
"""


def shapes(w, exe):
    # Include a scalar result in the same image, an unmodified input, and
    # repeated reads of the input. Never lend its storage to the accumulator.
    good = COPY+"""2 함수 그대로
2-1 입력 원본 종류:목록<정수>
2-2 출력 목록<정수>
2-3 반환 원본
3 함수 복사호출
3-1 입력 원본 종류:목록<정수>
3-2 출력 목록<정수>
3-3 반환 모으기(원본:원본)
4 함수 더하기동작
4-1 입력 원본 종류:목록<정수>
4-2 출력 목록<정수>
4-3 반환 목록.추가(원본,3)
5 함수 크기
5-1 출력 정수
5-2 반환 42
"""
    _, image = program(w, exe, good, "읽기")
    numbers = [0, 2**127, -2**95, 43]
    literal = json.dumps(numbers)
    a = ["모으기", literal]
    b = ["그대로", literal]
    layout, rows, _, _ = compare(exe, image, [a, b, ["크기"], ["모으기", "[]"], a])
    assert layout["outputEntries"] == 1 and layout["outputItems"] == 8
    assert [json.loads(row["value"]) for row in rows] == [numbers, numbers, 42, [], numbers]
    # The same routine used both as an entry and as a callee must not
    # borrow another live result slot. Reject either discovery order.
    for order in ([a, ["복사호출", literal]], [["복사호출", literal], a]):
        run(exe, "run-many", image, "--region", *command(order), error="E_REGION")
    assert findings(exe, image, "더하기동작")["storage"]["operator"] == "append"
    assert findings(exe, image, "복사호출")["storage"]["route"][-1]["function"] == "모으기"
    variations = {
        "두번": COPY.replace("1-5 반환", "1-4-2 바꾸기 대상:사본 값:목록.추가(사본,항목)\n1-5 반환"),
        "공유": COPY.replace("값:[]", "값:원본"),
        "다른대상": COPY.replace("추가(사본", "추가(원본"),
        "중첩": COPY.replace("1-4-1 바꾸기", "1-4-1 반복 방식:정해진횟수 횟수:2\n1-4-1-1 바꾸기"),
        "중간값": COPY.replace("1-4-1 바꾸기", "1-4-1 상수 중간 값:사본\n1-4-2 바꾸기"),
        "반환": COPY.replace("반환 사본", "반환 원본"),
        "회수불명": COPY.replace("방식:각각 모음:원본 이름:항목", "방식:정해진횟수 횟수:3")
                         .replace("사본,항목", "사본,1"),
    }
    for name, body in variations.items():
        src, img = program(w, exe, body, name)
        issue = findings(exe, img, "모으기")["storage"]
        assert issue["operator"] == "append" and issue["route"][-1]["function"] == "모으기"
        old = digest(img)
        run(exe, "run-many", img, *command([a]))
        run(exe, "run-many", img, "--region", *command([a]), error="E_REGION")
        run(exe, "build", src, img, "--require-region", "모으기", error="E_REGION")
        assert digest(img) == old
    # A call in the appended expression has a different stack effect.
    inline = COPY.replace("사본,항목", "사본,전달(입력값:항목)") + """2 함수 전달
2-1 입력 입력값 종류:정수
2-2 출력 정수
2-3 반환 입력값
"""
    _, image = program(w, exe, inline, "내부호출")
    assert json.loads(compare(exe, image, [a])[1][0]["value"]) == numbers


def widths(w, exe):
    # One verified image per group. Mix signed and unsigned extrema, leading
    # zeroes, odd widths, and a heap-backed list in the same reusable area.
    for start in range(1, 65, 16):
        bodies, checks = [], []
        for bits in range(start, start+16):
            span = 1 << bits
            for kind in ("signed", "unsigned", "bits"):
                name = f"복사{bits}{kind}"
                t = f"{kind}<{bits}>"
                number = len(bodies)+1
                src = COPY.replace("정수", t).replace("모으기", name)
                bodies.append("\n".join(str(number)+s[1:] for s in src.splitlines()))
                if kind == "signed":
                    values = [-(span//2), -1, 0, span//2-1]
                elif kind == "unsigned":
                    values = [0, span//2, span-1, 1]
                else:
                    values = ["0b"+format(x, f"0{bits}b") for x in (0, 1, span-1, span//2)]
                checks.append(([name, "["+",".join(map(str, values))+"]"], values, (bits+7)//8))
        bodies.append("\n".join("49"+s[1:] for s in COPY.splitlines()))
        checks.insert(1, (["모으기", "[123]"], [123], None))
        _, image = program(w, exe, "\n".join(bodies)+"\n", f"너비{start}")
        plan, rows, _, _ = compare(exe, image, [a for a, _, _ in checks])
        assert plan["outputItems"] == 193 and plan["outputEntries"] == 49
        for row, (args, values, _) in zip(rows, checks):
            assert row["entry"] == args[0]
            if isinstance(values[0], str):
                assert row["value"].replace(" ", "") == args[1]
            else:
                assert json.loads(row["value"]) == values
        pure, _, _, _ = compare(exe, image, [a for a, _, sz in checks if sz])
        assert pure["outputBytes"] == pure["outputHeaderBytes"] + 4*(start+15)//8
        assert plan["outputBytes"] == plan["outputHeaderBytes"] + inspect(exe, image, "모으기")["outputItemBytes"]


def faults(w, exe, fault):
    # Collect before entry and after return. Elements contain references to
    # other lists, some of which keep heap-backed integer limbs alive.
    def nested_copy(arity):
        lines = ["입력 원본 종류:목록<목록<정수>>"]
        lines += [f"입력 추가{n} 종류:정수" for n in range(1, arity)]
        lines += ["출력 목록<목록<정수>>", "변수 사본 종류:목록<목록<정수>> 값:[]",
                  "반복 방식:각각 모음:원본 이름:항목"]
        body = [f"1-{i} {line}" for i, line in enumerate(lines, 1)]
        body += [f"1-{len(lines)}-1 바꾸기 대상:사본 값:목록.추가(사본,항목)",
                 f"1-{len(lines)+1} 반환 사본"]
        return "\n".join(["1 함수 모으기", *body, ""])

    first, second = [[2**125, -3], [1], []], [[1, 2], [3]*111, [2**75]]
    _, image = program(w, exe, nested_copy(3), "중첩값")
    cases = [["모으기", json.dumps(rows), "0", "0"] for rows in [first, second, first]]
    args = ["run-many", image, "--usage", "--region", *command(cases)]
    ordinary = json.loads(run(exe, *args))
    forced = json.loads(run(fault, *args))
    assert ordinary["results"] == forced["results"]
    assert [json.loads(r["value"]) for r in forced["results"]] == [first, second, first]
    assert all(r["collections"] >= 2 for r in forced["usage"]["samples"])
    _, image = program(w, exe, nested_copy(4), "상한변조")
    args = ["run-many", image, "--region", "--case", "모으기", "--arg", "[]",
            "--arg", "0", "--arg", "0", "--arg", "0", *command([[*cases[0], "0"]])]
    run(exe, *args)
    code, out, err, _ = measure(w, fault, args)
    assert code and not out and b"E_REGION_GUARD" in err and "목록의 경계" in err.decode()


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--fault-exe", type=Path)
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    with TemporaryDirectory(prefix="목록 결과 ") as folder:
        w = Path(folder)
        image = examples(w, exe)
        boundaries(w, exe, image)
        refactoring(w, exe)
        shapes(w, exe)
        widths(w, exe)
        if args.fault_exe:
            faults(w, exe, args.fault_exe.resolve(strict=True))
            print("결과 목록 검사용 실행기 · 강제 회수 전후 중첩값 보존, 상한 변조 차단")
        print("결과 목록 통과 · 파형·경로·필터 6순서, 128회 재사용, 혼합 300회, 함수 합치기, 고정 폭 192종, 예산, 7가지 경로 거절")
