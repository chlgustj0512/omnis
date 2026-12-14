"""Changing implementation inputs must preserve callers, old entry IDs and failure order."""
import argparse
from itertools import permutations
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unicodedata import normalize

from check_refactor import DATA, ROOT, SHOP, Suite, Refusal, digest, named, nodes, read, refactor, run, sub
from check_workspace import tree


def example(t):
    source = DATA/"06-입력정리.omni"
    before = digest(source)
    view = json.loads(run(*t.tool, source, "explore", "결제액", "--choices"))
    assert view["unusedInputs"] == ["주문번호"]
    base = [source, "signature", "결제액", "금액계산", "--seen", view["seen"],
            "--case", "주함수", "--case", "주문", 0, "--case", "주문", 7, "--case", "결제액", 43, 257, 12]
    args = [*base, "--drop", "주문번호", "--order", normalize("NFD", "할인"), "원가"]
    preview = json.loads(run(*t.tool, *args, "--show"))
    assert '함수 "금액계산"' in preview["views"][source.name]["source"]
    dest, r = t.edit("입력 정리", *args, "--expect", preview["basis"])
    assert r["basis"] == preview["basis"] and digest(source) == before
    assert [v["value"] for v in r["results"]] == ["75", '실패("주문번호 오류")', "성공(80)", "31"]
    change = r["change"]
    assert change["inputs"] == ["원가", "주문번호", "할인"] and change["order"] == ["할인", "원가"]
    assert change["calls"] == 2 and len(set(change["sites"])) == 1
    assert len(change["forwardedSites"]) == 1 and change["callers"] == ["주함수"]
    assert change["forwardedCallers"] == ["주문"]
    assert run(t.exe, "run", dest/source.name) == "75"
    t.edit("순서 변경 후 저장", *base, "--drop", "주문번호", "--order", "원가", "할인",
           "--expect", preview["basis"], error="E_STALE")
    t.edit("제외 변경 후 저장", *base, "--order", "할인", "원가", "주문번호",
           "--expect", preview["basis"], error="E_STALE")
    for title, flag, names, error in [
            ("오타", "--order", ["금액", "할인", "원가"], "E_SIGNATURE"),
            ("누락", "--order", ["원가", "할인"], "E_SIGNATURE"),
            ("중복", "--order", ["할인", "원가", "원가"], "E_SIGNATURE"),
            ("같은 구성", "--order", ["원가", "주문번호", "할인"], "E_SIGNATURE"),
            ("예외", "--drop", ["운송료"], "E_SIGNATURE"),
            ("중복 제외", "--drop", ["주문번호", "주문번호"], "E_SIGNATURE"),
            ("사용 중", "--drop", ["원가"], "E_USED"),
            ("두 요청 충돌", "--drop", ["주문번호", "--order", "주문번호", "할인", "원가"], "E_SIGNATURE")]:
        t.edit(title, *base, flag, *names, error=error)
    t.edit("작업 누락", *base, error="--order")
    t.edit("두 대상", *args, "--then", "signature", "주문", "다른주문", error="--order")
    t.edit("잘못된 단계", source, "bundle", "결제액", "정산", "--drop", "주문번호", error="--drop")
    t.edit("같은 이름", source, "signature", "결제액", "주문", "--drop", "주문번호", error="E_NAME")


