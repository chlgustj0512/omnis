"""Replay specified human choices, including cancel and stale input. No inference."""
import argparse
import json
import os
import re
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unicodedata import normalize
from unittest.mock import patch

from check_refactor import DATA, ROOT, SHOP, Suite, digest, run, refactor
from check_workspace import tree
from trial_refactor_flow import pinned, check_copy, fixtures
import refactor_guide as guide
from refactor_ops import Refusal


def choose(args):
    menu = json.loads(run(*args))
    assert menu["status"] == ("choose" if menu["choices"] else "ask")
    assert len({c["pick"] for c in menu["choices"]}) == len(menu["choices"])
    return menu["choices"]


def save(args, candidate, dest):
    key = candidate["pick"]
    params = [*args, "--pick", key]
    preview = json.loads(run(*params))
    assert preview["status"] == "candidate" and preview["choice"] == candidate and not dest.exists()
    basis = preview["report"]["basis"]
    final = json.loads(run(*params, "--expect", basis, "--out", dest))
    assert final["status"] == "saved" and final["choice"] == candidate
    assert final["report"]["basis"] == basis and tree(dest) == final["report"]["after"]
    return final["report"]


def coverage(t):
    # Oracle chooses only AFTER the real public menu. Count reachability,
    # never task success or the accuracy of a model or human selector.
    tasks = fixtures(ROOT/"tests/sources_cases.json")
    passed = 0
    for task in tasks:
        key = task["id"]
        source = t.home/(key+".omni")
        code, ids = pinned(task)
        source.write_bytes(code.encode())
        args = [*t.tool, source, "guide", normalize("NFD", task["request"])]
        menu = choose(args)
        assert source.read_bytes() == code.encode()
        if key == "Q01":
            assert {c["target"] for c in menu} == {"회의실", "체육실"}
            assert all("사용료" in c["after"] and "단가" in c["source"] for c in menu)
            continue
        if key == "Q02":
            assert not menu
            continue
        if key == "O05":
            assert menu[0]["hints"] == ["1단계", "*"] and "단위료" in menu[0]["source"]
            assert all("+" not in c["hints"] for c in menu)
        wanted = [task["required"]]
        if key == "O08":
            wanted.append(task["allowed"])
            assert len(menu) == 2
        for j, positions in enumerate(wanted):
            span = positions[0] + (".."+positions[-1] if len(positions) > 1 else "")
            item, = [c for c in menu if c["target"] == task["function"] and c["span"] == span]
            assert item["manual"] == (key in ("O05", "O06"))
            folder = t.home/(key+"-"+str(j))
            folder.mkdir()
            dest = folder/"out"
            report = save(args, item, dest)
            assert report["change"]["selected"] == [ids[p] for p in positions]
            assert report["change"]["intent"]["manual"] == item["manual"]
            assert check_copy(t.exe, folder, source, dest/source.name, task, ids) == (True, "verified")
            assert source.read_bytes() == code.encode()
            passed += 1
    return passed


def linked(t):
    request = "가격::차감에서 중간 계산과 마지막 반환을 ‘가격기초’ 함수로 분리해줘."
    args = [*t.tool, SHOP/"가게.omni", "guide", request, "--workspace", DATA,
            "--app-case", "정산/가게.omni", "차액", "99", "9"]
    original = tree(DATA)
    item, = choose(args)
    assert item["target"] == "가격::차감" and not item["manual"]
    report = save(args, item, t.home/"연결")
    assert tree(DATA) == original and report["consumers"]["정산/가게.omni"][0]["value"] == "90"
    run(*args[:-1], "8", "--pick", item["pick"], error="E_STALE")


