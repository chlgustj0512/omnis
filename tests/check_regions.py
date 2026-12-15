"""End-to-end checks on real, linked and deliberately awkward call graphs."""
import argparse
from itertools import permutations
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import ROOT, SHOP, digest, group, named, read, run, sub
from check_usage import command
from windows_memory import measure


EXAMPLES = ROOT / "examples"
SOURCE = EXAMPLES / "systems/계산구간.omni"
PEAK, MOVE = "최대진폭", "이동결과"


def inspect(exe, image, name):
    result = json.loads(run(exe, "inspect-region", image, name, "--expect", digest(image)))
    assert result["format"] == "omnis-region/1" and result["imageSha256"] == digest(image)
    assert result["eligible"] == (not result["findings"])
    assert result["eligible"] == ("frameBytes" in result)
    return result


def findings(exe, image, name):
    report = inspect(exe, image, name)
    assert not report["eligible"]
    return {issue["reason"]: issue for issue in report["findings"]}


def compare(exe, image, cases):
    args = command(cases)
    base = [exe, "run-many", image, "--expect", digest(image), "--usage"]
    plain = json.loads(run(*base, *args))
    guarded = json.loads(run(*base, "--region", *args))
    plan = guarded.pop("region")
    assert plan["guardedCalls"] == len(cases) and plan["eligible"]
    ordinary_samples = plain.pop("usage")["samples"]
    guarded_samples = guarded.pop("usage")["samples"]
    assert guarded == plain
    assert [s["instructions"] for s in ordinary_samples] == [s["instructions"] for s in guarded_samples]
    return plan, guarded["results"], ordinary_samples, guarded_samples


def blocks(w, exe):
    path = w/"계산.obc"
    plain = w/"일반.obc"
    flags = ["--stats", "--review-tasks", "--task-entry", PEAK]
    before = digest(SOURCE)
    original = json.loads(run(exe, "build", SOURCE, plain, *flags))
    report = json.loads(run(exe, "build", SOURCE, path, *flags,
                            "--require-region", PEAK, "--require-region", MOVE))
    plan = report.pop("region")
    assert original == report and digest(path) == digest(plain) == plan["imageSha256"]
    assert [e["function"] for e in plan["entries"]] == [PEAK, MOVE]
    assert plan["eligible"] and plan["functions"] == 4 and plan["maxDepth"] == 2
    peak = inspect(exe, path, PEAK)
    assert peak["functions"] == 2 and peak["backwardBranches"] > 0

    waves = [[], [0], [-32768], [32767, -1, -32768], [-234, 234, -2], [0, -1, 14, -6]*128]
    moves = [(1, []), (8, [0, 1, -3]), (2147483647, [1, -20]), (-2147483648, [-1, 7])]
    cases, expected = [], []
    for wave in waves:
        cases.append([PEAK, json.dumps(wave, separators=(",", ":"))])
        expected.append(max(map(abs, wave), default=0))
    for start, changes in moves:
        cases.append([MOVE, str(start), json.dumps(changes, separators=(",", ":"))])
        for dx in changes:
            start = max(-2**31, min(start+dx, 2**31-1))
        expected.append(start)
    layout, rows, ordinary, guarded = compare(exe, path, cases+cases[::-1])
    assert [int(r["value"]) for r in rows] == expected+expected[::-1]
    assert all(layout[k] == plan[k] for k in ("functions", "frameBytes", "maxDepth", "instructions"))
    assert all(s["collections"] == 0 for s in guarded)
    assert all(b["gcPeakBytes"] <= a["gcPeakBytes"] for a, b in zip(ordinary, guarded))
    args = ["run-many", path, "--region", *command(cases[:1])]
    short = str(peak["frameBytes"]-1)
    code, out, err, _ = measure(w, exe, ["--memory-stats", "--run-memory", short, *args])
    assert code == 3 and not out and b"--run-memory" in err
    assert json.loads(err.splitlines()[-1])["runsStarted"] == 0
    code, out, err, _ = measure(w, exe, ["--memory-stats", "--run-memory", "32KiB", *args])
    assert code == 0 and json.loads(out)["region"]["guardedCalls"] == 1
    assert peak["frameBytes"] <= json.loads(err)["runPeakBytes"] <= 32768
    run(exe, "inspect-region", path, PEAK, "--expect", "0"*64, error="E_EXPECT")
    run(exe, "inspect-region", path, "미등록", error="E_NAME")
    run(exe, "inspect-region", path, PEAK, "--case", MOVE, error="E_ARGUMENT")
    run(exe, "run-many", path, "--expect", "0"*64, *args[2:], error="E_EXPECT")
    for option in ["--unbox-inputs", "--region"]:
        run(exe, "run-many", path, option, *args[2:], error="E_ARGUMENT")
    corrupt = w/"손상.obc"
    corrupt.write_bytes(path.read_bytes()[:-1])
    run(exe, "inspect-region", corrupt, PEAK, error="E_OBC")
    run(exe, "run-many", corrupt, *args[2:], error="E_OBC")
    assert before == digest(SOURCE)
    return path