def orders(t):
    names = ["원가", "배송", "할인", "번호"]
    lines = ["1 함수 계산", *(f"1-{i} 입력 {n} 종류:정수" for i, n in enumerate(names, 1)),
             "1-5 출력 정수", "1-6 반환 원가 * 10 + 할인"]
    cases = ["--case", "계산", 9, 2, 8, 3]
    expected = ["98"]
    for i, keys in enumerate(permutations(names), 2):
        values = {name: j for j, name in enumerate(keys, 1)}
        pairs = ",".join(f"{name}:{v}" for name, v in values.items())
        lines.extend([f"{i} 함수 사례{i}", f"{i}-1 출력 정수", f"{i}-2 반환 계산({pairs})"])
        cases.extend(["--case", f"사례{i}"])
        expected.append(str(values["원가"] * 10 + values["할인"]))
    source = t.home/"여러순서.omni"
    source.write_bytes(("\n".join(lines)+"\n").encode())
    package = source.with_suffix(".ons")
    run(t.exe, "pack", package, source)
    initial = read(package)
    dest, r = t.edit("순서 대조", package, "signature", "계산", "두자리",
                     "--drop", "번호", "배송", "--order", "할인", "원가", *cases)
    assert r["change"]["calls"] == 24 and not r["change"]["forwardedSites"]
    assert [v["value"] for v in r["results"]] == expected
    doc = read(dest/package.name)
    entry, core = named(doc, "계산"), named(doc, "두자리")
    assert doc["packageId"] == initial["packageId"] and nodes(initial).keys() <= nodes(doc).keys()
    prior = named(initial, "계산")
    assert entry["id"] == prior["id"] and sub(doc, entry)[:5] == sub(initial, prior)[:5]
    assert sub(doc, core)[-1]["id"] == sub(initial, prior)[-1]["id"]
    inputs = sub(doc, core)[:2]
    assert [n["attributes"]["name"] for n in inputs] == ["할인", "원가"]
    for i, keys in enumerate(permutations(names), 2):
        call = sub(doc, named(doc, f"사례{i}"))[-1]["attributes"]["value"]
        assert call[:2] == ["call", core["id"]]
        assert [(nodes(doc)[k]["attributes"]["name"], int(v[1])) for k, v in call[2]] == [
            (n, j) for j, n in enumerate(keys, 1) if n in ("원가", "할인")]

    # The dropped literal never reaches the new function. An unauthorized
    # change to that value must still fail the structural comparison.
    edit = refactor.Edit(initial, prior)
    call = sub(initial, named(initial, "사례2"))[-1]["attributes"]["value"]
    call[2][1][1] = ["integer", "100"]
    try:
        edit.signature("바뀐값", drop=["배송"])
    except Refusal as err:
        assert "E_INVERSE" in str(err)
    else:
        raise AssertionError("tampered discarded argument passed")


def failures(t):
    src = t.home/"계산순서.omni"
    src.write_bytes("""1 함수 차감
1-1 입력 원가 종류:정수
1-2 입력 번호 종류:정수
1-3 입력 할인 종류:정수
1-4 출력 정수
1-5 반환 원가 - 할인

2 함수 거절
2-1 입력 이유 종류:글자
2-2 출력 결과<정수,글자>
2-3 반환 실패(이유)

3 함수 주함수
3-1 출력 결과<정수,글자>
3-2 반환 성공(차감(원가:전파(거절("가격")),할인:전파(거절("할인")),번호:0))

4 함수 먼저
4-1 출력 결과<정수,글자>
4-2 반환 성공(차감(번호:전파(거절("번호")),할인:전파(거절("할인")),원가:1))

5 함수 참조
5-1 입력 값 종류:정수
5-2 출력 정수
5-3 반환 차감(번호:값,할인:2,원가:5)

6 함수 상수값
6-1 입력 번호 종류:정수
6-2 출력 정수
6-3 반환 11

7 함수 검사
7-1 출력 정수
7-2 반환 상수값(차감(원가:7,번호:3,할인:1)) + 상수값(9)
""".encode())
    cases = ["--case", "주함수", "--case", "먼저", "--case", "참조", 9, "--case", "검사"]
    _, r = t.edit("실패 순서", src, "signature", "차감", "비용", "--order", "할인", "원가",
                  "--drop", "번호", *cases)
    assert [v["value"] for v in r["results"]] == ['실패("가격")', '실패("번호")', "3", "22"]
    assert r["change"]["calls"] == 3 and len(r["change"]["forwardedSites"]) == 1
    _, r = t.edit("모두 제외", src, "signature", "상수값", "고정액", "--drop", "번호", *cases)
    assert not r["change"]["order"] and r["change"]["calls"] == 1
    assert len(r["change"]["forwardedSites"]) == 1
    assert r["change"]["callers"] == r["change"]["forwardedCallers"] == ["검사"]