def compound(t):
    source = SHOP/"가게.omni"
    request = "중간 계산을 「기초」 함수로 분리해줘."
    scope = ["--workspace", DATA, "--app-case", "정산/가게.omni", "주함수",
             "--app-case", "정산/가게.omni", "차액", "3", "7"]
    args = [*t.tool, source, "guide", request, *scope, "--bundle-as", "가격표", "--move-to", "별도"]
    original = tree(DATA)
    choice, = choose(args)
    assert choice["target"] == "가격::차감" and choice["span"] == "2-4"
    dest = t.home/"두앱변경"
    report = save(args, choice, dest)
    assert [r["operation"] for r in report["steps"]] == ["block", "bundle", "move"]
    assert report["steps"][1]["change"]["calls"] == 2
    assert report["steps"][2]["target"] == "가격"
    # The exact command names both the original function and source package.
    # Independent runs allocate fresh IDs for newly created declarations.
    exact = json.loads(run(*t.tool, source, "block", "가격::차감", "중간", "기초",
                           "--then", "bundle", "가격::차감", "가격표",
                           "--then", "move", "가격", "별도", *scope))
    for field in ("before", "changed", "results", "consumers", "consumerLocks"):
        assert exact[field] == report[field]
    for step, explicit in zip(report["steps"], exact["steps"], strict=True):
        for field in ("target", "operation", "results", "consumers"):
            assert step[field] == explicit[field]
    assert report["steps"][0]["change"]["selected"] == exact["steps"][0]["change"]["selected"]
    for field in ("callers", "calls", "fields"):
        assert report["steps"][1]["change"][field] == exact["steps"][1]["change"][field]
    assert set(report["changed"]) == {"가게/가.ons", "가게/나.ons", "가게/가게.lock", "정산/가게.lock"}
    for step in report["steps"]:
        assert [r["value"] for r in step["results"]] == ["[24, 6, 6]"]
        assert [r["value"] for r in step["consumers"]["정산/가게.omni"]] == ["7", "-4"]
    for new in (args[:-2], [*args[:-1], "가격"], [*args, "--fields", "원가", "할인"]):
        run(*new, "--pick", choice["pick"], error="E_STALE")
    # Let two steps succeed and the last one fail before the save prompt.
    failed = t.home/"세단계실패"
    bad = [p for p in args[:-1] if p != "--json"] + ["가격", "--out", failed]
    attempt = subprocess.run(bad, capture_output=True, input="1\n저장\n".encode(), timeout=120)
    assert attempt.returncode and b"E_SAME" in attempt.stderr and not failed.exists()
    assert tree(DATA) == original


def console(t):
    # Real stdin including an invalid choice, an empty line and end-of-file.
    src = DATA/"05-값의출처.omni"
    before = digest(src)
    text = "면적에 필요한 계산 전체를 「치수」 함수로 분리해줘."
    dest = t.home/"인화 사본"
    cmd = [x for x in t.tool if x != "--json"] + [src, "guide", text, "--out", dest]
    for action in ("", "\n", "0\n", "1\n", "1\n아니요\n", "99\n1\n저장\n"):
        result = subprocess.run(cmd, input=action.encode(), capture_output=True, timeout=90)
        out = result.stdout.decode("utf8")
        assert not result.returncode and not result.stderr, (out, result.stderr)
        if "저장\n" in action:
            assert "목록에 있는 번호" in out and "새 사본" in out
            assert run(t.exe, "run", dest/src.name) == "334"
        else:
            assert not dest.exists() and "저장한 사본은 없습니다" in out
        assert digest(src) == before
    run(*cmd, error="E_DESTINATION")
    short = "면적에 필요한 계산 전체를 별도 함수로 분리해줘."
    missing = json.loads(run(*t.tool, src, "guide", short))
    assert missing["field"] == "name" and not missing["choices"] and missing["compilerCalls"] == 0
    name = normalize("NFD", "별도계산")
    complete = subprocess.run([*cmd[:-3], short], input=(name+"\n1\n").encode(), capture_output=True, timeout=90)
    assert not complete.returncode and "별도계산" in complete.stdout.decode("utf8") and not complete.stderr
    run(*t.tool, src, "guide", text, "--new-name", "다른이름", error="E_NAME")


