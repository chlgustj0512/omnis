"""Use the public VM and real editor. Exercise mistakes hidden by equal totals."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import struct
import subprocess
from tempfile import TemporaryDirectory

from check_refactor import CLI, SHOP, Suite, digest, refactor, run
from check_fold_refactor import altered_files, reject
from check_refactor_guide import choose, save
from check_workspace import tree
from source_fixture import fixed_id, pin

PROGRAM = """1 함수 시작
1-1 입력 열들 종류:목록<글자>
1-2 입력 초기 종류:정수
1-3 출력 결과<정수,글자>
1-4 조건 값:목록.조회(열들,1)!=있음("가격")
1-4-1 참일때
1-4-1-1 반환 실패("머리")
1-4-2 거짓일때
1-5 반환 성공(초기)

2 함수 갱신
2-1 입력 누계 종류:정수
2-2 입력 행 종류:목록<글자>
2-3 출력 결과<정수,글자>
2-4 상수 대상 값:목록.조회(행,1)
2-5 조건 값:대상=있음("중단")
2-5-1 참일때
2-5-1-1 반환 실패("본문")
2-5-2 거짓일때
2-6 조건 값:대상=있음("A")
2-6-1 참일때
2-6-1-1 반환 성공(누계+1)
2-6-2 거짓일때
2-7 반환 성공(누계)

3 함수 완료
3-1 입력 마지막 종류:정수
3-2 출력 결과<정수,글자>
3-3 조건 값:마지막<0
3-3-1 참일때
3-3-1-1 반환 실패("음수")
3-3-2 거짓일때
3-4 상수 합계 값:마지막+0
3-5 반환 성공(합계)
"""
CALLS = ["시작", "갱신", "완료"]
EXTRACT = ["extract", "완료", "합계", "결과만들기"]


def table(suite, name, body):
    path = suite.home/name
    path.write_bytes(body.encode())
    return path


def sample(path, initial=2, mode="csv"):
    return ["--rows-case", *CALLS, mode, path, str(initial)]


def check_cells(review, header=1, column=1):
    # Independent event stream. The header is record 1. Includes reads
    # inside option equality and the callback boundaries, even at EOF.
    h = sha256()

    def cells(record, col, ops):
        for op in ops:
            h.update(op.encode()+struct.pack("<QQ", record, col))

    def boundary(phase, record):
        h.update(phase.encode()+b"\0"+struct.pack("<Q", record))

    cells(1, header, "IL")
    boundary("start", 1)
    for n in (2, 3):
        cells(n, column, "ILL")
        boundary("step", n)
    boundary("finish", 3)
    assert review["cellUses"] == 8 and review["cellUsesSha256"] == h.hexdigest(), review


def hidden(suite, name, good, bad, data, entries, field, **expected):
    """Check the counterexample before injecting it into a proposed copy."""
    src = table(suite, name+".omni", good)
    candidate = table(suite, name+" 오답.omni", bad)
    reports = []
    for p in (src, candidate):
        image = p.with_suffix(".obc")
        run(suite.exe, "build", p, image)
        args = [suite.exe, "fold-rows", image, *CALLS, "--read-file", data]
        if entries:
            args += ["--arg", "2"]
        ordinary = json.loads(run(*args))
        report = json.loads(run(*args, "--review-rows"))
        review = report.pop("review")
        assert ordinary == report and "review" not in ordinary
        reports.append((ordinary, review))
    (before, old), (after, new) = reports
    assert before == after and before["root"]["tag"] == "ok"
    assert {k for k in old if old[k] != new[k]} == {field}, (old, new)
    if entries:
        assert before["root"]["payload"]["value"] == "3"
        check_cells(old)
        check_cells(new, **expected)
        args = [src, *EXTRACT, *sample(data)]
    else:
        args = [src, "extract", "완료", "반환", "결과만들기", "--rows-case", *CALLS, "csv", data]

    class Incorrect(refactor.Project):
        def build(self, directory, image, app, lock):
            if directory == self.after:
                (directory/app).write_bytes(candidate.read_bytes())
            super().build(directory, image, app, lock)

    reject(suite, Incorrect, args, "E_ROW_TRACE", "최종 결과는 같지만", "1번째", field)
    if entries:
        reject(suite, Incorrect, [*args, "--run-memory", "4KiB"], "E_ROW_TRACE", field)
    assert src.read_text("utf8") == good


def counterexamples(suite):
    data = table(suite, "같은 열.csv", "가격,가격\nA,A\nB,B")
    hidden(suite, "열이름", PROGRAM, PROGRAM.replace("조회(열들,1)", "조회(열들,2)"),
           data, True, "cellUsesSha256", header=2)
    hidden(suite, "가격열", PROGRAM, PROGRAM.replace("조회(행,1)", "조회(행,2)"),
           data, True, "cellUsesSha256", column=2)
    hidden(suite, "계산행", PROGRAM, PROGRAM.replace('있음("A")', '있음("B")'),
           data, True, "statesSha256")
    last = (CLI.parent/"마지막행.omni").read_text("utf8")
    first = last.replace("2-4 반환 성공(있음(이번행))", """2-4 대조 값:직전
