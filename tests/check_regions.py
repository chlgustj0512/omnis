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


def fixed_arrays(w, exe, fault):
    from test_channels import fn

    source = SOURCE.with_name("좌우교환.omni")
    image = w/"좌우.obc"
    run(exe, "build", source, image, "--require-region", "두쌍교환", "--require-region", "연속교환")
    a, b = [f"array<signed<16>,2>.of({x})" for x in ("-32768,32767", "15,-31")]
    cases = [["두쌍교환", a, b], ["좌우교환", b], ["두쌍교환", b, a]]
    plan, rows, _, _ = compare(exe, image, cases)
    assert [row["value"] for row in rows] == [
        "배열[배열[32767, -32768], 배열[-31, 15]]", "배열[-31, 15]",
        "배열[배열[-31, 15], 배열[32767, -32768]]"]
    assert plan["arrayBytes"] == inspect(exe, image, "두쌍교환")["arrayBytes"]
    args = ["run-many", image, "--usage", "--region", *command(cases)]
    budget = plan["arrayBytes"] + plan["frameBytes"]
    code, out, err, _ = measure(w, exe, ["--memory-stats", "--run-memory", str(budget-1), *args])
    assert code == 3 and not out and b"--run-memory" in err and json.loads(err.splitlines()[-1])["runsStarted"] == 0
    code, out, err, _ = measure(w, exe, ["--memory-stats", *args])
    assert not code and json.loads(err)["runsStarted"] == 3
    assert all(v["allocations"] == v["collections"] == 0 for v in json.loads(out)["usage"]["samples"])

    spec = inspect(exe, image, "연속교환")
    unit, header = spec["arrayBytesPerItem"], spec["arrayHeaderBytes"]
    assert spec["outputBoundByInput"] == spec["arrayBoundEntries"] == 1
    assert header+unit == inspect(exe, image, "좌우교환")["arrayBytes"]
    samples = [(-32768+i, 32767-i) for i in range(128)]
    cases, expected = [], []
    for n in (0, 2, 128, 1, 0):
        pairs = samples[:n]
        arg = ",".join(f"array<signed<16>,2>.of({x},{y})" for x, y in pairs)
        cases.append(["연속교환", f"[{arg}]"])
        expected.append("["+", ".join(f"배열[{y}, {x}]" for x, y in pairs)+"]")
    assert "arrayBytes" not in compare(exe, image, cases[:1])[0]
    plan, rows, _, _ = compare(exe, image, cases)
    assert [r["value"] for r in rows] == expected
    assert plan["arrayBytes"] == header+unit*128 and plan["outputItems"] == 131
    budget = plan["arrayBytes"] + plan["frameBytes"] + plan["outputBytes"]
    args = ["run-many", image, "--usage", "--region", *command(cases)]
    code, out, err, _ = measure(w, exe, ["--memory-stats", "--run-memory", str(budget-1), *args])
    assert code == 3 and not out and b"--run-memory" in err and json.loads(err.splitlines()[-1])["runsStarted"] == 0
    code, out, err, _ = measure(w, exe, ["--memory-stats", *args])
    assert not code and json.loads(err)["runsStarted"] == len(cases)
    assert all(v["allocations"] == 0 for v in json.loads(out)["usage"]["samples"])

    # The same constructor may occur on either branch, before and after a
    # loop, or inside a helper revisited by an unbounded loop. Reject the last.
    pair = "array<integer,2>"
    text = fn(1, "pair0", [("x", "integer")], pair, [f"return {pair}.of(x,3)"])
    text += fn(2, "choose0", [("yes", "boolean")], pair,
               ["if value:yes\n@-1 then\n@-1-1 return pair0(1)\n@-2 else\n@-2-1 return pair0(2)"])
    text += fn(3, "keep0", [("n", "integer")], "list<integer>", [
        "const first value:array.to_list(pair0(7))", "loop mode:times count:n\n@-1 const x value:pairless0()",
        "const later value:pair0(9)", "return first"])
    text += fn(4, "many0", [("n", "integer")], "integer", [
        "loop mode:times count:n\n@-1 const x value:array<integer,1>.of(2)\n@-2 const y value:choose0(true)",
        "return 0"])
    text += fn(5, "pairless0", [], "array<integer,0>", ["return array<integer,0>.of()"])
    text += fn(6, "block0", [("xs", "list<signed<16>>")], "signed<16>", [
        "const p value:array<signed<16>,2>.of(12,-34)", "return array.get(p,1)"])
    for n in (3, 4):
        text += fn(4+n, f"hold{n}", [(f"l{i}", "list<integer>") for i in range(n)],
                   "array<list<integer>,2>", ["return array<list<integer>,2>.of(l2,l0)"])
    # Small call graph, more live reservation requests than the entire host budget.
    for k in range(1, 26):
        text += fn(8+k, f"pair{k}", [("x", "integer")], pair,
                   [f"const y value:pair{k-1}(x)", f"return pair{k-1}(x)"])
    # A helper and a direct array inside the append. Even dropped items
    # consume the first pair. An empty traversal still pays the fixed cost.
    text += fn(34, "filter0", [("xs", "list<integer>")], f"list<{pair}>", [
        "const base value:pair0(17)", f"var out type:list<{pair}> value:[]",
        "loop mode:each items:xs name:x\n@-1 const p value:pair0(x)\n@-2 if value:(x != 0)"
        "\n@-2-1 then\n@-2-1-1 set target:out value:list.append(out,"
        f"{pair}.of(array.get(p,0),array.get(base,0)))\n@-2-2 else\n@-2-2-1 continue", "return out"])
    text += fn(35, "scaled0", [("xs", "list<integer>")], f"list<{pair}>", [
        f"var out type:list<{pair}> value:[]", "loop mode:each items:xs name:x"
        "\n@-1 set target:out value:list.append(out,pair21(x))", "return out"])
    sample = "signed<16>"
    text += fn(36, "pass0", [("xs", f"list<{sample}>")], f"list<{sample}>", [
        f"var out type:list<{sample}> value:[]", "loop mode:each items:xs name:x"
        f"\n@-1 set target:out value:list.append(out,array.get(array<{sample},2>.of(3,x),1))", "return out"])
    for n in (3, 4):
        inputs = [("pad", "integer"), ("xs", "list<list<integer>>"), ("ys", "list<integer>")]
        nested = "array<list<integer>,2>"
        text += fn(34+n, f"wrap{n}", inputs+[("extra", "integer")]*(n-3), f"list<{nested}>", [
            f"var out type:list<{nested}> value:[]", "loop mode:each items:xs name:x"
            f"\n@-1 set target:out value:list.append(out,{nested}.of(ys,x))", "return out"])
    src, image = w/"경계.omni", w/"경계.obc"
    src.write_bytes(text.encode())
    run(exe, "build", src, image)
    assert inspect(exe, image, "choose0")["arrayBytes"] == inspect(exe, image, "pair0")["arrayBytes"]
    cases = [["keep0", "4"], ["choose0", "true"], ["pairless0"], ["choose0", "false"]]
    _, rows, _, _ = compare(exe, image, cases)
    assert [r["value"] for r in rows] == ["[7, 3]", "배열[1, 3]", "배열[]", "배열[2, 3]"]
    blocked = findings(exe, image, "many0")["storage"]
    assert blocked["sites"] == 2 and blocked["route"][-1]["path"] == "4-3-1"
    assert findings(exe, image, "pair25")["storage"]["operation"] == "call"
    run(exe, "run-many", image, "--region", *command(cases + [["many0", "0"]]), error="[4-3-1] E_REGION")
    pcm = w/"표본.raw"
    pcm.write_bytes(bytes(1040))
    blocks = json.loads(run(exe, "run-blocks", image, "block0", "--read-file", pcm))
    assert blocks["collections"] == 0 and [r["value"] for r in blocks["samples"]] == ["-34"]*3

    items = [["filter0", "[]"], ["filter0", "[0,0,0,0]"], ["filter0", "[2,0,-6]"]]
    assert compare(exe, image, items[:1])[0]["arrayBytes"] == header+unit
    plan, rows, _, _ = compare(exe, image, items)
    assert [r["value"] for r in rows] == ["[]", "[]", "[배열[2, 17], 배열[-6, 17]]"]
    assert plan["arrayBytes"] == header+unit*(1+2*4)
    # The expensive function has zero input here. Never multiply its
    # coefficient by another row's length. Reject overflow before dispatch.
    assert compare(exe, image, items+[["scaled0", "[]"]])[0]["arrayBytes"] == plan["arrayBytes"]
    code, out, err, _ = measure(w, exe, ["--memory-stats", "run-many", image, "--region",
                                        *command(items+[["scaled0", "[1,2,3,4,5,6,7,8,9]"]])])
    assert code == 3 and not out and b"E_RESOURCE" in err and json.loads(err.splitlines()[-1])["runsStarted"] == 0
    for raw in (b"", bytes(range(6)), bytes(range(256))*2+b"\x00\x80"):
        pcm.write_bytes(raw)
        result = json.loads(run(exe, "run-blocks", image, "pass0", "--read-file", pcm))
        assert result["collections"] == 0 and result["complete"]
        assert b"".join(bytes.fromhex(r["hexLE"]) for r in result["samples"]) == raw
        assert result["region"].get("arrayBytes", 0) == (header+unit*min(len(raw)//2, 256) if raw else 0)
    raw = bytes(range(256))*11+b"\x00\x80"
    pcm.write_bytes(raw)
    result = json.loads(run(exe, "run-blocks", image, "pass0", "--read-file", pcm, "--workers", "3"))
    assert result["workers"] == 3 and result["collections"] == 0 and result["complete"]
    assert b"".join(bytes.fromhex(r["hexLE"]) for r in result["samples"]) == raw
    assert result["region"]["arrayBytes"] == header+unit*256
    if fault:
        cmd = ["run-many", image, "--usage", "--region"]
        args = command([["wrap3", "1", "[[2],[3,4],[]]", "[5]"], ["wrap3", "1", "[[7]]", "[]"]])
        forced = json.loads(run(fault, *cmd, *args))
        assert forced["results"] == json.loads(run(exe, *cmd, *args))["results"]
        assert [r["value"] for r in forced["results"]] == [
            "[배열[[5], [2]], 배열[[5], [3, 4]], 배열[[5], []]]", "[배열[[], [7]]]"]
        assert all(r["collections"] >= 2 for r in forced["usage"]["samples"])
        args = command([["wrap4", "1", "[[2]]", "[3]", "0"]])
        run(exe, *cmd, *args)
        run(fault, *cmd, *args, error="[38-7-1] E_REGION_GUARD")

        # Roots reachable only through the returned array must survive a forced collection.
        cmd = ["run-many", image, "--usage", "--region"]
        args = command([["hold3", "[3]", "[]", "[5,6]"], ["hold3", "[]", "[1]", "[4]"]])
        forced = json.loads(run(fault, *cmd, *args))
        assert forced["results"] == json.loads(run(exe, *cmd, *args))["results"]
        assert [r["value"] for r in forced["results"]] == ["배열[[5, 6], [3]]", "배열[[4], []]"]
        assert all(r["collections"] >= 2 for r in forced["usage"]["samples"])
        args = command([["hold4", "[1]", "[]", "[2]", "[]"]])
        run(exe, *cmd, *args)
        run(fault, *cmd, *args, error="E_REGION_GUARD")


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
        fixed_arrays(w, exe, args.fault_exe)
        print("고정 배열 · 반환값 보존, 단일 순회와 필터, 상한 없는 반복 거절, 예약 예산, 주기 입력")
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
