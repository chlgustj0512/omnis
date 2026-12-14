"""No model needed. Exercise the exploration UI, stale views and the independent scoring oracle."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import DATA, ROOT, SHOP, Suite, digest, run
from trial_refactor_flow import check_copy, fixtures, pinned


def inspect(t):
    src = t.home/"합계.omni"
    source = (DATA/"04-구간.omni").read_bytes()
    src.write_bytes(source)
    overview = json.loads(run(*t.tool, src, "explore"))
    rows = {r["target"]: r for r in overview["functions"]}
    assert set(rows) == {"검사", "합계", "주함수"}
    assert rows["합계"]["bindings"] == ["누적", "건수", "단가", "추가"]
    assert rows["합계"]["calls"] == ["검사"] and rows["주함수"]["calls"] == ["합계"]
    seen = ["--seen", overview["seen"]]
    plain = json.loads(run(*t.tool, src, "explore", "합계", *seen))
    detail = json.loads(run(*t.tool, src, "explore", "합계", "--choices", *seen))
    assert plain["source"] == detail["source"] and "choices" not in plain
    assert detail["source"].startswith("2 함수") and "2-6-2-1-1 건너뜀" in detail["source"]
    assert not detail["truncated"] and detail["omitted"] == {"E_JUMP": 2}
    spans = {c["span"]: c for c in detail["choices"]}
    assert len(spans) == len(detail["choices"]) and {"2-6..2-7", "2-6..2-8"} <= spans.keys()
    assert spans["2-6..2-7"]["outputs"] == ["누적", "건수", "추가"]
    assert spans["2-6..2-8"]["terminal"] and not spans["2-6..2-8"]["outputs"]
    for span, offered in spans.items():
        preview = json.loads(run(*t.tool, src, "block", "합계", span, "가격계산", *seen))
        assert all(preview["change"][k] == v for k, v in offered.items() if k != "span")
    assert src.read_bytes() == source and not any(p.name != src.name for p in t.home.iterdir())
    run(*t.tool, src, "explore", "--out", t.home/"쓰기", error="조회 명령")
    run(*t.tool, src, "explore", "--choices", error="함수 이름")
    assert not (t.home/"쓰기").exists()
    src.write_bytes(source.replace(b"]", b"] ") + b"\n")
    run(*t.tool, src, "explore", "합계", *seen, error="E_STALE")
    t.edit("이전조회", src, "block", "합계", "2-6", "합산", *seen, error="E_STALE")
    src.write_bytes(source)
    t.edit("직접지정", src, "block", "합계", "2-6-3..2-6-4", "두대입", *seen,
           "--then", "bundle", "합계", "계산입력")
    assert "2-6-3..2-6-4" not in spans

    large = t.home/"연속.omni"
    lines = ["1 함수 주함수", "1-1 출력 정수", "1-2 상수 값2 값:2"]
    lines.extend(f"1-{i} 상수 값{i} 값:값{i-1}+1" for i in range(3, 26))
    lines.append("1-26 반환 값25")
    large.write_bytes(("\n".join(lines)+"\n").encode())
    many = json.loads(run(*t.tool, large, "explore", "주함수", "--choices"))
    assert many["truncated"] and len(many["choices"]) == 40
    assert "1-26 반환" in many["source"]
    return len(spans)


def linked(t):
    args = [SHOP/"가게.omni", "explore"]
    scope = ["--workspace", DATA]
    listing = json.loads(run(*t.tool, *args, *scope))
    functions = {r["target"]: r for r in listing["functions"]}
    assert set(functions) == {"가격::정산", "가격::차감", "기준::기본값", "별도::차감"}
    assert functions["가격::정산"]["calls"] == ["가격::차감"]
    seen = ["--seen", listing["seen"]]
    read = json.loads(run(*t.tool, *args, "가격::차감", "--choices", *scope, *seen))
    assert read["file"] != functions["별도::차감"]["file"] and read["choices"]
    span = read["choices"][0]["span"]
    report = json.loads(run(*t.tool, args[0], "block", "가격::차감", span, "분리",
                            *scope, *seen, "--out", t.home/"연결사본"))
    assert set(report["consumers"]) == {"정산/가게.omni"}
    assert digest(SHOP/"나.ons") == digest(t.home/"연결사본/가게/나.ons")
    run(*t.tool, args[0], "explore", "차감", *scope, error="E_ALIAS")


def scoring(t):
    passed = 0
    for item in fixtures():
        src = t.home/"사례.omni"
        code, ids = pinned(item)
        src.write_bytes(code.encode())
        run(t.exe, "run", src)
        if item["group"] == "ask":
            continue
        for key in ("required", "allowed"):
            if key == "allowed" and item[key] == item["required"]:
                continue
            first = item[key][0]
            last = [p for p in item[key] if p.count("-") == first.count("-")][-1]
            dest = t.home/(item["id"]+key)
            run(*t.tool, src, "block", item["function"], first+".."+last, item["name"], "--out", dest)
            assert check_copy(t.exe, dest, src, dest/src.name, item, ids) == (True, "verified")
            passed += 1
        if item["id"] == "F01":
            for pos, target, span, reason in [(1, "소포처리", "1-3..1-4", "scope"),
                                              (2, item["function"], "2-3", "boundary"),
                                              (3, item["function"], "2-3..2-5", "boundary")]:
                dest = t.home/f"오답{pos}"
                run(*t.tool, src, "block", target, span, item["name"], "--out", dest)
                assert run(t.exe, "run", src) == run(t.exe, "run", dest/src.name)
                assert check_copy(t.exe, dest, src, dest/src.name, item, ids) == (False, reason)
    return passed


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    with TemporaryDirectory() as tmp:
        suite = Suite(Path(tmp), parser.parse_args().exe.resolve())
        count = inspect(suite)
        linked(suite)
        passed = scoring(suite)
        print(f"구간 탐색 검사 통과 · 후보 {count}개 · 허용 사본 {passed}개 · 출력이 같은 오답 3개 구별")
