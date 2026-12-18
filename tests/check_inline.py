"""End-to-end checks for call expansion, including wrong edits with equal results."""
import argparse
from copy import deepcopy
from itertools import permutations, product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unicodedata import normalize

from check_block import expected
from check_refactor import DATA, ROOT, SHOP, Refusal, Suite, digest, named, nodes, read, run, sub
from check_workspace import tree
from refactor_inline import Inline
from refactor_ops import Edit, descend


def values(report):
    return [row["value"] for row in report["results"]]


def pack(t, src, filename):
    path = t.home/filename
    run(t.exe, "pack", path, src)
    return path


def selective(t):
    source = DATA/"07-합치기.omni"
    prior = digest(source)
    found = json.loads(run(*t.tool, source, "explore", "할인액", "--callers"))
    assert found["incoming"] == [dict(caller="주문", position=f"2-{i}", calls=1) for i in (3, 4)]
    base = [source, "inline", "할인액", "주문"]
    cases = ["--case", "주함수", "--case", "주문", 0, "--case", "주문", -3,
             "--case", "할인액", 10, 5]
    preview = json.loads(run(*t.tool, *base, normalize("NFD", "합계"), *cases, "--show"))
    dest, r = t.edit("선택", *base, "합계", *cases, "--expect", preview["basis"])
    assert digest(source) == prior and values(r) == ["32", "2", "-7", "40"]
    assert r["change"]["calls"] == r["change"]["remaining"] == r["change"]["bindings"] == 1
    assert '상수 "합계1"' in preview["views"][source.name]["source"]
    doc = read(pack(t, dest/source.name, "선택.ons"))
    body = sub(doc, named(doc, "주문"))
    original = named(doc, "할인액")
    assert body[-2]["attributes"]["value"][:2] == ["call", original["id"]]
    saved, computed, result = body[2:5]
    assert saved["attributes"]["value"][1] == "+"
    saved_ref = ["ref", saved["id"]]
    assert computed["attributes"]["value"] == ["binary", "*", saved_ref, ["integer", "3"]]
    assert result["attributes"]["value"] == ["binary", "-", ["ref", computed["id"]], saved_ref]
    assert len({s["attributes"].get("name") for s in (saved, computed, result)}) == 3
    _, r = t.edit("번호 선택", *base, found["incoming"][0]["position"], "--seen", found["seen"], *cases)
    assert r["change"]["remaining"] == 1 and values(r) == values(preview)
    _, r = t.edit("순차 합치기", source, "inline", "할인액", "@all", "--then", "inline", "주문", "주함수", *cases)
    assert [s["change"]["calls"] for s in r["steps"]] == [2, 1] and values(r) == values(preview)
    t.edit("다른 위치", *base, "추가금", *cases, "--expect", preview["basis"], error="E_STALE")
    t.edit("다른 함수의 문장", *base, "1-4", error="E_RANGE")
    t.edit("없는 호출", source, "inline", "할인액", "주함수", error="E_CALL")
    t.edit("전체와 부분", source, "inline", "할인액", "@all", "반환", error="E_SCOPE")
    t.edit("외부 함수", *base, "--remove-helper", error="E_ENTRY")
    t.edit("흔들린 번호", *base, "합계", "--then", "inline", "할인액", "주문", "2-4", error="E_RANGE")
    t.edit("제거 대상 없음", source, "extract", "주문", "합계", "기초", "--remove-helper",
           error="--remove-helper")