def allocations(w, exe, image):
    # Count actual requests in run_prepared_entry. The observer sees the
    # extra frame in the ordinary call only if the loop runs at least once.
    args = command([[PEAK, "[]"], [PEAK, "[-32768,2]"], [MOVE, "1", "[1,2]"]]*2)
    base = ["--memory-stats", "run-many", image, "--usage"]
    def invoke(*options):
        code, out, err, _ = measure(w, exe, [*base, *options, *args])
        assert code == 0 and json.loads(err)["runsStarted"] == 6
        return json.loads(out)
    plain, guarded = invoke(), invoke("--region")
    assert plain["results"] == guarded["results"]
    counts = plain["usage"]["samples"]
    assert [r["allocations"] for r in counts] == [2, 3, 3]*2
    assert 0 < counts[0]["allocatedBytes"] < counts[1]["allocatedBytes"] == guarded["region"]["frameBytes"]
    assert all(r["allocatedBytes"] == r["allocations"] == 0 for r in guarded["usage"]["samples"])
    unchanged = json.loads(run(exe, *base[1:], *args))
    assert all("allocations" not in r and "allocatedBytes" not in r for r in unchanged["usage"]["samples"])


def rejected(w, exe, saved):
    before = digest(saved)
    fresh = w/"보류.obc"
    dynamic = EXAMPLES/"refactor/09-주기계산.omni"
    image = w/"계산패키지.obc"
    package = w/"계산패키지.ons"
    run(exe, "pack", package, dynamic)
    run(exe, "build", package, image)
    data = read(package)
    saved_package = digest(package)
    problems = findings(exe, image, "소리블록")
    # This append is bounded by input 1. The exact product still prevents
    # reservation. Non-bounded append sites are checked by check_outputs.py.
    assert inspect(exe, image, "소리블록")["outputBoundByInput"] == 1
    assert "storage" not in problems and problems["number"]["operator"] == "*"
    route = problems["number"]["route"]
    assert [x["function"] for x in route] == ["소리블록", "증폭"]
    assert route[-1]["id"] == sub(data, named(data, "증폭"))[-1]["id"]
    # Empty input never executes the offending append. It still has to fail.
    cases = command([["소리블록", "[]", "1"]])
    run(exe, "run-many", image, *cases)
    run(exe, "run-many", image, "--region", *cases, error="E_REGION")
    for target in (fresh, saved):
        run(exe, "build", package, target, "--require-region", "소리블록", error="E_REGION")
    run(exe, "build", SOURCE, fresh, "--require-region", "없는입구", error="E_NAME")
    run(exe, "build", SOURCE, fresh, "--require-region", PEAK, "--rv64", error="E_ARGUMENT")
    assert not fresh.exists() and before == digest(saved) and saved_package == digest(package)

    # Overflow choices remain distinct. Unsafe unrelated functions do not
    # poison a pure entry, and a rejected later case prevents all execution.
    fixed = EXAMPLES/"numbers/한칸.omni"
    mixed = w/"선택.obc"
    run(exe, "build", fixed, mixed, "--require-region", "주함수")
    good = [["주함수"], ["순환예제"], ["포화예제"]]
    _, rows, _, _ = compare(exe, mixed, good)
    assert [r["value"] for r in rows] == ['실패("E_RANGE")', "0", "255"]
    assert "number" in findings(exe, mixed, "일반예제")
    cmd = ["--memory-stats", "run-many", mixed, "--region", *command(good+[["일반예제"]])]
    code, out, err, _ = measure(w, exe, cmd)
    assert code and not out and b"E_REGION" in err and json.loads(err.splitlines()[-1])["runsStarted"] == 0
    run(exe, "build", fixed, fresh, "--require-region", "주함수",
        "--require-region", "일반예제", error="E_REGION")
    assert not fresh.exists()


