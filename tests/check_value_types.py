"""Exercise nominal type changes through the public CLI, the compiler and an ID oracle."""
import argparse
from copy import deepcopy
from itertools import permutations, product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unicodedata import normalize

from check_refactor import DATA, ROOT, SHOP, Refusal, Suite, digest, named, nodes, read, run, sub
from check_workspace import tree
from refactor_ops import Edit, serialize
from refactor_value import Value, analyze


def values(report):
    return [r["value"] for r in report["results"]]


def pack(t, source):
    dest = t.home/(source.stem+".ons")
    run(t.exe, "pack", dest, source)
    return dest


def shape(doc, name):
    n, = (n for n in doc["nodes"] if n["kind"] == "record" and n["attributes"]["name"] == name)
    return n


def swapped(doc):
    doc = deepcopy(doc)
    statement = sub(doc, named(doc, "견적"))[-1]
    args = statement["attributes"]["value"][2][0][2]
    args[0][1], args[1][1] = args[1][1], args[0][1]
    return serialize(doc)


def billing(t):
    base = pack(t, DATA/"08-값의종류.omni")
    raw, old = digest(base), read(base)
    query = json.loads(run(*t.tool, base, "explore", "주문", "--member", "단가"))
    member = query["member"]
    assert member["reads"] == 3 and member["assignments"] == member["copies"] == 1
    assert member["directStatements"] == 3 and member["functions"] == ["견적"]
    steps = [base, "value", "주문", "단가=원화", "수량=개수값", "메모=비고",
             "--then", "value", "청구", "단가=@원화", "수량=@개수값", "--seen", query["seen"]]
    probes = ["--case", "주함수", "--case", "청구", 300, 2]
    expected = ["[600, 620]", "600"]
    for price, count in product((-1, 0, 1, 5, 100, 300, 1000, 2**100), range(8)):
        probes.extend(["--case", "견적", price, count])
        expected.append(f"[{price*count}, {(price+10)*count}]")
    preview = json.loads(run(*t.tool, *steps, *probes, "--show"))
    dest, r = t.edit("값 종류", *steps, *probes, "--expect", preview["basis"])
    assert values(r) == expected and digest(base) == raw
    doc = read(dest/base.name)
    assert old["packageId"] == doc["packageId"] and nodes(old).keys() <= nodes(doc).keys()
    assert named(old, "청구")["id"] == named(doc, "청구")["id"]
    assert sub(doc, named(doc, "청구"))[:3] == sub(old, named(old, "청구"))[:3]
    assert sub(doc, named(doc, "청구구현"))[-1] == nodes(doc)[sub(old, named(old, "청구"))[-1]["id"]]
    assert len([n for n in doc["nodes"] if n["kind"] == "function"]) == 4
    fields, inputs = [step["change"] for step in r["steps"]]
    assert fields["members"][0]["memberSites"] == member["memberSites"]
    assert fields["members"][2]["defaults"] == 1
    assert inputs["calls"] == 2 and [m["passedThrough"] for m in inputs["members"]] == [2, 2]
    for i, name in enumerate(("원화", "개수값", "비고")):
        typ = ["record", shape(doc, name)["id"]]
        field = sub(doc, shape(doc, "주문"))[i]
        assert field["id"] == sub(old, shape(old, "주문"))[i]["id"]
        assert field["attributes"]["type"] == typ
        if i < 2:
            assert sub(doc, named(doc, "청구구현"))[i]["attributes"]["type"] == typ

    # With two integers the wrong call builds and multiplication hides the swap.
    # With different nominal types the very same substitution must fail to build.
    mixed = t.home/"뒤바꿈.ons"
    mixed.write_bytes(swapped(old))
    assert run(t.exe, "run", mixed) == "[600, 620]"
    mixed.write_bytes(swapped(doc))
    run(t.exe, "build", mixed, t.home/"실패.obc", error="E_TYPE")
    assert not (t.home/"실패.obc").exists()
    for i, field in ((5, "메모=다른메모"), (10, "수량=수량값")):
        changed = steps.copy()
        changed[i] = field
        t.edit(f"다른 계획{i}", *changed, *probes, "--expect", preview["basis"], error="E_STALE")
    t.edit("기존 형식 불일치", base, "value", "주문", "단가=원화", "메모=@원화", error="E_VALUE_TYPE")
    t.edit("같은 대상", base, "value", "주문", "단가=돈", normalize("NFD", "단가=가격"), error="E_SPEC")
    t.edit("한 입구 두 번", base, "value", "청구", "단가=원화", "--then", "value", "청구", "수량=건수", error="E_SPEC")
    t.edit("미확인 종류", base, "value", "주문", "수량=@원화", error="E_MISSING")
    t.edit("누락된 이름", base, "value", "주문", "단가=", error="E_SPEC")
    t.edit("이름 충돌", base, "value", "주문", "단가=주문", error="E_NAME")
    t.edit("마지막 단계 거절", *steps, "--then", "value", "청구", "없는값=수량", error="E_MISSING")
    assert digest(base) == raw