def argument_order(t):
    src = t.home/"순서.omni"
    lines = """1 함수 두배
1-1 입력 수 종류:정수
1-2 입력 생략 종류:정수
1-3 출력 정수
1-4 반환 수 + 수

2 함수 거절
2-1 입력 이유 종류:글자
2-2 출력 결과<정수,글자>
2-3 반환 실패(이유)

3 함수 주함수
3-1 출력 결과<정수,글자>
3-2 반환 성공(전파(거절("먼저")) + 두배(생략:전파(거절("생략")),수:전파(거절("수"))))

4 함수 버린값
4-1 출력 결과<정수,글자>
4-2 반환 성공(두배(수:1,생략:전파(거절("사용 안 함"))))

5 함수 여러곳
5-1 출력 목록<정수>
5-2 반환 [두배(생략:5,수:1 + 2),두배(수:두배(수:3,생략:4),생략:10 - 1)]

6 함수 미사용
6-1 출력 정수
6-2 호출 두배(수:2,생략:1)
6-3 반환 5
""".splitlines()
    probes = ["--case", "주함수", "--case", "버린값", "--case", "여러곳", "--case", "미사용"]
    results = ['실패("먼저")', '실패("사용 안 함")', "[6, 12]", "5"]
    for i, order in enumerate(permutations(("수", "생략")), 7):
        args = ",".join(f'{k}:전파(거절("{k}"))' for k in order)
        lines.extend([f"{i} 함수 사례{i}", f"{i}-1 출력 결과<정수,글자>", f"{i}-2 반환 성공(두배({args}))"])
        probes.extend(["--case", f"사례{i}"])
        results.append(f'실패("{order[0]}")')
    src.write_bytes(("\n".join(lines)+"\n").encode())
    package = pack(t, src, "순서.ons")
    old = read(package)
    dest, r = t.edit("계산 순서와 횟수", package, "inline", "두배", "@all", *probes)
    assert values(r) == results and r["change"]["calls"] == 8
    assert not r["change"]["remaining"] and r["change"]["retainedEntry"]
    doc = read(dest/package.name)
    assert nodes(old).keys() <= nodes(doc).keys()
    key = named(old, "두배")
    for node in descend(nodes(old), key):
        assert nodes(doc)[node["id"]] == node
    first = sub(doc, named(doc, "주함수"))
    assert [x["attributes"]["value"][1][2][0][1][1] for x in first[1:-1]] == ["먼저", "생략", "수"]
    for n in (2, 3):
        saved = sub(doc, named(doc, f"사례{n+5}"))[1:-1]
        assert len(saved) == 2 and saved[0]["id"] != saved[1]["id"]


def tail(t):
    src = t.home/"꼬리.omni"
    shared = (DATA/"04-구간.omni").read_text("utf8").split("3 함수 주함수")[0]
    src.write_bytes((shared + """3 함수 주함수
3-1 입력 가격들 종류:목록<정수>
3-2 입력 끝값 종류:정수
3-3 출력 결과<정수,글자>
3-4 상수 누적 값:끝값
3-5 반환 합계(한도:누적,값들:가격들)
""").encode())
    probes, results = [], []
    for items, limit in product(product((-1, 0, 2, 8), repeat=3), (3, 20)):
        probes.extend(["--case", "주함수", json.dumps(items), limit])
        results.append(expected(items, limit))
    base = pack(t, src, "꼬리.ons")
    old = read(base)
    dest, r = t.edit("꼬리 반환", base, "inline", "합계", "주함수", *probes)
    assert r["change"]["tails"] == 1 and values(r) == results
    doc = read(dest/base.name)
    body = list(descend(nodes(doc), named(doc, "주함수")))
    ids = {n["id"] for n in body}
    assert all(n["attributes"]["target"] in ids for n in body if n["kind"] in ("set", "continue"))
    assert sub(doc, named(doc, "주함수"))[-1]["id"] == sub(old, named(old, "주함수"))[-1]["id"]
    assert sum(1 for n in body if n["kind"] == "return") == 2
    t.edit("반환 경계", base, "inline", "검사", "합계", "--case", "주함수", "[1]", 3, error="E_RETURN")