def paths(w, exe):
    # Same callee at two depths, two separate roots, and the same storage
    # reused in different orders. A first-visit-only depth walk fails here.
    source = w/"경로.omni"
    source.write_bytes("""1 함수 끝값
1-1 입력 수 종류:정수
1-2 출력 정수
1-3 반환 수
2 함수 중간
2-1 출력 정수
2-2 반환 끝값(수:23)
3 함수 선택값
3-1 입력 짧게 종류:판정
3-2 출력 정수
3-3 조건 값:짧게
3-3-1 참일때
3-3-1-1 반환 끝값(수:17)
3-3-2 거짓일때
3-3-2-1 반환 중간()
4 함수 순환
4-1 출력 정수
4-2 반환 순환()
5 함수 가림
5-1 입력 통과 종류:판정
5-2 출력 정수
5-3 조건 값:통과
5-3-1 참일때
5-3-1-1 반환 10
5-3-2 거짓일때
5-3-2-1 반환 2 ^ 100
""".encode())
    image = w/"경로.obc"
    run(exe, "build", source, image, "--require-region", "선택값")
    assert inspect(exe, image, "선택값")["maxDepth"] == 3
    assert findings(exe, image, "순환")["recursion"]["callee"]["function"] == "순환"
    assert findings(exe, image, "가림")["number"]["operator"] == "^"
    assert run(exe, "run", image, "가림", "--arg", "거짓") == str(2**100)
    run(exe, "run-many", image, "--region", "--case", "가림", "--arg", "참", error="E_REGION")
    samples = [(["끝값", str(2**100)], str(2**100)), (["선택값", "거짓"], "23"), (["선택값", "참"], "17")]
    for perm in permutations(samples):
        cases, expected = zip(*perm)
        plan, answers, _, _ = compare(exe, image, cases)
        assert plan["maxDepth"] == plan["functions"] == 3
        assert [r["value"] for r in answers] == list(expected)

    chain = w/"사슬.omni"
    chain.write_bytes("\n".join(f"{i} 함수 단계{i}\n{i}-1 출력 정수\n{i}-2 반환 " +
                               (f"단계{i+1}()" if i < 65 else "7") for i in range(1, 66)).encode())
    tall = w/"사슬.obc"
    run(exe, "build", chain, tall, "--require-region", "단계2")
    assert inspect(exe, tall, "단계2")["maxDepth"] == 64
    assert compare(exe, tall, [["단계2"]])[1][0]["value"] == "7"
    assert "depth" in findings(exe, tall, "단계1")


def repeated(w, exe):
    program = w/"반복.omni"
    program.write_bytes("""1 함수 한칸
1-1 입력 수 종류:무부호정수<16>
1-2 출력 무부호정수<16>
1-3 반환 무부호정수<16>.순환더하기(수,1)
2 함수 전진
2-1 입력 개수 종류:정수
2-2 출력 무부호정수<16>
2-3 변수 좌표 종류:무부호정수<16> 값:65534
2-4 반복 방식:정해진횟수 횟수:개수
2-4-1 바꾸기 대상:좌표 값:한칸(수:좌표)
2-5 반환 좌표
""".encode())
    image = w/"반복.obc"
    run(exe, "build", program, image, "--require-region", "전진")
    item = ["전진", "32000"]
    _, results, _, samples = compare(exe, image, [item])
    assert results[0]["value"] == str((65534+32000) % 65536)
    # Neither the guard nor reuse across cases may reset the image limit.
    count = 16_000_000 // samples[0]["instructions"] + 1
    assert 1 < count <= 128
    run(exe, "run-many", image, "--region", *command([item]*count), error="바이트코드 명령 실행 한도")
    run(exe, "run-many", image, "--region", *command([item, ["전진", "-1"]]), error="E_DOMAIN")