def states(t):
    src = t.home/"상태.omni"
    src.write_bytes("""1 묶음 표
1-1 칸 평가 종류:선택<관측<정수>>
1-2 칸 세부 종류:선택<순번>
2 묶음 순번
2-1 칸 번호 종류:정수
3 함수 주함수
3-1 출력 목록<선택<관측<정수>>>
3-2 상수 처음 값:표()
3-3 상수 재검 값:묶음.복사(처음,평가:있음(미확인("조사중")))
3-4 상수 유지 값:묶음.복사(재검)
3-5 상수 확인값 값:묶음.복사(유지,평가:있음(확인(0)))
3-6 상수 지움 값:묶음.복사(확인값,평가:없음)
3-7 반환 [처음.평가,재검.평가,유지.평가,확인값.평가,지움.평가]
4 함수 구별
4-1 출력 선택<순번>
4-2 반환 표(평가:없음,세부:있음(순번(번호:9))).세부
5 함수 세부없음
5-1 출력 선택<순번>
5-2 반환 표().세부
""".encode())
    base = pack(t, src)
    dst, r = t.edit("선택과 관측", base, "value", "표", "평가=검사기록", "세부=상세",
                    "--case", "주함수", "--case", "구별", "--case", "세부없음")
    a, b = r["change"]["members"]
    assert a["defaults"] == b["defaults"] == 2 and a["copies"] == 3 and b["copies"] == 0
    assert values(r)[0] == '[없음, 있음(미확인("조사중")), 있음(미확인("조사중")), 있음(확인(0)), 없음]'
    assert values(r)[2] == "없음" and "9" in values(r)[1]
    doc = read(dst/base.name)
    before = named(doc, "주함수")
    keep = sub(doc, before)[3]["attributes"]["value"]
    assert keep[0] == "copy" and keep[2] == []
    assert sub(doc, shape(doc, "상세"))[0]["attributes"]["type"] == ["option", ["record", shape(doc, "순번")["id"]]]


def order(t):
    src = t.home/"표시순서.omni"
    lines = """1 묶음 금액표
1-1 칸 구매 종류:정수
1-2 칸 할인 종류:정수
1-3 칸 증정 종류:정수
1-4 칸 우송 종류:정수

2 함수 검사
2-1 입력 수 종류:정수
2-2 입력 한도 종류:정수
2-3 출력 결과<정수,정수>
2-4 조건 값:수 > 한도
2-4-1 참일때
2-4-1-1 반환 실패(수)
2-4-2 거짓일때
2-4-2-1 반환 성공(수)

3 함수 계산
3-1 입력 구매 종류:정수
3-2 입력 할인 종류:정수
3-3 입력 증정 종류:정수
3-4 입력 우송 종류:정수
3-5 출력 정수
3-6 반환 구매 * 1000 + 할인 * 100 + 증정 * 10 + 우송
""".splitlines()
    amounts = {"구매": 1, "할인": 2, "증정": 3, "우송": 4}
    probes, expected = [], []
    for i, keys in enumerate(permutations(amounts), 4):
        args = ",".join(f"{k}:전파(검사(수:{amounts[k]},한도:상한))" for k in keys)
        fields = ",".join(f"{k}:표.{k}" for k in reversed(keys))
        lines += [f"{i} 함수 사례{i}", f"{i}-1 입력 상한 종류:정수", f"{i}-2 출력 결과<정수,정수>",
                  f"{i}-3 상수 표 값:금액표({args})", f"{i}-4 반환 성공(계산({fields}))"]
        for limit in range(5):
            probes.extend(["--case", f"사례{i}", limit])
            fail = next((amounts[k] for k in keys if amounts[k] > limit), None)
            expected.append(f"실패({fail})" if fail else "성공(1234)")
    src.write_bytes(("\n".join(lines)+"\n").encode())
    base = pack(t, src)
    dst, r = t.edit("모든 순서", base, "value", "금액표", "할인=원화", "구매=@원화", "우송=@원화",
                    "--then", "value", "계산", "우송=@원화", "할인=@원화", "구매=@원화", *probes)
    assert values(r) == expected and all(values(step) == expected for step in r["steps"])
    doc = read(dst/base.name)
    assert r["steps"][-1]["change"]["calls"] == 24
    assert [m["passedThrough"] for m in r["steps"][-1]["change"]["members"]] == [24]*3
    table = nodes(doc)
    for i, keys in enumerate(permutations(amounts), 4):
        _, _, made, result = sub(doc, named(doc, f"사례{i}"))
        constructor = made["attributes"]["value"][2]
        call = result["attributes"]["value"][3]
        assert call[:2] == ["call", named(doc, "계산구현")["id"]]
        assert [table[k]["attributes"]["name"] for k, _ in constructor] == list(keys)
        assert [table[k]["attributes"]["name"] for k, _ in call[2]] == list(reversed(keys))
        assert all(v[0] == "field" and v[1][0] == "ref" for _, v in call[2])