def guarded(t):
    src = t.home/"조건.omni"
    src.write_bytes("""1 함수 양수
1-1 입력 수 종류:정수
1-2 출력 판정
1-3 반환 수 > 0

2 함수 판정값
2-1 입력 수 종류:정수
2-2 출력 판정
2-3 상수 원본 값:수
2-4 반환 원본 > 0

3 함수 주함수
3-1 출력 판정
3-2 반환 거짓 그리고 양수(2)

4 함수 건너뜀
4-1 출력 판정
4-2 반환 참 또는 판정값(1)

5 함수 반복문
5-1 출력 정수
5-2 변수 값 종류:정수 값:4
5-3 반복 방식:동안 조건값:양수(값)
5-3-1 바꾸기 대상:값 값:값 - 1
5-4 반환 값

6 함수 다시검사
6-1 출력 정수
6-2 변수 값 종류:정수 값:3
6-3 반복 방식:동안 조건값:판정값(값)
6-3-1 바꾸기 대상:값 값:값 - 1
6-4 반환 값

7 함수 짝
7-1 입력 수 종류:정수
7-2 출력 판정
7-3 조건 값:수 > 0
7-3-1 참일때
7-3-1-1 반환 홀(수 - 1)
7-3-2 거짓일때
7-3-2-1 반환 참

8 함수 홀
8-1 입력 수 종류:정수
8-2 출력 판정
8-3 조건 값:수 > 0
8-3-1 참일때
8-3-1-1 반환 짝(수 - 1)
8-3-2 거짓일때
8-3-2-1 반환 거짓
""".encode())
    _, r = t.edit("조건 유지", src, "inline", "양수", "@all", "--case", "반복문", "--case", "주함수")
    assert r["change"]["calls"] == 2 and r["change"]["bindings"] == 0
    assert values(r)[0] == "0"
    t.edit("건너뛸 수 있음", src, "inline", "판정값", "건너뜀", error="E_ORDER")
    t.edit("다시 계산 필요", src, "inline", "판정값", "다시검사", error="E_ORDER")
    t.edit("상호 재귀", src, "inline", "짝", "홀", error="E_RECURSIVE")
    tasks = ROOT/"examples/tasks/저녁준비.omni"
    t.edit("동시 작업", tasks, "inline", "요리", "@all", error="E_EFFECT")
    t.edit("작업 시작 경계", tasks, "inline", "삶기", "주함수", "--case", "삶기", 3, error="E_EFFECT")


def linked(t):
    base = tree(DATA)
    app, other = SHOP/"가게.omni", "정산/가게.omni"
    scope = ["--workspace", DATA, "--app-case", other, "주함수", "--app-case", other, "차액", 3, 7]
    view = json.loads(run(*t.tool, app, "explore", "가격::차감", "--callers", "--workspace", DATA))
    assert len(view["incoming"]) == 1
    assert view["incoming"][0]["caller"] == "정산" and view["incoming"][0]["calls"] == 2
    args = [app, "inline", "가격::차감", "정산", *scope]
    dest = t.home/"두 앱"
    report = json.loads(run(*t.tool, *args, "--out", dest))
    assert values(report) == ["[24, 6, 6]"] and report["change"]["calls"] == 2
    assert [v["value"] for v in report["consumers"][other]] == ["7", "-4"]
    assert set(report["changed"]) == {"가게/가.ons", "가게/가게.lock", "정산/가게.lock"}
    assert tree(dest) == report["after"] and digest(dest/"가게/나.ons") == base["가게/나.ons"]
    t.edit("공개 함수 유지", *args, "--remove-helper", error="E_ENTRY")
    seq = [app, "extract", "가격::차감", "중간", "기초", "--then", "inline", "가격::기초", "차감", *scope]
    preview = json.loads(run(*t.tool, *seq, "--remove-helper", "--show"))
    t.edit("제거 요청 취소", *seq, "--expect", preview["basis"], error="E_STALE")
    copy = t.home/"원상 복귀"
    r = json.loads(run(*t.tool, *seq, "--remove-helper", "--expect", preview["basis"], "--out", copy))
    assert r["before"] == r["after"] == tree(copy) and not r["changed"]
    assert r["steps"][1]["change"]["retainedEntry"] is False
    assert len(r["steps"][1]["change"]["removedIds"]) == r["steps"][0]["change"]["addedIds"]
    t.edit("다른 호출 남음", app, "signature", "가격::차감", "비용", "--order", "할인", "원가",
           "--then", "inline", "가격::비용", "정산", "--remove-helper", *scope, error="E_CALL")
    full = [app, "block", "가격::차감", "중간..반환", "전체기초",
            "--then", "inline", "가격::전체기초", "차감", "--remove-helper", *scope]
    copy = t.home/"문장 원상 복귀"
    r = json.loads(run(*t.tool, *full, "--out", copy))
    assert r["before"] == r["after"] == tree(copy)
    assert set(r["steps"][1]["change"]["reusedIds"]) == set(r["steps"][0]["change"]["selected"])
    assert tree(DATA) == base