def effects(w, exe):
    for label, entry, expected in [
        ("tasks/저녁준비", "주함수", {"wait", "task"}),
        ("tasks/게임입력전달", "주함수", {"channel", "task"}),
        ("files/공유표식위치", "표식읽기", {"file"}),
    ]:
        src = EXAMPLES/(label+".omni")
        image = w/(src.stem+".obc")
        run(exe, "build", src, image)
        issues = findings(exe, image, entry)
        assert expected <= set(issues) and issues["batchEffects"]["scope"] == "image"
        assert all(issues[x]["route"] for x in expected)
        target = w/"외부.obc"
        run(exe, "build", src, target, "--require-region", entry, error="E_REGION")
        run(exe, "run-many", image, "--region", "--case", entry, error="E_BATCH_EFFECT")
        assert not target.exists()

    app, image = SHOP/"가게.omni", w/"연결.obc"
    lock = ["--lock", SHOP/"가게.lock", "--library", SHOP/"가.ons", "--library", SHOP/"나.ons"]
    original = group(SHOP)
    run(exe, "build", app, image, *lock)
    route = findings(exe, image, "주함수")["number"]["route"]
    assert [s["function"] for s in route] == ["주함수", "정산", "차감"]
    assert route[0]["unit"] == 0 and route[1]["unit"] == route[2]["unit"] != 0
    assert route[-1]["module"] == "계산"
    package = read(SHOP/"가.ons")
    first_math, = [n for n in sub(package, named(package, "차감")) if n["kind"] == "const"]
    assert first_math["attributes"]["value"][:2] == ["binary", "-"]
    assert route[-1]["id"] == first_math["id"]
    run(exe, "build", app, w/"거절.obc", *lock, "--require-region", "주함수", error="E_REGION")
    assert not (w/"거절.obc").exists() and group(SHOP) == original
    # A safe entry can cross a pinned package boundary too.
    reader = w/"기본값.omni"
    reader.write_bytes("1 함수 주함수\n1-1 출력 정수\n1-2 반환 기준::기본값()\n".encode())
    allowed = w/"기본값.obc"
    run(exe, "build", reader, allowed, *lock, "--require-region", "주함수")
    assert inspect(exe, allowed, "주함수")["maxDepth"] == 2
    assert compare(exe, allowed, [["주함수"]])[1][0]["value"] == "30"
    assert group(SHOP) == original


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--fault-exe", type=Path)
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    with TemporaryDirectory(prefix="계산 구간 ") as folder:
        w = Path(folder)
        saved = blocks(w, exe)
        allocations(w, exe, saved)
        if args.fault_exe:
            fault = args.fault_exe.resolve(strict=True)
            assert digest(fault) != digest(exe)
            for case, detail in [([PEAK, "[2]"], "할당"), ([MOVE, "0", "[1]"], "회수")]:
                base = [fault, "run-many", saved]
                assert run(*base, *command([case])) == run(exe, *base[1:], *command([case]))
                code, out, err, _ = measure(w, fault, [*base[1:], "--region", *command([case])])
                assert code == 2 and not out and b"E_REGION_GUARD" in err and detail in err.decode(), err
            print("계산 구간 검사용 실행기 · 할당·회수 강제 요청을 각각 결과 출력 전에 중단")
        rejected(w, exe, saved)
        paths(w, exe)
        repeated(w, exe)
        effects(w, exe)
        print("계산 구간 통과 · 소리와 위치 20건, 호출 경로 6순서, 64·65단계, 고정 ID, 작업·대기·파일·통신 거절")
