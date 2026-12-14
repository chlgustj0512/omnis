"""Exercise statement extraction through the public tool, compiler and execution path."""
import argparse
from copy import deepcopy
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import DATA, ROOT, SHOP, Suite, digest, named, nodes, read, run, sub
from refactor import Block, Edit, Refusal

SAMPLE = DATA/"04-구간.omni"
OTHER = """1 묶음 항
1-1 칸 수 종류:정수

2 함수 주함수
2-1 출력 목록<항>
2-2 상수 표 값:[항(수:8),항(수:2)]
2-3 상수 확인 값:10
2-4 반환 표

3 함수 최근
3-1 입력 열 종류:목록<정수>
3-2 출력 정수
3-3 변수 셈 종류:정수 값:7
3-4 변수 직전 종류:정수 값:0
3-5 반복 방식:각각 모음:열 이름:수
3-5-1 바꾸기 대상:직전 값:셈
3-5-2 조건 값:수>0
3-5-2-1 참일때
3-5-2-1-1 바꾸기 대상:셈 값:수
3-5-2-2 거짓일때
3-6 반환 직전

4 함수 한계
4-1 입력 끝 종류:정수
4-2 출력 정수
4-3 변수 값 종류:정수 값:0
4-4 반복 방식:정해진횟수 횟수:5
4-4-1 바꾸기 대상:값 값:값 + 1
4-4-2 조건 값:값>=끝
4-4-2-1 참일때
4-4-2-1-1 중단
4-4-2-2 거짓일때
4-5 반환 값

5 함수 계산
5-1 입력 수 종류:정수
5-2 출력 결과<정수,글자>
5-3 조건 값:수<0
5-3-1 참일때
5-3-1-1 반환 실패("실패 이유")
5-3-2 거짓일때
5-4 반환 성공(수)

6 함수 확인
6-1 입력 수 종류:정수
6-2 출력 결과<정수,글자>
6-3 상수 결과값 값:전파(계산(수))
6-4 반환 성공(6)

7 함수 잔액
7-1 입력 수 종류:정수
7-2 출력 정수
7-3 변수 잔액값 종류:정수 값:수
7-4 바꾸기 대상:잔액값 값:잔액값 + 수
7-5 바꾸기 대상:잔액값 값:잔액값 - 1
7-6 반환 잔액값

8 함수 검사후
8-1 입력 수 종류:정수
8-2 출력 결과<정수,글자>
8-3 상수 이전 값:전파(계산(수))
8-4 조건 값:이전=0
8-4-1 참일때
8-4-1-1 반환 성공(77)
8-4-2 거짓일때
8-5 반환 성공(9)

9 함수 조회
9-1 입력 수 종류:정수
9-2 출력 선택<정수>
9-3 조건 값:수<0
9-3-1 참일때
9-3-1-1 반환 없음
9-3-2 거짓일때
9-4 반환 있음(수)

10 함수 끝나는반복
10-1 입력 수 종류:정수
10-2 출력 정수
10-3 반복 방식:계속
10-3-1 반환 수
"""


def expected(prices, limit):
    total, count = 1, 0
    for price in prices:
        if price < 0:
            return '실패("음수")'
        if price:
            total += price
            count += 1
            if total > limit:
                return f"성공({limit})"
    return f"성공({2*(total+count)})"


def probe(t, name, src, function, interval, mode, cases=(), helper="분리"):
    args = [arg for case in cases for arg in ("--case", function, *case)]
    dest, report = t.edit(name, src, "block", function, interval, helper, *args)
    change = report["change"]
    assert change["mode"] == mode and change["calls"] == 1
    return dest/src.name, change, [row["value"] for row in report["results"]]


def totals(t):
    # Four values, three positions, two limits. A late failure must be ignored
    # after an early return, even when an earlier iteration changed both locals.
    inputs = list(product(product((-1, 0, 1, 4), repeat=3), (2, 10)))
    cases = [(json.dumps(prices), str(limit)) for prices, limit in inputs]
    answers = [expected(prices, limit) for prices, limit in inputs]
    before = digest(SAMPLE)
    for title, interval, mode in [
        ("구간과 반복", "반복..추가", "branch"),
        ("마지막까지", "@loop..@last", "tail"),
        ("중간 반환", "2-6-5", "optional"),
        ("항목과 전파", "단가", "state"),
        ("두 대입", "2-6-3..2-6-4", "state"),
    ]:
        _, change, actual = probe(t, title, SAMPLE, "합계", interval, mode, cases)
        assert actual == answers, (title, actual)
        if mode == "branch":
            assert change["returns"] == 1 and change["propagates"]
            assert change["assigned"] == ["누적", "건수"] and change["published"] == ["추가"]
            assert change["captured"] == ["값들", "누적", "건수", "한도"]
            assert change["tailSuggestion"] == "반복..@last" and change["statements"] == 13
        elif mode == "tail":
            assert not change["outputs"] and not change["tailSuggestion"]
        elif interval == "단가":
            assert change["captured"] == ["항목"] and change["outputs"] == ["단가"]
    assert digest(SAMPLE) == before