def invalidation(t):
    base = DATA/"05-값의출처.omni"
    src = t.home/"지문.omni"
    src.write_bytes(base.read_bytes())
    text = "가로길이와 세로길이를 「두변」 함수로 분리해줘."
    args = [*t.tool, src, "guide", text]
    choices = choose(args)
    assert {c["target"] for c in choices} == {"인화", "미리보기"}
    first, other = [c["pick"] for c in choices]
    trial = json.loads(run(*args, "--pick", first))
    basis = trial["report"]["basis"]
    out = t.home/"잘못된 사본"
    for method, options, error in [
            (args, [], "--expect"),
            (args, ["--pick", first], "--expect"),
            (args, ["--pick", other, "--expect", basis], "E_STALE"),
            (args, ["--pick", "1", "--expect", basis], "E_STALE"),
            (args, ["--pick", first, "--expect", "0"*64], "E_STALE"),
            (args, ["--pick", first, "--expect", basis, "--case", "인화", "5"], "E_STALE"),
            ([*args[:-1], text+" 반환은 유지해줘."], ["--pick", first, "--expect", basis], "E_STALE")]:
        run(*method, *options, "--out", out, error=error)
        assert not out.exists()
    run(*t.tool, src, "block", "인화", "1-4..1-5", "두변", "--pick", first, error="guide")
    run(*t.tool, src, "guide", text, "--then", "bundle", "인화", "입력값", error="guide")
    src.write_bytes(src.read_bytes()+b"\n")
    run(*args, "--pick", first, "--expect", basis, "--out", out, error="E_STALE")
    assert not out.exists()
    # A real edit between the final preview and the user's response must
    # survive and must invalidate even a fully verified candidate.
    def respond(prompt):
        if "번호" in prompt:
            return "1"
        assert "저장" in prompt
        src.write_bytes(src.read_bytes()+b"\n")
        return "저장"
    with patch("sys.argv", ["guide", str(src), "guide", text, "--exe", str(t.exe), "--out", str(out)]), \
         patch.object(guide, "answer", respond), patch("builtins.print"):
        try:
            refactor.main(refactor.cli())
        except Refusal as exc:
            assert "E_STALE" in str(exc)
        else:
            raise AssertionError("saved after the source changed")
    assert not out.exists() and src.read_bytes() == base.read_bytes()+b"\n\n"


def boundaries(t):
    src = DATA/"05-값의출처.omni"
    for q in ["면적에 필요한 계산을", "표시한 부분을", "내가 선택한 곳을", "가로길이를 남기고 가로길이를",
              "면적에 바로 들어가는 계산과 면적을", "「포장값」을", "재단폭과 면적을"]:
        assert not choose([*t.tool, src, "guide", q+" 「기준」 함수로 분리해줘."]), q
    package = t.home/"이름.ons"
    run(t.exe, "pack", package, src)
    before = digest(package)
    select = [*t.tool, package, "guide", "Move the direct inputs to 면적 into a function named 'edge'."]
    row, = choose(select)
    # A failed provenance check cannot turn a page into a shorter valid menu.
    with patch("sys.argv", ["guide", str(package), "guide", select[-1], "--exe", str(t.exe), "--json"]), \
         patch("refactor_sources.origins", side_effect=Refusal("E_SCOPE inconsistent evidence")), \
         patch("builtins.print"):
        try:
            refactor.main(refactor.cli())
        except Refusal as exc:
            assert str(exc).startswith("E_SCOPE")
        else:
            raise AssertionError("silently skipped a damaged source report")
    report = save(select, row, t.home/"영문")
    assert digest(package) == before and report["results"][0]["value"] == "334"
    assert not row["manual"] and report["change"]["intent"]["feeding"]["mode"] == "direct"
    manual = choose([*t.tool, src, "guide", "곱셈을 「길이」 함수로 떼줘. 세로길이는 유지해줘."])
    assert manual and all(c["manual"] and not re.search(r'상수 "?세로길이', c["source"]) for c in manual)
    many = t.home/"여럿.omni"
    many.write_bytes(("1 함수 주함수\n1-1 출력 정수\n"+"".join(
        f"1-{i} 상수 항목{i} 값:{i}\n" for i in range(2, 20))+"1-20 반환 항목19\n").encode())
    args = [*t.tool, many, "guide", "일부를 「정리」 함수로 분리해줘."]
    first = json.loads(run(*args))
    assert first["status"] == "choose" and first["pages"] == 9 and first["page"] == 1
    last = choose([*args, "--page", "9"])
    assert last[-1]["span"] == "1-17..1-19"
    run(*args, "--page", "10", error="E_PAGE")
    run(*args, "--pick", last[-1]["pick"], error="E_STALE")
    report = save([*args, "--page", "9"], last[-1], t.home/"마지막")
    assert report["results"][0]["value"] == "19"
    env = dict(os.environ, OMNIS_GUIDE_SAMPLE=str(many), OMNIS_GUIDE_RUNNER=str(t.exe))
    script = ("'다음','이전','다음','1' | & ./refactor.ps1 $env:OMNIS_GUIDE_SAMPLE guide "
              "'일부를 「정리」 함수로 분리해줘.' --exe $env:OMNIS_GUIDE_RUNNER")
    view = subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", script],
                          cwd=ROOT, env=env, capture_output=True, timeout=90)
    output = view.stdout.decode("utf8")
    assert not view.returncode and not view.stderr and output.count("2/9") == 2, (output, view.stderr)
    assert "변경 후" in output and "미리보기입니다" in output