def mixed(t):
    src = t.home/"세종류.omni"
    src.write_bytes("""1 함수 꺼내기
1-1 입력 번호 종류:정수
1-2 입력 표시 종류:판정
1-3 입력 항목 종류:글자
1-4 출력 정수
1-5 반환 번호

2 함수 주함수
2-1 출력 정수
2-2 반환 꺼내기(표시:참,항목:"번호",번호:45)
""".encode())
    base = [src, "signature", "꺼내기", "번호조회"]
    _, r = t.edit("하나만 유지", *base, "--drop", "항목", "표시")
    assert r["change"]["order"] == ["번호"] and r["change"]["calls"] == 1
    assert r["results"][0]["value"] == "45"
    t.edit("제외만 변경", *base, "--drop", "표시", "--expect", r["basis"], error="E_STALE")
    dest, r = t.edit("다른 종류", *base, "--order", "항목", "번호", "표시")
    path = t.home/"세종류.ons"
    run(t.exe, "pack", path, dest/src.name)
    doc = read(path)
    assert [n["attributes"]["type"] for n in sub(doc, named(doc, "번호조회"))[:3]] == [
        "text", "integer", "boolean"]
    assert r["results"][0]["value"] == "45"


def recursive(t):
    src = t.home/"합산.omni"
    src.write_bytes("""1 함수 누적
1-1 입력 차례 종류:정수
1-2 입력 합 종류:정수
1-3 입력 기록 종류:정수
1-4 입력 보정 종류:정수
1-5 출력 정수
1-6 조건 값:차례 > 0
1-6-1 참일때
1-6-1-1 반환 누적(차례:차례 - 1,기록:차례,합:합 + 차례 + 보정,보정:0)
1-6-2 거짓일때
1-6-2-1 반환 합

2 함수 주함수
2-1 출력 정수
2-2 반환 누적(합:8,차례:0,기록:1,보정:3)
""".encode())
    base = [src, "signature", "누적", "누적계산"]
    t.edit("예시에서 실행하지 않는 분기", *base, "--drop", "보정", error="E_USED")
    dest, r = t.edit("재귀", *base, "--order", "합", "차례", "보정", "--drop", "기록",
                     "--case", "주함수", "--case", "누적", 6, 5, 1, 4)
    assert [v["value"] for v in r["results"]] == ["8", "30"]
    assert r["change"]["calls"] == 2 and set(r["change"]["callers"]) == {"누적", "주함수"}
    assert run(t.exe, "run", dest/src.name) == "8"


def linked(t):
    before = tree(DATA)
    app = "정산/가게.omni"
    args = [SHOP/"가게.omni", "extract", "가격::차감", "중간", "기초",
            "--then", "signature", "가격::차감", "비용", "--order", "할인", "원가",
            "--then", "move", "가격", "별도", "--workspace", DATA,
            "--app-case", app, "주함수", "--app-case", app, "차액", 3, 7]
    preview = json.loads(run(*t.tool, *args))
    dest = t.home/"두 앱"
    r = json.loads(run(*t.tool, *args, "--expect", preview["basis"], "--out", dest))
    assert tree(DATA) == before and tree(dest) == r["after"]
    assert [s["operation"] for s in r["steps"]] == ["extract", "signature", "move"]
    assert r["steps"][1]["change"]["calls"] == 2
    assert [v["value"] for v in r["results"]] == ["[24, 6, 6]"]
    assert [v["value"] for v in r["consumers"][app]] == ["7", "-4"]
    assert set(r["changed"]) == {"가게/가.ons", "가게/나.ons", "가게/가게.lock", "정산/가게.lock"}
    changed = read(dest/"가게/나.ons")
    other = read(SHOP/"나.ons")
    assert all(nodes(changed)[k] == v for k, v in nodes(other).items())
    prior = named(read(SHOP/"가.ons"), "차감")
    assert nodes(changed)[prior["id"]]["attributes"] == prior["attributes"]
    assert named(changed, "비용")["attributes"]["visibility"] == "package"
    t.edit("둘째 단계 실패", DATA/"06-입력정리.omni", "extract", "결제액", "반환", "기초",
           "--then", "signature", "결제액", "비용", "--drop", "원가", error="E_USED")


def main():
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    with TemporaryDirectory(prefix="입력 정리 ") as tmp:
        suite = Suite(Path(tmp), parser.parse_args().exe.absolute())
        example(suite)
        orders(suite)
        failures(suite)
        mixed(suite)
        recursive(suite)
        linked(suite)
        print(f"매개변수 변경 통과 · 단독 실행 전후 {suite.probes}쌍 · 두 앱 3쌍 · "
              f"거절 {len(suite.denied)}건 · 제외할 인자 변조 1건 차단")


if __name__ == "__main__":
    main()