def move_body(t):
    src = t.home/"비공개.omni"
    src.write_bytes("""1 함수 더하기 모듈:산술 범위:패키지
1-1 입력 열 종류:목록<정수>
1-2 출력 정수
1-3 변수 누적 종류:정수 값:0
1-4 반복 방식:각각 모음:열 이름:값
1-4-1 조건 값:값<0
1-4-1-1 참일때
1-4-1-1-1 중단
1-4-1-2 거짓일때
1-4-2 바꾸기 대상:누적 값:누적 + 값
1-5 반환 누적

2 함수 정산 모듈:산술 범위:공개
2-1 입력 열 종류:목록<정수>
2-2 출력 정수
2-3 반환 더하기(열)
""".encode())
    package = pack(t, src, "산술.ons")
    app, lock = t.home/"집계.omni", t.home/"집계.lock"
    app.write_bytes("1 함수 주함수\n1-1 출력 정수\n1-2 반환 금액::정산([2,3,-1,20])\n".encode())
    run(t.exe, "lock", lock, package, "산술", "금액")
    old = read(package)
    before = sub(old, named(old, "더하기"))
    body_ids = {n["id"] for statement in before[2:-1] for n in descend(nodes(old), statement)}
    removal = [app, "inline", "금액::더하기", "정산", "--remove-helper", "--lock", lock, "--library", package]
    assert run(t.exe, "run", package, "산술::더하기", "--arg", "[2,3,-1,20]") == "5"
    preview = run(*(word for word in t.tool if word != "--json"), *removal)
    assert "패키지를 단독 실행" in preview and "산술::더하기" in preview
    dest, r = t.edit("내부 함수의 본문 이전", *removal)
    assert r["change"]["entryContract"]["status"] == "positional"
    run(t.exe, "run", dest/package.name, "산술::더하기", "--arg", "[2,3,-1,20]", error="E_NAME")
    assert set(r["change"]["reusedIds"]) == body_ids and values(r) == ["5"]
    new = read(dest/package.name)
    assert nodes(old).keys() - nodes(new).keys() == set(r["change"]["removedIds"])
    assert sub(new, named(new, "정산"))[-1]["id"] == sub(old, named(old, "정산"))[-1]["id"]
    # The collection now comes from the caller. Local writes and jumps keep their old targets.
    prior = {k: deepcopy(nodes(old)[k]) for k in body_ids}
    loop = prior[before[3]["id"]]
    assert loop["attributes"]["items"] == ["ref", before[0]["id"]]
    loop["attributes"]["items"] = ["ref", sub(old, named(old, "정산"))[0]["id"]]
    assert prior == {k: nodes(new)[k] for k in body_ids}


def same_result(t):
    src = t.home/"동일.omni"
    src.write_bytes("""1 함수 차감 모듈:계산 범위:패키지
1-1 입력 기준 종류:정수
1-2 출력 정수
1-3 반환 기준 - 1

2 함수 정산 모듈:판매 범위:공개
2-1 출력 정수
2-2 반환 계산::차감(9)

3 함수 정산 모듈:계산 범위:공개
3-1 출력 정수
3-2 반환 차감(9)
""".encode())
    package = pack(t, src, "동일.ons")
    app, lock = t.home/"같은결과.omni", t.home/"같은결과.lock"
    app.write_bytes("1 함수 주함수\n1-1 출력 정수\n1-2 반환 매출::정산() + 단가::정산()\n".encode())
    run(t.exe, "lock", lock, package, "계산", "단가", package, "판매", "매출")
    scope = ["--lock", lock, "--library", package]
    view = json.loads(run(*t.tool, app, "explore", "단가::차감", "--callers", *scope))
    assert {row["caller"] for row in view["incoming"]} == {"정산", "판매::정산"}
    target = next(row for row in view["incoming"] if row["caller"] == "판매::정산")
    dest, r = t.edit("동명 호출 구별", app, "inline", "단가::차감", target["caller"], target["position"],
                     "--seen", view["seen"], *scope)
    old, new = read(package), read(dest/package.name)
    assert values(r) == ["16"] and r["change"]["remaining"] == 1
    fn, = (n for n in old["nodes"] if n["kind"] == "function" and n["attributes"]["module"] == "판매")
    selected = sub(old, fn)[-1]["id"]
    assert {k for k, v in nodes(new).items() if nodes(old)[k] != v} == {selected}
    assert nodes(new)[selected]["attributes"]["value"] == ["binary", "-", ["integer", "9"], ["integer", "1"]]