def pinned(t):
    package = t.home/"고정.ons"
    run(t.exe, "pack", package, SAMPLE)
    doc = read(package)
    original = nodes(doc)
    fn = named(doc, "합계")
    loop, extra, final = sub(doc, fn)[-3:]
    span = loop["id"] + ".." + extra["id"]
    changed, info, _ = probe(t, "고정 ID", package, fn["id"], span, "branch")
    new = read(changed)
    idx = nodes(new)
    assert info["selected"] == [loop["id"], extra["id"]]
    assert original.keys() <= idx.keys() and new["packageId"] == doc["packageId"]
    assert named(new, "합계")["id"] == fn["id"] and idx[final["id"]] == final
    assert idx[loop["id"]]["children"] == loop["children"]
    assert idx[extra["id"]]["attributes"]["name"] == "추가"
    match = sub(new, named(new, "합계"))[-1]
    resume = sub(new, match)[-1]
    assert sub(new, resume)[-2:] == [idx[extra["id"]], final]
    assert [row["attributes"]["target"] for row in sub(new, resume)[:2]] == [
        row["id"] for row in sub(doc, fn)[3:5]]

    facts = {r["id"]: r["type"] for r in json.loads(run(t.exe, "locate", package, "--type"))["statements"]}
    for fault in ("write", "pack", "return", "skip", "call"):
        class Damaged(Block):
            def verify(self):
                # Valid-looking changes that a comparison on identical sample values could miss.
                rows = sub(self.edit.doc, self.nodes[self.resume])
                if fault == "write":
                    rows[1]["attributes"]["target"] = rows[0]["attributes"]["target"]
                if fault == "pack":
                    pairs = self.nodes[self.final[0]]["attributes"]["value"][3][3][2]
                    pairs[0][1], pairs[1][1] = pairs[1][1], pairs[0][1]
                if fault == "return":
                    self.nodes[self.returns[0]]["attributes"]["value"][3][3][2][0][1][3] = ["integer", "0"]
                if fault == "skip":
                    self.nodes[self.resume]["children"].pop()
                if fault == "call":
                    self.call[2][1][1] = self.call[2][2][1]
                super().verify()

        copy = deepcopy(doc)
        try:
            Damaged(Edit(copy, named(copy, "합계")), span, "분리", facts, None).apply()
        except Refusal as err:
            assert "E_INVERSE" in str(err)
            t.denied.append([fault, "E_INVERSE"])
        else:
            raise AssertionError(fault)


