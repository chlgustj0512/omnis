"""Compare the native backwards scan with checked plans, ID oracles and actual copies."""
import argparse
import sys
from random import Random
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from unicodedata import normalize

from check_refactor import DATA, ROOT, SHOP, Suite, digest, read, run, refactor
from check_bound_refactor import reply, transcript
from check_workspace import tree
from trial_refactor_flow import pinned, check_copy

EXAMPLE = DATA/"05-값의출처.omni"
DIRECT = "면적에 바로 들어가는 계산을 「치수」 함수로 분리해줘. 면적은 남겨줘."
CHAIN = "면적에 필요한 계산 전체를 「치수」 함수로 분리해줘."
CASES = """1 함수 갱신
1-1 입력 처음 종류:정수
1-2 출력 정수
1-3 변수 금액 종류:정수 값:처음 + 50
1-4 바꾸기 대상:금액 값:처음 * 2
1-5 바꾸기 대상:금액 값:금액 + 2
1-6 상수 세금 값:금액 * 3
1-7 반환 세금 + 금액

2 함수 조건쓰기
2-1 입력 입력값 종류:정수
2-2 출력 정수
2-3 변수 현재 종류:정수 값:1
2-4 조건 값:입력값>0
2-4-1 참일때
2-4-1-1 바꾸기 대상:현재 값:입력값
2-4-2 거짓일때
2-5 상수 증가 값:현재 + 1
2-6 상수 결과값 값:증가 * 2
2-7 바꾸기 대상:현재 값:3
2-8 반환 현재

3 함수 사이
3-1 입력 원가 종류:정수
3-2 출력 정수
3-3 상수 첫값 값:원가 * 2
3-4 상수 별개 값:원가 + 5
3-5 상수 끝값 값:원가 - 1
3-6 반환 첫값 + 끝값

4 함수 갈래
4-1 입력 나이 종류:정수
4-2 출력 정수
4-3 상수 바깥 값:나이 * 2
4-4 조건 값:나이>0
4-4-1 참일때
4-4-1-1 상수 한쪽 값:바깥 - 1
4-4-1-2 상수 다른쪽 값:한쪽 * 3
4-4-1-3 반환 다른쪽
4-4-2 거짓일때
4-4-2-1 반환 바깥

5 함수 주함수
5-1 출력 정수
5-2 반환 갱신(3) + 조건쓰기(4) + 사이(8) + 갈래(9)
"""


def fixed(t, text, name):
    source = t.home/(name+".omni")
    code, ids = pinned(dict(id=name, code=text))
    source.write_bytes(code.encode())
    package = source.with_suffix(".ons")
    run(t.exe, "pack", package, source)
    return source, package, ids


def inspect(t, package, ids, path, direct, chain):
    doc = read(package)
    args = [t.exe, "value-flow", package, "--producers"]
    item = ids[path]
    result = json.loads(run(*args, item, "--expect-revision", doc["revision"]))
    assert result["format"] == "omnis-producers/1" and result["packageId"] == doc["packageId"]
    assert result["revision"] == doc["revision"] and result["sink"]["id"] == item
    for mode, expected in (("direct", direct), ("chain", chain)):
        part = result[mode]
        if isinstance(expected, tuple):
            assert part["status"] == expected[0] and part["statements"] == []
            if expected[1]:
                assert part["barrier"]["id"] == ids[expected[1]]
        else:
            assert part["status"] == "ready" and "barrier" not in part
            assert [x["id"] for x in part["statements"]] == [ids[p] for p in expected.split()]
    return result


def native(t):
    assert "value-flow" in run(t.exe, "--help")
    source, pkg, ids = fixed(t, CASES, "사례")
    before = digest(pkg)
    doc = read(pkg)
    inspect(t, pkg, ids, "1-6", "1-5", "1-4 1-5")
    inspect(t, pkg, ids, "1-7", "1-5 1-6", "1-4 1-5 1-6")
    conditional = ("conditional", "2-4-1-1")
    inspect(t, pkg, ids, "2-5", conditional, conditional)
    inspect(t, pkg, ids, "2-6", "2-5", conditional)
    inspect(t, pkg, ids, "2-8", "2-7", "2-7")
    gap = ("gap", "3-4")
    inspect(t, pkg, ids, "3-6", gap, gap)
    inspect(t, pkg, ids, "4-4-1-3", "4-4-1-2", "4-4-1-1 4-4-1-2")
    empty = ("empty", None)
    inspect(t, pkg, ids, "4-4-1-1", empty, empty)
    query = [t.exe, "value-flow", pkg]
    value = json.loads(run(*query, ids["1-3"]))
    assert value["selected"]["id"] == ids["1-3"]
    binding = value["bindings"][0]
    assert {e["statement"]["id"] for e in binding["origins"]} == {ids[p] for p in ("1-3", "1-4", "1-5")}
    assert {e["role"] for e in binding["origins"]} == {"initial", "assignment"}
    downstream = json.loads(run(*query, "--downstream", value["selected"]["path"]))
    assert ids["1-6"] in {x["id"] for x in downstream["bindings"][0]["feeds"]}
    run(*query, "--producers", ids["1-7"], "--expect-revision", "0"*64, error="E_REVISION")
    run(*query, "--producers", ids["1-7"], error="E_ARGUMENT")
    run(*query, "--producers", ids["1-1"], "--expect-revision", doc["revision"], error="E_VIEW")
    run(*query, "--downstream", "91-5", error="E_ID")
    run(t.exe, "value-flow", source, "1-3", error="E_VIEW")
    assert digest(pkg) == before
    file_pkg = t.home/"파일.ons"
    run(t.exe, "pack", file_pkg, ROOT/"examples/files/공유표식위치.omni")
    file_site, = [n for n in read(file_pkg)["nodes"] if n["attributes"].get("name") == "색인표식"]
    offsets = json.loads(run(t.exe, "value-flow", file_pkg, "--file-offset", file_site["id"]))
    assert offsets["operation"] == "byte" and offsets["bindings"][0]["declaration"]["name"] == "색인위치"
    return source, ids