def recursive(t):
    src = t.home/"재귀.omni"
    src.write_bytes("""1 함수 누적
1-1 입력 차례 종류:정수
1-2 입력 누계 종류:정수
1-3 입력 단위 종류:정수
1-4 출력 정수
1-5 조건 값:차례 > 0
1-5-1 참일때
1-5-1-1 반환 누적(차례:차례 - 1,단위:단위,누계:누계 + 단위)
1-5-2 거짓일때
1-5-2-1 반환 누계

2 함수 주함수
2-1 출력 정수
2-2 반환 누적(단위:2,누계:5,차례:8)
""".encode())
    _, r = t.edit("재귀 호출", src, "value", "누적", "단위=원화", "누계=@원화", "--case", "주함수",
                  "--case", "누적", 0, 99, 1, "--case", "누적", 4, 0, 3)
    assert values(r) == ["21", "99", "12"]
    assert r["change"]["calls"] == 2 and r["change"]["members"][0]["passedThrough"] == 1


def boundaries(t):
    data = ROOT/"examples/data/주문보상.omni"
    view = json.loads(run(*t.tool, data, "explore", "요청", "--member", "수량"))
    assert "주함수" in view["member"]["exposedBy"] and "신청" in view["member"]["exposedBy"]
    t.edit("중첩된 공개 자료", data, "value", "요청", "수량=수량값", error="E_EXPOSED")
    _, r = t.edit("기존 주문", data, "value", "신청", "금액=원화", "한도=@원화", "수량=개수값",
                  "--case", "주함수", "--case", "사례", 0, 3, "--case", "사례", 1, 3, "--case", "사례", 4, 3)
    assert r["change"]["retainedEntry"] and r["change"]["calls"] == 1
    board = ROOT/"examples/records/두팀점수.omni"
    t.edit("목록 출력", board, "value", "점수판", "홈=득점", error="E_EXPOSED")
    src = t.home/"숨은계약.omni"
    src.write_bytes("""1 묶음 선수
1-1 칸 점수 종류:정수
2 묶음 명단
2-1 칸 참가 종류:목록<선수>
3 함수 외부
3-1 입력 후보 종류:선택<명단>
3-2 출력 정수
3-3 반환 0
4 함수 주함수
4-1 출력 정수
4-2 반환 선수(점수:7).점수
""".encode())
    t.edit("실행하지 않는 입력", src, "value", "선수", "점수=득점", error="E_EXPOSED")


def linked(t):
    prior = tree(DATA)
    cash = "정산/가게.omni"
    scope = ["--workspace", DATA, "--app-case", cash, "주함수", "--app-case", cash, "차액", 3, 7]
    args = [SHOP/"가게.omni", "value", "가격::차감", "원가=원화", "할인=@원화", "--then", "move",
            "가격", "별도", *scope, "--usage"]
    preview = json.loads(run(*t.tool, *args))
    out = t.home/"두 앱"
    r = json.loads(run(*t.tool, *args, "--expect", preview["basis"], "--out", out))
    assert tree(DATA) == prior and r["after"] == tree(out)
    assert values(r) == ["[24, 6, 6]"] and [p["value"] for p in r["consumers"][cash]] == ["7", "-4"]
    assert set(r["usage"]["before"]) == {"가게/가게.omni", cash}
    assert all(len(phase[cash]["samples"]) == 2 for phase in r["usage"].values())
    assert r["steps"][0]["usage"]["after"] == r["steps"][1]["usage"]["before"]
    assert set(r["changed"]) == {"가게/가.ons", "가게/나.ons", "가게/가게.lock", "정산/가게.lock"}
    old, other, new = read(SHOP/"가.ons"), read(SHOP/"나.ons"), read(out/"가게/나.ons")
    assert all(nodes(new)[k] == n for k, n in nodes(other).items())
    entry = named(old, "차감")
    assert nodes(new)[entry["id"]]["attributes"] == entry["attributes"]
    assert sub(new, nodes(new)[entry["id"]])[:3] == sub(old, entry)[:3]
    assert named(new, "차감구현")["attributes"]["visibility"] == "package"
    assert shape(new, "원화")["attributes"]["visibility"] == "package"