def contexts(t):
    src = t.home/"추가.omni"
    src.write_bytes(OTHER.encode())
    _, change, values = probe(t, "이전 반복", src, "최근", "조건", "state",
                              [("[2,0,3]",), ("[0,1]",), ("[1]",), ("[2,3,4]",)])
    assert values == ["2", "7", "7", "3"] and change["assigned"] == ["셈"]
    _, _, values = probe(t, "안쪽 중단", src, "한계", "반복", "state", [("3",), ("7",)])
    assert values == ["3", "5"]
    _, change, values = probe(t, "안에서 만든 변수", src, "잔액", "잔액값..7-4", "state",
                              [("0",), ("4",), ("-3",)])
    assert values == ["-1", "7", "-7"] and change["published"] == ["잔액값"]
    _, change, values = probe(t, "전파와 조기 반환", src, "검사후", "이전..조건", "optional",
                              [("-1",), ("0",), ("1",)])
    assert values == ['실패("실패 이유")', "성공(77)", "성공(9)"] and change["propagates"]
    _, _, values = probe(t, "없음 그대로 반환", src, "조회", "조건", "optional", [("-1",), ("3",)])
    assert values == ["없음", "있음(3)"]
    probe(t, "항상 끝나는 반복", src, "끝나는반복", "반복", "tail", [("1",)])
    probe(t, "밖에서 안 읽힘", src, "주함수", "확인", "statement")
    for fn, span, mode in [("확인", "결과값", "statement"), ("계산", "조건", "guard")]:
        _, _, values = probe(t, fn, src, fn, span, mode, [("-1",), ("6",)])
        assert values == ['실패("실패 이유")', "성공(6)"]

    for action, span in [("block", "표..확인"), ("extract", "표")]:
        out, _ = t.edit("묶음 목록 "+action, src, action, "주함수", span, "표준비")
        path = t.home/(action + ".ons")
        run(t.exe, "pack", path, out/src.name)
        doc = read(path)
        record = next(k for k, n in nodes(doc).items() if n["kind"] == "record")
        assert sub(doc, named(doc, "표준비"))[0]["attributes"]["type"] == ["list", ["record", record]]

    contact = ROOT/"examples/values/연락처.omni"
    calls = ["주함수", "등록예제", "미확인예제", "실패예제"]
    _, report = t.edit("경우 안의 값", contact, "block", "연락처표시", "1-3-1-1", "번호표시",
                       "--then", "block", "연락처표시", "@match", "상태표시",
                       *(x for name in calls for x in ("--case", name)))
    assert report["steps"][0]["change"]["captured"] == ["번호"]
    assert len({r["value"] for r in report["results"]}) == 4

    order = ROOT/"examples/data/주문보상.omni"
    _, guard, values = probe(t, "신청 전 검사", order, "신청", "4-6..4-8", "guard",
                             [("1", "2", "3", "4"), ("1", "2", "3", "1"), ("0", "2", "3", "4")])
    assert guard["published"] == ["나머지", "전송"] and guard["assigned"] == []
    assert values[0].startswith("성공(") and values[1:] == ['실패("E_ORDER")'] * 2

    for selector, error in [
        ("중단", "E_JUMP"), ("4-4-1..4-4-2", "E_JUMP"), ("4-4..4-4-1", "E_RANGE"),
        ("4-5..4-4", "E_RANGE"), ("2-4", "E_RANGE"), ("4-1", "E_RANGE"), ("..@last", "E_RANGE"),
    ]:
        t.edit("범위"+str(len(t.denied)), src, "block", "한계", selector, "계산기", error=error)
    for selector, error in [("단가..2-6-4", "E_JUMP"), ("조건", "2-6-2, 2-6-5"), ("미정", "E_MISSING")]:
        t.edit("선택"+str(len(t.denied)), SAMPLE, "block", "합계", selector, "계산기", error=error)
    t.edit("이미 있는 이름", SAMPLE, "block", "합계", "반복", "검사", error="E_NAME")
    t.edit("앞 단계 뒤의 번호", SAMPLE, "block", "합계", "단가", "준비",
           "--then", "block", "합계", "2-6-5", "완료", error="E_RANGE")
    t.edit("바뀐 판본", SAMPLE, "block", "합계", "단가", "준비", "--expect", "0"*64, error="E_STALE")
    t.edit("통신 포함", ROOT/"examples/tasks/저녁준비.omni", "block", "요리", "@first", "분리", error="E_EFFECT")


def workspace(t):
    # Same spelling and sample value in a second package. Check its identity directly.
    out = t.home/"가게사본"
    original = {p: digest(p) for p in DATA.rglob("*") if p.is_file()}
    args = [SHOP/"가게.omni", "block", "가격::차감", "중간..반환", "계산", "--lock", SHOP/"가게.lock",
            "--then", "bundle", "가격::차감", "할인쌍", "--then", "move", "가격", "별도", "--workspace", DATA,
            "--app-case", "정산/가게.omni", "차액", "23", "7"]
    before = json.loads(run(*t.tool, *args, "--show"))
    report = json.loads(run(*t.tool, *args, "--expect", before["basis"], "--out", out))
    assert [step["operation"] for step in report["steps"]] == ["block", "bundle", "move"]
    assert report["consumers"]["정산/가게.omni"][0]["value"] == "16"
    assert all(digest(p) == fingerprint for p, fingerprint in original.items())
    kept = nodes(read(SHOP/"나.ons"))
    new = nodes(read(out/"가게/나.ons"))
    assert all(new[k] == n for k, n in kept.items())
    assert all(k in new for k in report["steps"][0]["change"]["selected"])
    count = len(report["results"]) + sum(map(len, report["consumers"].values()))
    t.saved.append(["가게와 정산", count])
    t.probes += count


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    with TemporaryDirectory() as directory:
        t = Suite(Path(directory), parser.parse_args().exe.resolve())
        totals(t)
        pinned(t)
        contexts(t)
        workspace(t)
        print(f"문장 분리 검사 통과 · 저장 {len(t.saved)}건 · 실행 전후 {t.probes}쌍 · 거절 {len(t.denied)}건")