def mixed_writes(t):
    # Construct expectations while generating the program, with no AST or CLI
    # parsing. Multiple reads, constant overwrites and self-updates all occur.
    rng = Random(913)
    code = ["1 함수 계산", "1-1 입력 처음 종류:정수", "1-2 출력 정수"]
    defs, history, expected = {}, {}, []
    for i in range(3, 37):
        key = "값" + str((i-3) if i < 7 else rng.randrange(4))
        sources = [rng.choice(["처음", *defs]) for _ in range(rng.randrange(1, 4))]
        if i < 7:
            op = f"변수 {key} 종류:정수"
        else:
            op = f"바꾸기 대상:{key}"
        code.append(f"1-{i} {op} 값:" + " + ".join(sources))
        direct = {defs[name] for name in sources if name in defs}
        chain = direct.union(*(history[j] for j in direct))
        expected.append((f"1-{i}", direct, chain))
        defs[key], history[i] = i, chain
    code.append("1-37 반환 값0 + 값1 + 값2 + 값3")
    _, pkg, ids = fixed(t, "\n".join(code)+"\n", "섞인대입")
    def outcome(indices):
        if not indices:
            return ("empty", None)
        for i in range(min(indices), max(indices)):
            if i not in indices:
                return ("gap", f"1-{i}")
        return " ".join(f"1-{i}" for i in sorted(indices))
    for path, direct, chain in expected:
        inspect(t, pkg, ids, path, outcome(direct), outcome(chain))
    return len(expected)


def damaged(t):
    original = refactor.Project.run
    for field, error in [("revision", "E_STALE"), ("packageId", "E_STALE"), ("sink", "E_STALE"),
                         ("order", "E_SCOPE"), ("missing", "E_SCOPE"), ("extra", "E_SCOPE")]:
        def wrong(self, *args):
            raw = original(self, *args)
            if args[0] != "value-flow":
                return raw
            result = json.loads(raw)
            rows = result["direct"]["statements"]
            if field == "order":
                rows.reverse()
            elif field == "missing":
                rows.pop()
            elif field == "extra":
                rows.append(result["sink"])
            elif field == "sink":
                result["sink"] = rows[0]
            else:
                result[field] = "0"
            return json.dumps(result).encode()
        dest = t.home/field
        cmd = ["refactor", str(EXAMPLE), "block", "인화", "@direct:면적", "두변",
               "--exe", str(t.exe), "--out", str(dest)]
        with patch.object(refactor.Project, "run", wrong), patch.object(sys, "argv", cmd):
            try:
                refactor.main(refactor.cli())
            except refactor.Refusal as exc:
                assert str(exc).startswith(error), (field, exc)
                assert not dest.exists()
            else:
                raise AssertionError(field)