2-4-1 경우 패턴:없음
2-4-1-1 반환 성공(있음(이번행))
2-4-2 경우 패턴:있음(지난행)
2-4-2-1 반환 성공(직전)""")
    for i, text in enumerate(["", '같은\n두 줄']):
        rows = table(suite, f"같은 행{i}.csv", f'메모\n"{text}"\n"{text}"')
        hidden(suite, f"기록{i}", last, first, rows, False, "cellUsesSha256")


def limits(suite):
    # Internal differences alone cannot prove a user-visible regression.
    # Conversely, the same trace on one input does not prove equivalence.
    data = table(suite, "두 종류.csv", "가격\nA\nB")
    more = table(suite, "세 종류.csv", "가격\nA\nB\nC")
    src = table(suite, "범위.omni", PROGRAM)
    args = [src, *EXTRACT, *sample(data)]
    for other in (sample(data, 7), sample(data, mode="tsv")):
        reject(suite, altered_files("result"), [*args, *other], "E_COVERAGE")
    swapped = PROGRAM.replace('대상=있음("중단")', '있음("중단")=대상')
    different = PROGRAM.replace('대상=있음("A")', '대상!=있음("B")')

    def substitute(source):
        class Candidate(refactor.Project):
            def build(self, directory, image, app, lock):
                if directory == self.after:
                    (directory/app).write_bytes(source.encode())
                super().build(directory, image, app, lock)
        return Candidate

    reject(suite, substitute(swapped), args, "E_ROW_TRACE", "최종 결과는 같지만", "칸 위치나 사용 방식")
    left, right = (suite.home/p for p in ("원래.obc", "변경.obc"))
    run(suite.exe, "build", src, left)
    run(suite.exe, "build", table(suite, "조건.omni", different), right)

    def trace(image, path):
        return json.loads(run(suite.exe, "fold-rows", image, *CALLS, "--read-file", path,
                              "--arg", "2", "--review-rows"))

    assert trace(left, data) == trace(right, data)
    assert [trace(p, more)["root"]["payload"]["value"] for p in (left, right)] == ["3", "4"]
    reject(suite, substitute(different), [*args, *sample(more)], "E_BEHAVIOR", "2번째", "payload.value")


def examples(suite):
    src = table(suite, "정산.omni", PROGRAM)
    data = table(suite, "값.csv", "가격,판매\nA,A\nB,B")
    tsv = table(suite, "값.tsv", '\ufeff가격\t판매\r\nA\t"인용""\n문자"\r\nB\tB')
    head = table(suite, "머리.csv", "가격,판매\n")
    bad = table(suite, "열누락.csv", "다름\nA\nB")
    stop = table(suite, "중단.csv", "가격\nA\n중단\nB")
    args = [src, *EXTRACT]
    probes = [*sample(data), *sample(tsv, 7, "tsv"), *sample(head, -1), *sample(bad), *sample(stop)]
    summary = run(*(part for part in suite.tool if part != "--json"), *args, *probes, "--usage")
    assert "시작에서 실패 일치" in summary and "누적에서 실패 일치" in summary
    assert "마무리에서 실패 일치" in summary and "2열 · 자료 2행" in summary
    assert summary.count("칸 사용과 상태 일치") == 5 and "원본·요청 지문" in summary
    _, report = suite.edit("연속 분리", *args, *probes, "--row-bytes", 64, "--usage",
                           "--then", "extract", "갱신", "대상", "검사하기")
    results = [item["result"] for item in report["results"]]
    assert len(report["steps"]) == 2
    assert [(r["phase"], r["rows"], r["root"]["tag"], r["root"]["payload"]["value"]) for r in results] == [
        ("finish", 2, "ok", "3"), ("finish", 2, "ok", "8"), ("finish", 0, "err", "음수"),
        ("start", 0, "err", "머리"), ("step", 2, "err", "본문")]
    assert results[-1]["bytesConsumed"] < stop.stat().st_size
    assert results[0]["review"]["headerSha256"] == results[1]["review"]["headerSha256"]
    assert results[0]["review"]["argumentsSha256"] != results[1]["review"]["argumentsSha256"]
    assert [r["review"]["separator"] for r in results] == ["csv", "tsv", "csv", "csv", "csv"]
    for r in results:
        assert r["review"]["rowBytes"] == 64 and r["review"]["argumentCount"] == 1
    for side in ("before", "after"):
        counts = report["usage"][side][src.name]["samples"]
        assert len(counts) == len(results) and all(c["instructions"] > 0 for c in counts)
        assert [c["finishTicks"] is None for c in counts] == [False]*3+[True]*2
    _, bounded = suite.edit("표 한도", *args, *probes, "--row-bytes", 64, "--run-memory", "4KiB",
                            "--usage", "--then", "extract", "갱신", "대상", "검사하기")
    for stage in bounded["steps"]:
        assert [x["result"] for x in stage["results"]] == [r for r in results for _ in range(2)]
        assert [x.get("runLimitBytes") for x in stage["results"]] == [None, 4096]*len(results)
        for side in ("before", "after"):
            for i, cost in enumerate(stage["usage"][side][src.name]["samples"]):
                if i % 2:
                    assert cost["gcPeakBytes"] <= cost["runPeakBytes"] <= 4096
                else:
                    assert "runPeakBytes" not in cost
    suite.edit("증가", *args, *sample(data), "--no-growth", error="E_GROWTH")
    pkg = suite.home/"정산.ons"
    run(suite.exe, "pack", pkg, src)
    _, edited = suite.edit("패키지", pkg, *EXTRACT, *sample(data), "--row-bytes", 64)
    assert edited["results"] == report["results"][:1]

    menu = [*suite.tool, src, "guide", "합계 계산을 「결과만들기」 함수로 분리해줘."]
    pick, = choose([*menu, *sample(data)])
    run(*menu, *sample(data, 4), "--pick", pick["pick"], error="E_STALE")
    saved = save([*menu, *sample(data)], pick, suite.home/"안내")
    expected = ["--expect", json.loads(run(*suite.tool, *args, *sample(data)))["basis"]]
    assert saved["results"][0]["result"]["root"]["payload"]["value"] == "3"
    for case in [sample(data, 1), sample(data, mode="tsv"), [*sample(data), "--row-bytes", 63]]:
        suite.edit("판본", *args, *case, *expected, error="E_STALE")
    data.write_bytes(data.read_bytes().replace(b"A,A", b"A,C"))
    suite.edit("다른 값", *args, *sample(data), *expected, error="E_STALE")
    with data.open("r+b"):
        suite.edit("쓰기", *args, *sample(data), error="E_FOLD_INPUT")

    for switches, error in [
        (["--row-bytes", "5"], "E_CASE"), (sample(data, mode="auto"), "E_CASE"),
        (sample(data)[:-1], "E_FOLD_TYPE"), (["--rows-case", *CALLS, "csv"], "E_CASE"),
        ([*sample(data), "--case", "완료", "3"], "E_CASE"),
        ([*sample(data), "--row-bytes", "3"], "E_ROWS_SIZE"),
        ([*sample(data), "--row-bytes", "0"], "E_CASE"),
        (sample(table(suite, "너비.csv", "가격,추가\nA")), "E_ROWS_WIDTH"),
        (sample(table(suite, "누락.csv", '가격\n"A')), "E_ROWS_QUOTE")]:
        suite.edit("거절", *args, *switches, error=error)

    class DifferentTool(refactor.Project):
        def __init__(self, args, work, prior=None):
            super().__init__(args, work, prior)
            if prior:
                self.tools[self.exe] = "0"*64

    reject(suite, DifferentTool, [*args, *sample(data), "--then", "extract", "갱신", "대상", "검사하기"],
           "E_STALE", "2단계", "실행기")

    class Untrusted(refactor.Project):
        def run(self, *parts):
            raw = super().run(*parts)
            if "--review-rows" in parts:
                reply = json.loads(raw)
                reply["root"]["payload"]["value"] = "999"
                raw = json.dumps(reply).encode()
            return raw
    reject(suite, Untrusted, [*args, *sample(data)], "E_FOLD_RESULT")


def stream(suite):
    src = table(suite, "긴 표.omni", PROGRAM)
    image = src.with_suffix(".obc")
    run(suite.exe, "build", src, image)
    # Under a split budget these tiny inputs collect once, after the last
    # callback. A failed header has neither a step nor a finish to charge.
    for phase, text, value in (("start", "오류", "머리"), ("step", "가격\n중단", "본문"),
                               ("finish", "가격\nA", "3")):
        sample = table(suite, phase + ".csv", text)
        args = ["fold-rows", image, *CALLS, "--read-file", sample, "--arg", "2"]
        row = json.loads(run(suite.exe, "--run-memory", "16KiB", *args, "--usage"))
        usage = row.pop("usage")
        assert row == json.loads(run(suite.exe, *args))
        assert row["phase"] == phase and row["root"]["payload"]["value"] == value
        assert usage["collections"] == 1 and usage["collectionTicks"] <= usage[phase + "Ticks"], usage
        assert (usage["finishTicks"] is not None) == (phase == "finish")
        assert usage["maxChunkTicks"] == usage["readTicks"] + usage["stepTicks"], usage
    path = table(suite, "긴 표.csv", "가격,판매\n" + "A,A\nB,B\n"*4096)
    args = [suite.exe, "fold-rows", image, *CALLS, "--read-file", path, "--arg", "2"]
    for extra in [("--usage", "--review-rows"), ("--review-rows", "--review-rows"),
                  ("--usage", "--usage"), ("--review-rows", "--usage")]:
        run(*args, *extra, error="E_ARGUMENT")
    plain = json.loads(run(*args))
    measured = json.loads(run(*args, "--usage"))
    tracked = json.loads(run(*args, "--review-rows"))
    assert measured.pop("usage")["instructions"] > 0
    review = tracked.pop("review")
    assert review["cellUses"] == 2 + 3*8192
    assert plain == measured == tracked and plain["root"]["payload"]["value"] == "4098"
    assert plain["rows"] == 8192 and plain["reads"] > 1
    assert json.loads(run(*args, "--review-rows"))["review"] == review
    assert json.loads(run(suite.exe, "--run-memory", "4KiB", *args[1:], "--review-rows")) == dict(plain, review=review)


def row_budget(suite):
    data = table(suite, "보관.csv", "가격,판매\n" + "A,A\nB,B\n"*32)
    source = table(suite, "보관.omni", """1 함수 시작