def distinct(t):
    src = t.home/"다른소속.omni"
    src.write_bytes("""1 묶음 내역 모듈:판매 범위:패키지
1-1 칸 단가 종류:정수

2 함수 합계 모듈:판매 범위:공개
2-1 출력 정수
2-2 반환 내역(단가:50).단가

3 묶음 내역 모듈:보관 범위:공개
3-1 칸 단가 종류:정수

4 함수 합계 모듈:보관 범위:공개
4-1 출력 정수
4-2 반환 내역(단가:50).단가
""".encode())
    package = pack(t, src)
    app, lock = t.home/"동명.omni", t.home/"동명.lock"
    app.write_bytes("1 함수 주함수\n1-1 출력 정수\n1-2 반환 거래::합계() + 사본::합계()\n".encode())
    run(t.exe, "lock", lock, package, "판매", "거래", package, "보관", "사본")
    args = ["--lock", lock, "--library", package]
    dst, r = t.edit("소속 구별", app, "value", "거래::내역", "단가=원화", *args)
    assert values(r) == ["100"] and r["change"]["members"][0]["functions"] == ["판매::합계"]
    old, doc = read(package), read(dst/package.name)
    assert old["packageId"] == doc["packageId"]
    for n in old["nodes"]:
        if n["attributes"].get("module") == "보관":
            for member in [n, *sub(old, n)]:
                assert nodes(doc)[member["id"]] == member
    t.edit("공개 묶음", app, "value", "사본::내역", "단가=원화", *args, error="E_EXPOSED")


def mutations(t):
    base = read(t.home/"08-값의종류.ons")

    class Broken(Value):
        def wrap(self, value):
            result = super().wrap(value)
            if value[0] == "ref":
                result[2][0][1] = ["binary", "+", deepcopy(value), ["integer", "0"]]
            return result

    doc = deepcopy(base)
    owner = shape(doc, "주문")
    edit = Edit(doc, owner)
    try:
        Broken(edit, sub(doc, owner)[0], "가격").field()
    except Refusal as err:
        assert "E_INVERSE" in str(err)
    else:
        raise AssertionError("equal but unauthorized expression accepted")

    class Missing:
        def run(self, op, path, revision, key):
            assert op == "impact"
            return json.dumps(dict(revision=revision, selected=dict(id=key), directUses=[], affectedRoots=[]))

    for name in ("단가", "메모"):
        try:
            analyze(Missing(), None, base, shape(base, "주문"), name)
        except Refusal as err:
            assert "E_IMPACT" in str(err)
        else:
            raise AssertionError("missing native evidence accepted")


def scale(t):
    src = t.home/"여러호출.omni"
    lines = ["1 함수 차이", "1-1 입력 앞 종류:정수", "1-2 입력 뒤 종류:정수", "1-3 출력 정수", "1-4 반환 앞 - 뒤"]
    args = []
    for i in range(2, 98):
        lines.extend([f"{i} 함수 계산{i}", f"{i}-1 출력 정수",
                      f"{i}-2 반환 차이(뒤:{i},앞:차이(앞:100,뒤:{i}))"])
        args.extend(["--case", f"계산{i}"])
    src.write_bytes(("\n".join(lines)+"\n").encode())
    base = pack(t, src)
    dest, r = t.edit("여러 호출 변경", base, "value", "차이", "앞=원화", "뒤=@원화", *args)
    assert values(r) == [str(100-2*i) for i in range(2, 98)]
    assert r["change"]["calls"] == 192 and len(r["change"]["callers"]) == 96
    assert all(m["assignments"] == 192 and m["directStatements"] == 97 for m in r["change"]["members"])
    doc = read(dest/base.name)
    helper = named(doc, "차이구현")["id"]
    for i in range(2, 98):
        call = sub(doc, named(doc, f"계산{i}"))[-1]["attributes"]["value"]
        assert call[:2] == ["call", helper]
        assert call[2][1][1][2][0][1][:2] == ["call", helper]


def main():
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    with TemporaryDirectory(prefix="값 종류 ") as folder:
        t = Suite(Path(folder), parser.parse_args().exe.absolute())
        billing(t)
        states(t)
        order(t)
        recursive(t)
        boundaries(t)
        linked(t)
        distinct(t)
        mutations(t)
        scale(t)
        print(f"값 자료형 변경 통과 · 개별 실행 전후 {t.probes}쌍 · 두 앱 3쌍 · "
              f"거절 {len(t.denied)}건 · 뒤바꿈 1건과 구조·참조 변조 3건 차단")


if __name__ == "__main__":
    main()