def edits(t, src, ids):
    for n, key, positions in [("직접", "@direct:세금", "1-5"), ("전체", "@chain:세금", "1-4 1-5"),
                              ("식별", "@chain:"+ids["1-6"], "1-4 1-5")]:
        args = [src, "block", "갱신", key, "수정", "--case", "갱신", "-7", "--case", "갱신", "9"]
        _, info = t.edit(n, *args)
        assert info["change"]["selected"] == [ids[p] for p in positions.split()]
        assert info["change"]["feeding"]["sink"] == "1-6"
        assert [r["value"] for r in info["results"]] == ["-48", "80"]
    _, info = t.edit("안쪽", src, "block", "갈래", "@chain:4-4-1-3", "양수",
                     "--case", "갈래", "5", "--case", "갈래", "0")
    assert info["change"]["captured"] == ["바깥"]
    assert [r["value"] for r in info["results"]] == ["27", "0"]
    t.edit("조건선택", src, "block", "조건쓰기", "@direct:결과값", "준비")
    t.edit("조건중단", src, "block", "조건쓰기", "@chain:결과값", "준비", error="E_FEED")
    t.edit("단절", src, "block", "사이", "@direct:@return", "분리", error="E_FEED")
    t.edit("바깥참조", src, "block", "갈래", "@chain:한쪽", "기준", error="E_FEED")
    t.edit("다른함수", src, "block", "갈래", "@direct:"+ids["1-6"], "기준", error="E_MISSING")
    t.edit("이중범위", src, "block", "갱신", "@chain:1-4..1-5", "준비", error="E_RANGE")
    t.edit("반복", DATA/"04-구간.omni", "block", "합계", "@direct:추가", "준비", error="E_FEED")
    # The final assignment overwrites both branches. No earlier assignment may move.
    _, report = t.edit("앞선조건", src, "block", "조건쓰기", "@chain:@last", "끝")
    assert report["change"]["selected"] == [ids["2-7"]]


def requests(t):
    source = EXAMPLE.read_text("utf8")
    src, pkg, ids = fixed(t, source, "치수")
    before = digest(src)
    for i, (query, span, required) in enumerate([
            (DIRECT, "1-4..1-5", ["1-4", "1-5"]), (CHAIN, "1-3..1-5", ["1-3", "1-4", "1-5"]),
            ("Move the direct inputs to 면적 into a function named '치수'.", "1-4..1-5", ["1-4", "1-5"]),
            ("인화의 마지막 반환에 바로 들어가는 계산을 치수 함수로 분리해줘.", "1-6", ["1-6"])]):
        plan = json.loads(run(*t.tool, src, "assist", normalize("NFD", query), "--direct"))
        assert plan["target"] == "인화" and plan["span"] == span
        args = [src, "block", plan["target"], span, plan["name"], "--expect", plan["report"]["basis"]]
        dest, _ = t.edit("확인"+str(i), *args, "--request", query)
        task = dict(tests=[[0], [1], [11], [-5]], function="인화", name="치수", required=required, allowed=required)
        probe = t.home/("대조"+str(i))
        probe.mkdir()
        assert check_copy(t.exe, probe, src, dest/src.name, task, ids) == (True, "verified")
        if i == 0:
            t.edit("바꾼요청", *args, "--request", CHAIN, error="E_STALE")
            t.edit("더넓게", src, "block", "인화", "@chain:면적", "치수", "--request", query, error="E_INTENT")
    menus, r = transcript([*t.tool, src, "assist", DIRECT, "--guard"], [
        reply("list"), reply("read 인화"), reply("block 인화 1-3..1-5"), reply("block 인화 1-4..1-5")])
    assert set(menus[2]) == {"ask", "block 인화 1-4..1-5"} and r["status"] == "candidate"
    assert not r["events"][2]["dispatched"]
    for request in [CHAIN+" 재단폭은 유지해줘.", DIRECT.replace("바로 ", ""), DIRECT+" 가로길이는 유지해줘.",
                    "마지막 반환에 바로 들어가는 계산을 치수 함수로 옮겨줘.",
                    CHAIN+" 면적도 옮겨줘.", "면적에 바로 들어가는 계산과 면적을 치수 함수로 옮겨줘.",
                    "Move the direct inputs to 면적 and 면적 into a function named '치수'.",
                    "인화의 마지막 반환에 바로 들어가는 계산을 치수 함수로 분리해줘. 반환도 옮겨줘.",
                    "면적에 바로 들어가는 계산을 치수 함수로 옮기지 마."]:
        result = json.loads(run(*t.tool, src, "assist", request, "--direct"))
        assert result["status"] == "ask", request
    _, info = t.edit("정규저장", pkg, "block", "인화", "@chain:면적", "치수",
                     "--then", "block", "미리보기", "@direct:화면크기", "화면치수")
    assert info["steps"][1]["change"]["selected"] == [ids["2-3"], ids["2-4"]]
    assert digest(src) == before
    old = tree(DATA)
    dest = t.home/"묶음"
    report = json.loads(run(*t.tool, SHOP/"가게.omni", "block", "가격::차감", "@direct:@last",
                            "최종전", "--workspace", DATA, "--out", dest))
    assert tree(dest) == report["after"] and tree(DATA) == old
    assert "정산/가게.omni" in report["consumers"]


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    with TemporaryDirectory() as tmp:
        t = Suite(Path(tmp), parser.parse_args().exe.resolve())
        src, ids = native(t)
        count = mixed_writes(t)
        damaged(t)
        edits(t, src, ids)
        requests(t)
        print(f"계산 출처 검사 통과 · 두 방향 대조 {count}건, 변조 거절 6건, 사본 {len(t.saved)}개, 거절 {len(t.denied)}건, 여러 앱 대조")