def scale(t):
    src = t.home/"전부.omni"
    lines = ["1 함수 차이", "1-1 입력 앞 종류:정수", "1-2 입력 뒤 종류:정수",
             "1-3 출력 정수", "1-4 반환 앞 - 뒤"]
    args = []
    for i in range(2, 98):
        lines.extend([f"{i} 함수 계산{i}", f"{i}-1 출력 정수",
                      f"{i}-2 반환 차이(뒤:{i},앞:차이(앞:100,뒤:{i}))"])
        args.extend(["--case", f"계산{i}"])
    src.write_bytes(("\n".join(lines)+"\n").encode())
    package = pack(t, src, "전부.ons")
    old = read(package)
    dest, r = t.edit("여러 함수", package, "inline", "차이", "@all", *args)
    assert values(r) == [str(100-2*i) for i in range(2, 98)]
    assert r["change"]["calls"] == 192 and len(r["change"]["callers"]) == 96
    assert r["change"]["callers"] == sorted(f"계산{i}" for i in range(2, 98))
    doc = read(dest/package.name)
    assert nodes(old).keys() <= nodes(doc).keys()
    for i in range(2, 98):
        fn = named(doc, f"계산{i}")
        _, temp, result = sub(doc, fn)
        assert result["id"] == sub(old, named(old, f"계산{i}"))[-1]["id"]
        assert temp["attributes"]["name"] == "앞"  # No numbering from unrelated functions.
        assert temp["attributes"]["value"] == ["binary", "-", ["integer", "100"], ["integer", str(i)]]
        assert result["attributes"]["value"] == ["binary", "-", ["ref", temp["id"]], ["integer", str(i)]]


def mutations(t):
    # Change only one piece after expansion, before the structural verifier runs.
    src = read(pack(t, DATA/"07-합치기.omni", "변조.ons"))

    class Broken(Inline):
        def verify(self):
            step = self.steps[0]
            call = self.nodes[step.site]
            if fault == "operand":
                # The default entry passes price 10. All three altered expressions still give 22.
                call["attributes"]["value"][3] = ["integer", "11"]
            elif fault == "binding":
                self.nodes[step.bindings[0]]["attributes"]["value"] = ["integer", "11"]
            elif fault == "body":
                self.nodes[next(iter(step.ids.values()))]["attributes"]["value"] = ["integer", "33"]
            else:
                group = self.nodes[step.parent]["children"]
                group[2], group[3] = group[3], group[2]
            super().verify()

    for fault in ("operand", "binding", "body", "order"):
        doc = deepcopy(src)
        try:
            Broken(Edit(doc, named(doc, "할인액"))).apply("주문", "합계")
        except Refusal as e:
            assert "E_INVERSE" in str(e)
        else:
            raise AssertionError(fault)


def main():
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    with TemporaryDirectory(prefix="함수 합치기 ") as home:
        t = Suite(Path(home), parser.parse_args().exe.absolute())
        selective(t)
        argument_order(t)
        tail(t)
        guarded(t)
        linked(t)
        move_body(t)
        same_result(t)
        scale(t)
        mutations(t)
        print(f"함수 합치기 통과 · 개별 실행 전후 {t.probes}쌍 · 함수 97개 중첩 호출 192곳 포함 · 두 앱 3쌍과 원본 복원 · "
              f"거절 {len(t.denied)}건 · 변조 4건 차단")


if __name__ == "__main__":
    main()