1-1 입력 열 종류:목록<글자>
1-2 출력 결과<목록<목록<글자>>,글자>
1-3 반환 성공([])

2 함수 갱신
2-1 입력 보관함 종류:목록<목록<글자>>
2-2 입력 이번행 종류:목록<글자>
2-3 출력 결과<목록<목록<글자>>,글자>
2-4 반환 성공(목록.추가(보관함,이번행))

3 함수 완료
3-1 입력 보관함 종류:목록<목록<글자>>
3-2 출력 결과<정수,글자>
3-3 반환 성공(목록.길이(보관함))
""")
    image = source.with_suffix(".obc")
    run(suite.exe, "build", source, image)
    tail = ["fold-rows", image, *CALLS, "--read-file", data]
    for flags in ([], ["--usage"], ["--review-rows"]):
        run(suite.exe, "--run-memory", "4KiB", *tail, *flags, error="--run-memory")
        out = run(suite.exe, "--run-memory", "64KiB", *tail, *flags)
        assert json.loads(out)["root"]["payload"]["value"] == "64"
    # The observer has its own bound. Never let it hide a failed review.
    limited = [suite.exe, "--build-memory", "20KiB", "--run-memory", "64KiB", *tail]
    assert json.loads(run(*limited))["rows"] == 64
    run(*limited, "--review-rows", error="검사 기록을 만들 준비 메모리")

    app = table(suite, "계산.omni", PROGRAM)
    before = digest(app), digest(data)
    cmd = [app, "extract", "갱신", "대상", "따로계산", *sample(data)]
    _, saved = suite.edit("누적 사본", *cmd, "--run-memory", "4KiB", "--usage")
    assert [r["result"]["root"]["payload"]["value"] for r in saved["results"]] == ["34", "34"]
    suite.edit("한도 부족", *cmd, "--run-memory", "1", error="변경 전 실행 한도 1")
    suite.edit("분리 후 부족", *cmd, "--run-memory", "1280", error="변경 후 실행 한도 1280")
    suite.edit("바뀐 한도", *cmd, "--run-memory", "8KiB", "--expect", saved["basis"], error="E_STALE")
    suite.edit("분리 비용", *cmd, "--run-memory", "4KiB", "--no-growth", error="E_GROWTH")

    class Altered(refactor.Project):
        def run(self, *parts, **kwargs):
            answer = super().run(*parts, **kwargs)
            if kwargs.get("review_limit") and "--review-rows" in parts:
                raw, (limit, peak) = answer
                return raw, (limit, peak-1)
            return answer

    reject(suite, Altered, [*cmd, "--run-memory", "4KiB"], "E_FOLD_RESULT")
    assert before == (digest(app), digest(data))


def row_locations(suite):
    data = table(suite, "위치.tsv", '가격\t메모\r\nA\t"비공개\n메모"\n')
    overflow = "4 함수 넘침\n4-1 출력 정수\n4-2 반환 10 * 1"+"0"*4095+"\n"
    marker = fixed_id("position/1/4-2")
    for expr, record in [("초기", 1), ("누계+1", 2), ("합계", None)]:
        body = PROGRAM.replace(f"성공({expr})", "성공(넘침())")+overflow
        src = table(suite, f"위치{expr}.omni", pin(body, "position", 1, True))
        image = src.with_suffix(".obc")
        run(suite.exe, "build", src, image)
        args = ["fold-rows", image, *CALLS, "--read-file", data, "--tsv", "--arg", "2"]
        for cmd, at in [(args, record), (["run", image, "넘침"], None)]:
            failure = subprocess.run([suite.exe, *cmd], capture_output=True, timeout=120)
            msg = failure.stderr.decode().strip()
            assert failure.returncode == 3 and not failure.stdout, msg
            assert "[4-2] E_RESOURCE" in msg and msg.endswith(f"[id={marker}]"), msg
            assert msg.count("[표의 ") == int(at is not None) and "비공개" not in msg, msg
            if at:
                assert f"[표의 {at}번째 기록]" in msg, msg
    print("표 처리 위치 · 머리글과 본문의 계산에만 기록 번호 표시, 마감과 일반 호출의 오류 위치·고정 ID 보존")


def widths(suite):
    image = suite.home/"너비.obc"
    run(suite.exe, "build", CLI.parent/"마지막행.omni", image)
    # An adaptive list used to succeed at 4700 bytes and fail at 4740.
    for width in (12, 1025, 4096):
        line = "x,"*(width-1)+"y\n"
        data = table(suite, f"{width}열.csv", line*10)
        args = ["fold-rows", image, *CALLS, "--read-file", data]
        expected = json.loads(run(suite.exe, *args))
        assert [x["value"] for x in expected["root"]["payload"]["payload"]["list"]] == line.strip().split(",")
        for limit in ([4700, 4740, 4980, 5020, 5060] if width == 12 else [8*1024**2]):
            peaks = []
            for flags in ([], ["--usage"], ["--review-rows"]):
                p = subprocess.run([suite.exe, "--run-memory", str(limit), "--memory-stats", *args, *flags],
                                   capture_output=True, timeout=30, check=True)
                report = json.loads(p.stdout)
                if flags:
                    report.pop("usage" if "--usage" in flags else "review")
                assert report == expected
                memory = json.loads(p.stderr)
                assert memory["runsStarted"] == 1 and memory["runPeakBytes"] <= memory["runLimitBytes"] == limit
                peaks.append(memory["runPeakBytes"])
            assert len(set(peaks)) == 1
    text = '한'*1500+'\r\n"끝'
    data = table(suite, "긴 칸.csv", '，머리\n첫\n"' + text.replace('"', '""') + '"')
    args = ["fold-rows", image, *CALLS, "--read-file", data, "--review-rows"]
    report = json.loads(run(suite.exe, "--run-memory", "64KiB", *args))
    assert report["root"]["payload"]["payload"]["list"][0]["value"] == text
    run(suite.exe, "--run-memory", "4KiB", *args, error="<표 기록>:3")
    run(suite.exe, "--run-memory", "64KiB", *args, "--row-bytes", 4096, error="E_ROWS_SIZE")


def linked(suite):
    work = suite.home/"여러 앱"
    shutil.copytree(SHOP, work)
    other = "표.omni"
    shutil.copyfile(work/"가게.lock", work/"표.lock")
    helper = "가격::차감(원가:초기,할인:1)"
    (work/other).write_bytes(PROGRAM.replace("성공(초기)", f"성공({helper})").encode())
    data = table(suite, "공유.csv", "가격\nA\nB\n")
    before = tree(work)
    args = [*suite.tool, work/"가게.omni", "extract", "가격::차감", "중간", "계산한값",
            "--workspace", work, "--app-rows-case", other, *CALLS, "csv", data, "10"]
    run(*args, "--app-case", other, "완료", "3", error="E_CASE")
    dest = suite.home/"연결 사본"
    saved = json.loads(run(*args, "--out", dest))
    assert saved["results"][0]["value"] == "[24, 6, 6]"
    assert saved["consumers"][other][0]["result"]["root"]["payload"]["value"] == "10"
    checked = json.loads(run(*args, "--run-memory", "16KiB"))
    pair = checked["consumers"][other]
    assert [r.get("runLimitBytes") for r in pair] == [None, 16384]
    assert pair[0]["result"] == pair[1]["result"] == saved["consumers"][other][0]["result"]
    assert tree(work) == before and tree(dest) == saved["after"]


def orders(suite):
    data = CLI.parent/"주문현황.csv"
    src = CLI.parent/"마지막행.omni"
    _, report = suite.edit("주문 사본", src, "extract", "완료", "반환", "결과만들기",
                           "--rows-case", *CALLS, "csv", data, "--usage")
    record, = report["results"]
    result = record["result"]
    assert record["inputSha256"] == digest(data) and record["callbacks"] == CALLS
    assert (result["rows"], result["columns"], result["review"]["cellUses"]) == (6, 4, 28)
    assert [s["value"] for s in result["root"]["payload"]["payload"]["list"]] == ["기본", "우유", "함", "재주문"]

    # The actual search package takes a list of records as its start
    # argument. All three probes read the same file and select the same column.
    pkg = suite.home/"주문 집계.ons"
    run(suite.exe, "pack", pkg, CLI.parent/"조건찾기.omni", CLI.parent/"표누적.omni")
    probes = []
    for word in ("차", "우유", "물"):
        probes.extend(["--rows-case", "집계시작", "집계누적", "집계완료",
                       "csv", data, f'[일치(열:"상품",내용:"{word}")]'])
    _, counts = suite.edit("주문 집계 사본", pkg, "extract", "집계완료", "반환", "계산결과", *probes)
    results = [r["result"] for r in counts["results"]]
    assert [r["root"]["payload"]["value"] for r in results] == ["3", "2", "1"]
    assert len({r["review"]["headerSha256"] for r in results}) == 1
    assert len({r["review"]["argumentsSha256"] for r in results}) == 3

    # The actual settlement program takes an optional multiplier, a group
    # and a filter. Keep exact amounts and distinguish zero from no orders.
    package = suite.home/"주문 합산.ons"
    run(suite.exe, "pack", package, *(CLI.parent/(key+".omni") for key in ("조건찾기", "표누적", "수읽기", "열합계")))
    probes = []
    for state in ("확정", "해당없음"):
        probes.extend(["--rows-case", "합산시작", "합산누적", "합산완료", "csv", CLI.parent/"주문금액.csv",
                       '"단가"', '있음("수량")', '있음("상품")', f'[일치(열:"상태",내용:"{state}")]', "64"])
    _, sums = suite.edit("정산 계산 사본", package, "extract", "합산완료", "반환", "결과만들기", *probes,
                         "--run-memory", "64KiB", "--usage")
    assert [r.get("runLimitBytes") for r in sums["results"]] == [None, 65536]*2
    for i, case in enumerate(sums["results"]):
        fields = case["result"]["root"]["payload"]["fields"]
        assert fields["읽은행"]["value"] == "6"
        if i < 2:
            assert fields["선택행"]["value"] == "5" and fields["총합"]["payload"]["value"] == "13/10"
            groups = [g["fields"] for g in fields["항목들"]["list"]]
            assert [(g["이름"]["value"], g["합계"]["value"]) for g in groups] == [
                ("차", "3/10"), ("우유", "1"), ("물", "0")]
        else:
            assert fields["선택행"]["value"] == "0" and fields["총합"]["tag"] == "none"
            assert fields["항목들"]["list"] == []


def main(exe):
    with TemporaryDirectory() as folder:
        suite = Suite(Path(folder), exe)
        counterexamples(suite)
        limits(suite)
        examples(suite)
        stream(suite)
        row_budget(suite)
        row_locations(suite)
        widths(suite)
        print("표 실행 한도 · 흐르는 행과 누적 보관, 넓은 표, 한도 역전·기록 비용·분리 후 중단 검사")
        linked(suite)
        orders(suite)
        print("표 구조 편집 · 최종 결과가 같은 오답 5건 거절, 연속 분리와 연결 앱, 표의 열·상태·세 단계 오류·판본 대조")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    main(parser.parse_args().exe.resolve(strict=True))
