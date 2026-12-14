"""Exercise deterministic and assisted extraction from old development fixtures."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unicodedata import normalize

from check_refactor import CLI, DATA, ROOT, SHOP, Suite, digest, run
from check_bound_refactor import reply, transcript
from check_workspace import tree
from trial_refactor_flow import pinned, check_copy, fixtures


def development(t):
    tasks = fixtures(ROOT/"tests/bound_cases.json")
    passed = 0
    for task in tasks:
        code, ids = pinned(task)
        src = t.home/(task["id"]+".omni")
        src.write_bytes(code.encode())
        before = digest(src)
        request = task["request"]
        result = json.loads(run(*t.tool, src, "assist", request, "--direct"))
        if task["id"] in ("B05", "U01", "U02"):
            assert result["status"] == "ask" and result["question"]
            assert len(result["events"]) == 1 and not result["intent"]["spans"]
            if task["id"] == "U01":
                assert all(n in result["question"] for n in ("동쪽항로", "서쪽항로"))
                for name, span in (("동쪽항로", "1-3..1-4"), ("서쪽항로", "2-3..2-4")):
                    t.edit(name, src, "block", name, span, "탑승현황", "--request", request, error="E_INTENT")
            continue
        assert result["status"] == "candidate" and result["name"] == task["name"], (task["id"], result)
        assert result["target"] == task["function"]
        spans = result["intent"]["spans"]
        assert result["span"] == spans[0]
        assert len(spans) == (2 if task["id"] == "B08" else 1)
        for index, span in enumerate(spans):
            name = task["id"]+str(index)
            args = [src, "block", task["function"], span, task["name"]]
            if index == 0:
                args.extend(["--expect", result["report"]["basis"]])
            dest, metadata = t.edit("사본"+name, *args, "--request", normalize("NFD", request))
            assert metadata["change"]["intent"]["take"] == result["intent"]["take"]
            folder = t.home/name
            folder.mkdir()
            assert check_copy(t.exe, folder, src, dest/src.name, task, ids) == (True, "verified")
            passed += 1
        assert digest(src) == before
    return passed


def boundaries(t):
    tasks = {row["id"]: row for row in fixtures(ROOT/"tests/bound_cases.json")}
    src = t.home/"B01.omni"
    q = tasks["B01"]["request"]
    cmd = [*t.tool, src, "assist", q, "--guard"]
    menus, result = transcript(cmd, [reply("list"), reply("read 택배비"), reply("read 운임표"),
                                     reply("manual 운임표", "1-3..1-5"), reply("block 운임표 1-3..1-4")])
    assert "read 택배비" not in menus[1] and "read 운임표" in menus[1]
    assert set(menus[3]) == {"ask", "block 운임표 1-3..1-4"}
    assert result["status"] == "candidate" and result["target"] == "운임표"
    assert [e["dispatched"] for e in result["events"]] == [1, 0, 1, 0, 1]
    expect = ["--expect", result["report"]["basis"]]
    block = [src, "block", "운임표", "1-3..1-4", "심야가산"]
    t.edit("검사누락", *block, *expect, error="E_STALE")
    t.edit("요청수정", *block, *expect, "--request", q+" ", error="E_STALE")
    t.edit("이름수정", *block[:-1], "다른이름", "--request", q, error="E_NAME")
    t.edit("다른함수", src, "block", "택배비", "2-3..2-4", "심야가산", "--request", q, error="E_INTENT")
    t.edit("한줄누락", *block[:3], "1-3", block[4], "--request", q, error="E_INTENT")
    t.edit("반환추가", *block[:3], "1-3..1-5", block[4], "--request", q, error="E_INTENT")
    t.edit("계약사본", *block, *expect, "--request", q)
    run(*cmd, "--direct", "--out", t.home/"금지", error="미리보기")
    run(*t.tool, *block, "--request", q, "--then", "bundle", "운임표", "요금", error="단독 block")
    run(*t.tool, *block, "--guard", error="assist 전용")
    run(*t.tool, *block, "--request", "", error="단독 block")
    assert not (t.home/"금지").exists()
    task = tasks["B06"]
    six = t.home/"B06.omni"
    # The original data-flow menu omits independent adjacent declarations.
    menus, result = transcript([*t.tool, six, "assist", task["request"], "--guard"],
                               [reply("list"), reply("read 양장판"), reply("block 양장판 2-4..2-5")])
    assert result["report"]["change"]["intent"]["keep"] == ["@return", "본문폭"]
    t.edit("보호위반", six, "block", "양장판", "2-3..2-5", task["name"], "--request", task["request"],
           error="E_INTENT")
    for request in ("본문폭과 책등폭을", "본문폭을 남기고 본문폭을", "본문폭과 ‘없는값’을"):
        result = json.loads(run(*t.tool, six, "assist", request+" 치수 함수로 분리해줘", "--direct"))
        assert result["status"] == "ask"
    ambiguous = tasks["U01"]
    _, result = transcript([*t.tool, t.home/"U01.omni", "assist", ambiguous["request"], "--guard"],
                           [reply("list")])
    assert result["status"] == "ask" and "동쪽항로" in result["question"]
    for request in ("운임표의 2-3부터 2-4까지", "운임표의 1-4 야간할증액과 거리가산액",
                    "도서할증액 말고 야간할증액을"):
        mismatch = json.loads(run(*t.tool, src, "assist", request+" 집계 함수로 분리해줘", "--direct"))
        assert mismatch["status"] == "ask"
    src.write_bytes(src.read_bytes()+b"\n")
    t.edit("원본수정", *block, *expect, "--request", q, error="E_STALE")


def guidance(t):
    src = DATA/"04-구간.omni"
    before = digest(src)
    text = run(t.tool[0], "-B", "-X", "utf8", CLI, "--exe", t.exe, src,
               "assist", "반복문을 집계 함수로 빼줘. 반복은 유지해줘.", "--direct")
    assert "옮길 것과 남길 것에 모두 들어간 항목  반복문" in text
    assert "합계  ·  누적, 건수, 단가, 추가" in text
    assert "저장할 때" not in text and digest(src) == before


def linked(t):
    src = SHOP/"가게.omni"
    scope = ["--workspace", DATA, "--app-case", "정산/가게.omni", "차액", "99", "9"]
    request = "가격::차감에서 중간 계산과 마지막 반환을 ‘가격기초’ 함수로 분리해줘."
    result = json.loads(run(*t.tool, src, "assist", request, "--direct", *scope))
    assert result["target"] == "가격::차감" and result["span"] == "2-4..2-5"
    args = [src, "block", result["target"], result["span"], result["name"], "--request", request, *scope]
    before = tree(DATA)
    dest = t.home/"함께검사"
    checked = json.loads(run(*t.tool, *args, "--out", dest, "--expect", result["report"]["basis"]))
    assert tree(dest) == checked["after"] and tree(DATA) == before
    assert checked["consumers"]["정산/가게.omni"][0]["value"] == "90"


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    with TemporaryDirectory() as tmp:
        t = Suite(Path(tmp), parser.parse_args().exe.resolve())
        passed = development(t)
        boundaries(t)
        guidance(t)
        linked(t)
        print(f"요청 대조 검사 통과 · 기존 사례의 허용 범위 {passed}개 · 저장 거절 {len(t.denied)}건 · 연결 앱 대조")