def many_functions(t):
    # Reaching page 16 must not launch the native checker for the 90 other
    # consumers, but every visible range must still match the independent oracle.
    source = t.home/"다수.omni"
    lines = ["1 함수 주함수", "1-1 출력 정수", "1-2 반환 계산097(5) + 계산002(5)"]
    for i in range(2, 98):
        lines.extend([f"{i} 함수 계산{i:03}", f"{i}-1 입력 시작 종류:정수", f"{i}-2 출력 정수",
                      f"{i}-3 상수 초깃값 값:시작 + {i}", f"{i}-4 상수 중간값 값:초깃값 * 2",
                      f"{i}-5 상수 합계 값:중간값 + 1", f"{i}-6 반환 합계 + 2"])
    source.write_bytes(("\n".join(lines)+"\n").encode())
    original = digest(source)
    expected = [(f"계산{i:03}", f"{i}-3..{i}-4") for i in range(92, 98)]
    counts = []
    for request in ("초깃값과 중간값을 「준비」 함수로 분리해줘.", "합계에 필요한 계산 전체를 「준비」 함수로 분리해줘."):
        args = [*t.tool, source, "guide", request, "--page", "16"]
        menu = json.loads(run(*args))
        counts.append(menu["compilerCalls"])
        assert menu["page"] == menu["pages"] == 16
        assert [(r["target"], r["span"]) for r in menu["choices"]] == expected
        assert all("합계" in r["after"] and not r["manual"] for r in menu["choices"])
    assert counts[0] <= 5 and counts[1] <= 11, counts
    # Exercise a non-first page with native lookups again at preview and save.
    saved = save(args, menu["choices"][-1], t.home/"마지막함수")
    assert saved["results"][0]["value"] == "224" and saved["target"] == "계산097"
    assert saved["change"]["intent"]["feeding"]["sink"] == "97-5"
    assert digest(source) == original
    return counts


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    with TemporaryDirectory() as tmp:
        suite = Suite(Path(tmp), parser.parse_args().exe.resolve())
        linked(suite)
        compound(suite)
        console(suite)
        invalidation(suite)
        boundaries(suite)
        counts = many_functions(suite)
        print(f"함수 97개 · 마지막 쪽 조회 · 이름 {counts[0]}회, 출처 {counts[1]}회 실행기 호출")
        count = coverage(suite)
        print(f"선택형 함수 분리 검사 통과 · 기존 과제 허용 사본 {count}개, 취소, 판본 변경, 3단계 성공·중단, 두 앱과 정규 패키지 대조")
