"""Exercise input migration against actual linked apps and independent oracles."""
import argparse
from contextlib import ExitStack
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_app_explore import lookup
from check_fold_refactor import reject
from check_linked_sources import APPS, LOCKS, READER, TOOLS, build, link, receipts, sources
from check_linked_units import helper, main
from check_refactor import CLI, Refusal, Suite, digest, refactor, run
from check_target import inspect
from check_upgrade_contracts import lock, package
from check_workspace import tree
from source_fixture import fixed_id, pin
from test_channels import fn


def real_apps(suite):
    home, exe = suite.home, suite.exe
    initial = {p: digest(p) for p in [*sources("편집비용"), READER, *LOCKS.values()]}
    costs = home/"비용.csv"
    costs.write_bytes("결과,재시도,o200k_base\n수정성공,0,4\n보류정답,0,3\n실패,1,5\n".encode())
    bad = home/"잘못된열.csv"
    bad.write_bytes("단가,개수,o200k_base\n1,2,5\n".encode())
    for app in APPS:
        first = sources(app)[0]
        flags = link(app)
        plain = inspect(exe, first, *flags, "--edit-view")
        extra = inspect(exe, first, *flags, "--edit-view", "--input-sites")
        assert extra == inspect(exe, first, *flags, "--edit-view", "--input-sites", "--recheck-libraries")
        for row in extra["editView"]["statements"]:
            row.pop("inputSites", None)
        assert extra == plain
        inspect(exe, first, *flags, "--input-sites", error="E_ARGUMENT")
        detail = lookup(suite, first, "열검사", *flags, "--callers")
        assert detail["inputs"] == ["열들", "열"]
        arity = 3 if app == "정산" else 5
        assert len(detail["incoming"]) == arity
        both = [*flags, "--order", "열", "열들", "--seen", detail["seen"], "--run-memory", "64KiB", "--usage"]
        suite.edit(app+" 직행", first, "reorder", "열검사", *both, "--case", "열검사",
                   '["가","나"]', '"나"', error="E_ENTRY")
        cases = []
        if app == "정산":
            for state in ("확정", "없음"):
                cases += ["--rows-case", "합산시작", "합산누적", "합산완료", "csv", TOOLS/"주문금액.csv",
                          '"단가"', '있음("수량")', '있음("상품")', f'[일치(열:"상태",내용:"{state}")]', "64"]
            cases += ["--rows-case", "합산시작", "합산누적", "합산완료", "csv", bad,
                      '"단가"', '있음("수량")', "없음", "[]", "64"]
        else:
            for path, unit in ((costs, "o200k_base"), (costs, "비용"), (bad, "o200k_base")):
                cases += ["--rows-case", "비용시작", "비용누적", "비용완료", "csv", path, f'"{unit}"', "[]"]
        args = [first, "signature", "열검사", "이름으로열검사", *both, *cases]
        if app == "편집비용":
            suite.edit("한 파일 제한", *args, "--app-file", "열합계.omni", error="E_SCOPE")
        preview = json.loads(run(*suite.tool, *args))
        dest, saved = suite.edit(app+" 변경", *args, "--expect", preview["basis"])
        assert preview["after"] == saved["after"]
        info = saved["change"]
        assert saved["changed"] == sorted({c["file"] for c in detail["incoming"]}) == info["changedSources"]
        assert info["entryContract"]["protectPosition"] and not info["canReorder"]
        assert info["entryContract"]["status"] == "positional"
        assert info["inputs"] == ["열들", "열"] and info["order"] == ["열", "열들"]
        assert info["calls"] == arity and not info["forwardedSites"]
        assert {(r["file"], r["path"]) for r in info["locations"]} == {
            (r["file"], r["position"]) for r in detail["incoming"]}
        assert [r.get("runLimitBytes") for r in saved["results"]] == [None, 65536]*3
        for i, case in enumerate(saved["results"]):
            root = case["result"]["root"]
            fields = root["payload"]["fields"]
            if i >= len(saved["results"])-2:
                missing = "수량" if app == "정산" else "결과"
                assert root["tag"] == "err" and [fields[k]["value"] for k in ("코드", "열이름", "행번호")] == [
                    "E_QUERY_COLUMN", missing, "0"], fields
            elif app == "편집비용" and i >= 2:
                assert root["tag"] == "err" and fields["코드"]["value"] == "E_COST_UNIT"
            elif app == "편집비용":
                assert fields["수정당"]["payload"]["value"] == "12"
            elif i < 2:
                assert fields["총합"]["payload"]["value"] == "13/10"
            else:
                assert fields["총합"]["tag"] == "none"
        after, before = (home/(app+suffix+".obc") for suffix in ("사본", "원본"))
        build(exe, app, before, True)
        opts = [dest/v.name if isinstance(v, Path) else v for v in flags]
        run(exe, "build", dest/first.name, after, *opts, "--expect-inputs", info["inputKeys"]["after"])
        assert receipts(exe, before, home) == receipts(exe, after, home)
        for col, needle in (("나", "성공(2)"), ("다", "E_QUERY_COLUMN")):
            old = ["열검사", "--arg", '["가","나"]', "--arg", f'"{col}"']
            value = run(exe, "run", before, *old)
            assert needle in value and run(exe, "run", after, *old) == value
            assert run(exe, "run", after, "이름으로열검사", "--arg", f'"{col}"', "--arg", '["가","나"]') == value
        assert all(digest(p) == d for p, d in initial.items())
        print("입력 변경 ·", app, "기존 명령행 유지, 앱 호출", arity, "곳 이전, 기본·64KiB와 잘못된 열 확인")


def listed_apps(suite):
    root = TOOLS.parents[1]
    app = root/"선별고객.omapp"
    name = "검색::모두맞음"
    review = json.loads(run(*suite.tool, app, "explore", name, "--callers"))
    query = ['["고객","결제"]', '[["3","승인"],["2","대기"],["1","승인"]]',
             '[검색::정확히(개수:2,조건들:[검색::일치(열:"결제",내용:"승인")])]']
    args = ["--order", "검사표", "행", "--seen", review["seen"], "--run-memory", "64KiB",
            "--case", "검색::주함수", *query]
    suite.edit("목록 공개 순서", app, "reorder", name, *args, error="E_ENTRY")
    request = [app, "signature", name, "검사표대조", *args]
    suite.edit("목록 범위 밖", *request, "--app-file", "조건찾기.omni", error="E_SCOPE")
    preview = json.loads(run(*suite.tool, *request))
    dest = suite.home/"검색 사본"
    saved = json.loads(run(*suite.tool, *request, "--out", dest, "--expect", preview["basis"]))
    assert tree(dest) == saved["after"] == preview["after"]
    assert all(digest(root/file) == h for file, h in saved["before"].items())
    info = saved["change"]
    assert saved["changed"] == info["changedSources"] == [
        "examples/data/선별고객.omni", "src/tools/조건찾기.omni", "src/tools/표누적.omni"]
    assert info["inputKeys"]["before"] == review["inputKey"] != info["inputKeys"]["after"]
    assert info["retainedEntry"] and info["calls"] == 4
    assert saved["runMemory"] == "64KiB" and [r["value"] for r in saved["results"]] == ["성공([1, 3])"]
    for path in (app, dest/app.name):
        assert run(suite.exe, "run", "--inputs", path, "검색::주함수",
                   "--arg", query[0], "--arg", query[1], "--arg", query[2]) == "성공([1, 3])"
    assert info["sourcePath"] == "src/tools/조건찾기.omni"
    assert {(r["sourcePath"], r["path"]) for r in info["locations"]} == {
        ("src/tools/조건찾기.omni", "7-13-5-2"), ("src/tools/표누적.omni", "11-9-2"),
        ("src/tools/표누적.omni", "15-4"), ("examples/data/선별고객.omni", "504-4")}
    old = ['["3","승인"]', '[검색::검사칸(위치:2,내용:"승인")]']
    for entry, order in ((name, old), ("검색::검사표대조", old[::-1])):
        assert run(suite.exe, "run", "--inputs", dest/app.name, entry,
                   "--arg", order[0], "--arg", order[1]) == "참"
    suite.edit("목록 예전 판본", dest/app.name, *request[1:], error="E_STALE")

    # Two calls on the same line must both survive the private signature change.
    data = suite.home/"자료.json"
    data.write_bytes(b'[{"b":true,"a":23.50},{"a":null,"b":false}]')
    csv = b'"b","a"\r\n"true","23.50"\r\n"false","null"\r\n'
    plan = json.loads(run(*suite.tool, root/"표가져오기.omapp", "reorder", "JSON::바이트",
                          "--app-file", "자료.omni", "--order", "위치", "원문",
                          "--stream-case", "쉼표자료시작", "표가져오기", "표가져오기완료", data))
    assert plan["changed"] == ["src/stdlib/json/자료.omni"]
    locations = plan["change"]["locations"]
    expected = {"숫자": ["201-6-1", "202-5", "202-6", "202-7", "202-8", "202-9-1-2"],
                "문자열": ["107-4", "107-4"], "읽기": ["22-5-2-1", "33-6-1-2-1"]}
    assert sorted((r["sourcePath"], r["path"]) for r in locations) == sorted(
        (f"src/stdlib/json/{name}.omni", path) for name, paths in expected.items() for path in paths)
    assert plan["results"][0]["result"]["plan"]["outputSha256"] == sha256(csv).hexdigest()
    print("목록 입력 변경 · 검색 모듈의 호출 4곳 이전, JSON 내부 함수의 이름 붙인 호출 10곳 보존")


def shared_app(suite):
    home, exe = suite.home, suite.exe
    sample = TOOLS.parents[1]/"키검색.omapp"
    detail = json.loads(run(*suite.tool, sample, "explore", "숫자로::찾기", "--callers"))
    assert [(row["target"], row["inputTypes"]["찾을값"]) for row in detail["instances"]] == [
        ("숫자로::찾기", "integer"), ("글자로::찾기", "text")]
    args = [sample, "signature", "글자로::찾기", "키우선", "--order", "찾을값", "자료",
            "--case", "글자로::찾기", '[글자색인::자리(키:"가",순번:2)]', '"가"',
            "--case", "숫자로::찾기", "[]", 7]
    preview = json.loads(run(*suite.tool, *args, "--seen", detail["seen"]))
    assert preview["changed"] == ["src/stdlib/relations/첫항목.omni"]
    assert [r["value"] for r in preview["results"]] == ['있음(글자색인::자리(키: "가", 순번: 2))', "없음"]
    assert all(item["entryContract"]["protectPosition"] for item in
               [preview["change"], *preview["change"]["alsoChanged"]])

    # The same file is compiled three times. Two modules have identical
    # concrete types, so an accidental call to the wrong one can still work.
    folder = home/"shared"
    folder.mkdir()
    app, caller, common = folder/"앱.omapp", folder/"사용.omni", folder/"조회.omni"
    app.write_bytes(("omnis-inputs/1\n원문 사용.omni\n구체화 첫 T=정수 조회.omni\n"
                     "구체화 둘 T=글자 조회.omni\ninstance 셋 T=정수 조회.omni\n").encode())
    caller.write_bytes(('1 함수 숫자결과\n1-1 출력 정수\n'
                        '1-2 반환 첫::고르기(왼쪽:셋::고르기(왼쪽:11,오른쪽:7),오른쪽:20)+첫::경유(왼쪽:4,오른쪽:5)\n'
                        '2 함수 문구결과\n2-1 출력 글자\n'
                        '2-2 반환 둘::고르기(왼쪽:"x",오른쪽:둘::경유(왼쪽:"y",오른쪽:"z"))\n').encode())
    source = """1 함수 고르기
1-1 입력 왼쪽 종류:`?T`
1-2 입력 오른쪽 종류:`?T`
1-3 출력 `?T`
1-4 loop mode:times count:1
1-4-1 loop mode:times count:1
1-4-1-1 if value:true
1-4-1-1-1 then
1-4-1-1-1-1 continue target:"1-4"
1-4-1-1-2 else
1-4-1-1-2-1 break
1-5 상수 복사본 값:list<`?T`>.of(왼쪽)
1-6 반환 왼쪽
2 함수 경유
2-1 입력 왼쪽 종류:`?T`
2-2 입력 오른쪽 종류:`?T`
2-3 출력 `?T`
2-4 반환 고르기(왼쪽:왼쪽,오른쪽:오른쪽)
"""
    common.write_bytes(source.replace("\n", "\r\n").encode("utf-8-sig"))
    before = tree(folder)
    review = json.loads(run(*suite.tool, app, "explore", "첫::고르기", "--callers"))
    assert [len(i["incoming"]) for i in review["instances"]] == [2, 2, 2]
    cases = ["--case", "숫자결과", "--case", "문구결과"]
    request = [app, "signature", "첫::고르기", "선택도우미", "--order", "오른쪽", "왼쪽", *cases]
    suite.edit("공유 원문 한정", *request, "--app-file", "첫@조회.omni", error="E_SCOPE")
    suite.edit("공유 원문 미검토", *request, error="E_SCOPE")
    sequence = [*request, "--then", "extract", "둘::선택도우미", "@return", "값읽기"]
    planned = json.loads(run(*suite.tool, *sequence))
    dest, saved = suite.edit("공유 원문 사본", *sequence, "--expect", planned["basis"])
    assert saved["after"] == planned["after"] and saved["changed"] == [caller.name, common.name]
    for step in saved["steps"]:
        assert [item["module"] for item in step["change"]["sharedSources"][common.name]] == ["첫", "둘", "셋"]
    assert [r["value"] for r in saved["results"]] == ["15", '"x"']
    raw = (dest/common.name).read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\n" not in raw.replace(b"\r\n", b"")
    assert b'continue target:"3-4"' in raw and raw.count(b"`?T`") == source.count("`?T`")+5
    for name, value, second in (("첫", "9", "4"), ("둘", '"문구"', '"다름"'), ("셋", "10", "2")):
        for fn, pair in (("고르기", (value, second)), ("선택도우미", (second, value))):
            assert run(exe, "run", "--inputs", dest/app.name, name+"::"+fn,
                       "--arg", pair[0], "--arg", pair[1]) == value.strip('"')
    assert before == tree(folder)
    # A shared private function and both generated helpers must remain
    # callable from each instance's own wrapper only.
    original, template = caller.read_bytes(), common.read_bytes()
    caller.write_bytes(original.replace("::고르기".encode(), "::경유".encode()))
    common.write_bytes(template.replace("1 함수 고르기".encode(), "1 함수 고르기 범위:모듈".encode()))
    private_plan = json.loads(run(*suite.tool, *sequence))
    assert private_plan["basis"] != planned["basis"]
    private_dest, saved = suite.edit("공유 원문 내부 함수", *sequence, "--expect", private_plan["basis"])
    assert [r["value"] for r in saved["results"]] == ["15", '"x"']
    assert saved["changed"] == [common.name]
    assert (private_dest/common.name).read_bytes().count(b"visibility:module") == 2
    for module in ("첫", "둘", "셋"):
        for name in ("고르기", "선택도우미", "값읽기"):
            run(exe, "run", "--inputs", private_dest/app.name, module+"::"+name, error="E_VISIBILITY")
    caller.write_bytes(original)
    common.write_bytes(template)
    assert before == tree(folder)
    # Inject edits that preserve every current answer and the concrete
    # types. Neither changing the callee nor freezing T may pass review.
    app.write_bytes(app.read_bytes().replace("T=글자".encode(), "T=정수".encode()))
    caller.write_bytes(caller.read_bytes().replace("글자".encode(), "정수".encode())
                       .replace(b'"x"', b'23').replace(b'"y"', b'24').replace(b'"z"', b'25'))
    suite.edit("공유 원문 판본", *sequence, "--expect", planned["basis"], error="E_STALE")
    equal_before = tree(folder)
    with patch.object(sys, "argv", list(map(str, [CLI, *request, "--exe", exe]))):
        parsed = refactor.cli()
    for file, old, wrong in ((caller, "셋::선택도우미", "첫::선택도우미"),
                             (common, "list<`?T`>.of", "list<integer>.of"),
                             (common, "3-1 입력 오른쪽 종류:`?T`", "3-1 입력 오른쪽 종류:정수")):
        class WrongShared(refactor.Project):
            def execute(self, directory, image):
                if directory == self.after:
                    path = directory/file.name
                    raw = path.read_bytes()
                    assert raw.count(old.encode()) == 1
                    path.write_bytes(raw.replace(old.encode(), wrong.encode()))
                    self.generated[file.name] = digest(path)
                    for entry, result in (("숫자결과", "15"), ("문구결과", "23")):
                        assert run(exe, "run", "--inputs", directory/app.name, entry) == result
                return super().execute(directory, image)

        with TemporaryDirectory(dir=home) as tmp, ExitStack() as handles:
            try:
                WrongShared(parsed, Path(tmp), handles=handles).verify()
            except Refusal as error:
                assert "E_INVERSE" in str(error), error
            else:
                raise AssertionError(wrong)
    assert tree(folder) == equal_before
    print("공유 원문 편집 · 자료형 세 조합, 호출 6곳, 두 단계, 중첩 반복과 원본 보존")


def function_slots(suite):
    exe, folder = suite.exe, suite.home/"callbacks"
    folder.mkdir()
    app, main, body = (folder/n for n in ("앱.omapp", "계산.omni", "공유.omni"))
    spec = "omnis-inputs/1\n원문 계산.omni\n구체화 경로 전달()=연산::하나,반영()=연산::하나 공유.omni\n"
    app.write_bytes(spec.encode())
    main.write_bytes(("1 함수 하나 모듈:연산 범위:패키지\n1-1 입력 수 종류:정수\n1-2 출력 정수\n1-3 반환 수+1\n"
                      "2 함수 둘 모듈:연산 범위:패키지\n2-1 입력 수 종류:정수\n2-2 출력 정수\n2-3 반환 수*2\n"
                      "3 함수 주함수\n3-1 출력 정수\n3-2 반환 경로::적용(7)\n").encode())
    nested = "`?반영`(`?전달`(원래))"
    text = "1 함수 적용\n1-1 입력 원래 종류:정수\n1-2 출력 정수\n1-3 반환 "+nested+"\n"
    body.write_bytes(text.encode())
    before = tree(folder)
    request = [app, "extract", "경로::적용", "@return", "변경", "--case", "주함수"]
    dest, report = suite.edit("함수 연결 보존", *request)
    assert report["results"][0]["value"] == "9" and nested.encode() in (dest/body.name).read_bytes()

    class Swap(refactor.Project):
        def execute(self, directory, image):
            if directory == self.after:
                path = directory/body.name
                data = path.read_bytes()
                assert data.count(nested.encode()) == 1
                path.write_bytes(data.replace(nested.encode(), "`?전달`(`?반영`(원래))".encode()))
                self.generated[body.name] = digest(path)
                assert run(exe, "run", "--inputs", directory/app.name, "주함수") == "9"
            return super().execute(directory, image)

    # Both bindings still used, same concrete IDs, same output. Rebinding
    # just one later would reveal the otherwise invisible swap.
    reject(suite, Swap, request, "E_INVERSE", "함수 선택")
    assert before == tree(folder)
    key = json.loads(run(exe, "check-target", "--inputs", app, "--json"))["inputKey"]
    app.write_bytes(spec.replace("전달()=연산::하나", "전달()=연산::둘").encode())
    suite.edit("옛 함수 연결", *request, "--expect", report["basis"], error="E_STALE")
    image, target = folder/"목표.obc", folder/"목표.elf"
    run(exe, "build", "--inputs", app, image, "--expect-inputs", key, error="E_INPUT_SOURCE")
    assert not image.exists()
    run(exe, "build", "--inputs", app, image)
    run(exe, "build", image, target, "--from-obc", "--rv64", "주함수")
    assert run(exe, "run", image, "주함수") == run(exe, "run-rv64", target) == "15"
    # Even identical source, arity and types can select different callees.
    app.write_bytes((spec + "instance 앞 전달()=연산::둘,반영()=연산::하나 공유.omni\n"
                     "instance 뒤 전달()=연산::하나,반영()=연산::둘 공유.omni\n").encode())
    mixed = folder/"혼합.obc"
    run(exe, "build", "--inputs", app, mixed)
    for module, value in (("경로", "9"), ("앞", "15"), ("뒤", "16")):
        assert run(exe, "run", mixed, module+"::적용", "--arg", 7) == value
    app.write_bytes(spec.encode())

    same = "2 함수 `?전달`\n2-1 입력 n 종류:정수\n2-2 출력 정수\n2-3 반환 n\n"
    for invalid in (text + same, text + "2 묶음 `?전달`\n2-1 칸 n 종류:정수\n",
                    text.replace("`?전달`", "연산::`?전달`"),
                    text.replace("`?전달`", f'`?전달`@"{fixed_id("other")}"')):
        body.write_bytes(invalid.encode())
        run(exe, "run", "--inputs", app, "주함수", error="E_INPUT_BINDING")
    # With no matching function slot the quoted name is still a normal function.
    body.write_bytes((text+same).encode())
    app.write_bytes(spec.replace("전달()=연산::하나,", "").encode())
    assert run(exe, "run", "--inputs", app, "주함수") == "8"
    suite.edit("연결된 호출 덮기", TOOLS.parents[1]/"누적.omapp", "signature", "좌표::이동", "보조",
               "--order", "이전", "항목", "--case", "이동결과::누적", 11, "[2,3]", error="E_SCOPE 함수 빈칸")
    print("함수 연결 편집 · 분리, 동일 대상 교환 거절, 판본과 이름 충돌, 기계어 결과 일치")


def anchor_sources(suite):
    from check_call_inputs import child
    from check_transactions import ROWS, SRC, CHANNEL, LIVE
    home, exe = suite.home, suite.exe
    split = [ROWS, "anchor", LIVE, "--source", SRC, "--source", CHANNEL]
    preview = json.loads(run(*suite.tool, *split))
    dest, report = suite.edit("기준 연결", *split, "--expect", preview["basis"])
    assert preview == report and not report["results"]
    assert (dest/LIVE.name).read_bytes() == LIVE.read_bytes()
    assert report["change"]["preserved"] == len(json.loads(LIVE.read_bytes())["nodes"])
    run(exe, "pack", home/"again.ons", *(dest/p.name for p in (CHANNEL, ROWS, SRC)))
    assert (home/"again.ons").read_bytes() == LIVE.read_bytes()

    # Mixed line endings, sparse paths, a partial pin, a second-file header,
    # and two different functions with the same name and return value.
    first, second, lib = home/"앞.omni", home/"둘.omni", home/"작게.ons"
    uid = fixed_id("first")
    text = (f'\ufeff1-20 반환 값:(\r\n  가::계산()\r\n)\r\n\r\n1 함수 주함수 @id:"{uid}"\r\n1-10 출력 정수\r\n')
    first.write_bytes(text.encode())
    second.write_bytes((f'@package "{fixed_id("pair")}" {{"keep":true}}\n'
                        '1 함수 계산 모듈:가 범위:공개\n1-1 출력 정수\n1-2 반환 7+0\n'
                        '2 함수 계산 모듈:나 범위:공개\n2-1 출력 정수\n2-2 반환 7+0\n').encode())
    run(exe, "pack", lib, first, second)
    inputs = {p: p.read_bytes() for p in (first, second, lib)}
    args = [first, "anchor", lib, "--source", second, "--then", "extract", "가::계산", "반환", "계산부", "--case", "주함수"]
    preview = json.loads(run(*suite.tool, *args))
    approve = ["--expect", preview["basis"]]
    suite.edit("미검토", *args, error="E_STALE")
    dest, report = suite.edit("편집 연결", *args, *approve)
    assert preview["revisionTemporary"] and not report["revisionTemporary"]
    assert report["change"] == dict(preserved=9, added=8) and report["results"][0]["value"] == "7"
    old, new = [json.loads(p.read_bytes()) for p in (lib, dest/lib.name)]
    assert old["packageId"] == new["packageId"] and new["extensions"]["keep"] is True
    assert old["revision"] != new["revision"] == report["afterRevision"]
    assert {n["id"] for n in old["nodes"]} < {n["id"] for n in new["nodes"]}
    assert (dest/first.name).read_bytes().splitlines(keepends=True)[0:2] == text.encode().splitlines(keepends=True)[0:2]
    first.write_bytes(text.replace("가::", "나::").encode())
    run(exe, "build", first, home/"wrong.obc", "--source", second)
    assert run(exe, "run", home/"wrong.obc", "주함수") == "7"
    run(*suite.tool, *args, error="E_ANCHOR")
    suite.edit("검토 뒤 변경", *args, *approve, error="E_STALE")
    first.write_bytes(text.replace(uid, fixed_id("wrong")).encode())
    run(*suite.tool, *args, error="E_ID")
    first.write_bytes(inputs[first])

    # Neither altered source bytes nor a valid but different extension may
    # be approved just because the checked calls return the expected value.
    original = refactor.Project.run
    for kind, code in (("source", "E_STALE"), ("extension", "E_INVERSE")):
        def changed(project, op, *params, **kwargs):
            result = original(project, op, *params, **kwargs)
            if op == "pack" and params[0].name == lib.name:
                path = params[0]
                if kind == "source" and path.parent == project.after:
                    (path.parent/first.name).write_bytes(inputs[first])
                if kind == "extension" and path.parent != project.after:
                    doc = json.loads(path.read_bytes())
                    doc["extensions"]["keep"] = 1
                    path.write_bytes(refactor.serialize(doc))
            return result

        out = home/("tamper-" + kind)
        argv = [CLI, *args, *approve, "--out", out, "--exe", exe]
        with patch.object(sys, "argv", list(map(str, argv))), patch.object(refactor.Project, "run", changed):
            try:
                refactor.main(refactor.cli())
            except Refusal as error:
                assert code in str(error) and not out.exists(), error
            else:
                raise AssertionError(kind)
    assert all(p.read_bytes() == data for p, data in inputs.items())

    # Only aligned task histories match across this reorder. Compare raw
    # records against the package belonging to the same revision.
    program = child("some(0)", False)
    cut = program.index("4 function")
    worker, caller, lib = home/"take.omni", home/"entry.omni", home/"tasks.ons"
    worker.write_bytes(program[:cut].encode())
    caller.write_bytes(program[cut:].encode())
    run(exe, "pack", lib, worker, caller)
    run_args = [worker, "anchor", lib, "--then", "reorder", "take0", "--source", caller,
                "--order", "h", "w", "n", *(f"p{i}" for i in range(13)), "--task-case", "main"]
    result = json.loads(run(*suite.tool, *run_args))
    assert [r["value"] for r in result["results"]] == ["성공(성공(423))"] * 2
    print("원문 ID · 분할 원문 재포장, 동명 참조와 사본 변조 거절, 함수 분리와 작업 입력 순서 변경")


def private(suite):
    home = suite.home
    first, other = home/"use.omni", home/"worker.omni"
    src = fn(1, "diff module:Calc visibility:module", [("x","integer"), ("y","integer")],
             "integer", ["return x-y"]).replace("1-2 ", "1-5 ").replace("1-3 ", "1-7 ").replace("1-4 ", "1-8 ")
    caller = fn(2, "use module:Calc visibility:public", [], "integer",
                ["return diff(y:3,x:11) - diff(x:5,y:4)"])
    first.write_bytes((main("Calc::use()")+caller).encode())
    for pinned in (False, True):
        suffix = "표" if pinned else "원문"
        text = pin(src, "work", 2, False) if pinned else src
        raw = b"\xef\xbb\xbf" + text.rstrip().replace("\n","\r\n").encode()
        other.write_bytes(raw)
        entry = fixed_id("work/2/1") if pinned else "Calc::diff"
        query = lookup(suite, first, entry, "--source", other, "--app-file", other.name, "--callers")
        assert query["incoming"][0]["calls"] == 2
        args = [first, "reorder", entry, "--source", other, "--app-file", other.name, "--seen", query["seen"],
                "--case", "main", "--order", "y", "x", "--no-growth"]
        dest, result = suite.edit("내부"+suffix, *args)
        info = result["change"]
        assert info["entryContract"]["status"] == "module-only"
        assert info["order"] == ["y","x"] and len(info["locations"]) == 2
        assert result["changed"] == [other.name] and result["results"][0]["value"] == "7"
        assert (dest/first.name).read_bytes() == first.read_bytes()
        expected = raw.split(b"\r\n")
        expected[1], expected[2] = b"1-1 "+expected[2][4:], b"1-5 "+expected[1][4:]
        assert (dest/other.name).read_bytes() == b"\r\n".join(expected)
        suite.edit("중복"+suffix, *args[:-3], "x","x", error="E_SIGNATURE")
    print("내부 입력 재배치 · 간격 있는 번호, 고정 ID, 다른 파일의 두 호출과 계산 순서, BOM·줄바꿈 유지")


def drop(suite):
    home = suite.home
    first, other = home/"main.omni", home/"legacy.omni"
    args = [("head", "text"), ("x", "integer"), ("mark", "integer"), ("y", "integer"), ("tail", "integer")]
    body = fn(1, "price", args, "integer", ["return x - y"])
    other.write_bytes(body.encode())
    safe = 'price(head:"(,)",x:12,mark:7,\n    y:5,tail:(9))'
    nested = f'price(x:{safe},y:3,mark:2,head:"price(,)",tail:9)'
    risk = 'price(head:"ok",x:3,mark:1,y:1,tail:work())'
    first.write_bytes((main(nested+" + "+risk) + fn(2, "work", [], "integer", ["return 42"])).encode())
    opts = ["--source", other, "--case", "main"]
    edit = [first, "signature", "price", "core", *opts, "--drop", "mark", "tail", "head", "--order", "y","x"]
    dest, saved = suite.edit("입력 제거", *edit)
    info = saved["change"]
    assert saved["results"][0]["value"] == "6" and info["calls"] == 2 and len(info["forwardedSites"]) == 1
    text = (dest/first.name).read_text(encoding="utf8")
    assert risk in text and text.count("core(") == 2 and "price(,)" not in text
    assert text.count("\n") == first.read_text(encoding="utf8").count("\n")
    suite.edit("사용 중", first, "signature", "price", "core", *opts, "--drop", "x", error="E_USED")
    suite.edit("옛 지문", *edit[:-2], "x","y", "--expect", saved["basis"], error="E_STALE")

    # Do not erase a failing argument on an unexecuted branch.
    source = main("price(head:\"keep\",x:12,mark:1,y:5,tail:0)") + fn(
        2, "bad", [], "integer", ['return price(head:"x",x:3,mark:1,y:1,tail:1%0)'])
    first.write_bytes(source.encode())
    dest, saved = suite.edit("실패 계산", *edit)
    assert len(saved["change"]["forwardedSites"]) == 1
    for folder in (home, dest):
        image = folder/"check.obc"
        run(suite.exe, "build", folder/first.name, image, "--source", folder/other.name)
        run(suite.exe, "run", image, "bad", error="E_ZERO_DIVIDE")
    print("입력 제거 · 첫·중간·마지막과 중첩 호출, 사용 중인 입력 거절, 미사용 입력을 계산하는 도중의 실패 보존")


def single_order(suite, links):
    # Two possible failures reveal evaluation order. A discarded value
    # can also fail, so its caller must still use the original entry.
    app = suite.home/"순서.omni"
    params = [("x", "integer"), ("y", "integer"), ("tag", "integer")]
    app.write_bytes((main("price(x:13,y:4,tag:0)") +
                     fn(2, "first", [], "integer", ["return 1%0"]) +
                     fn(3, "second", [], "integer", ["return 2%0"]) +
                     fn(4, "price", params, "integer", ["return x-y"]) +
                     fn(5, "calls", [], "integer", ["return price(x:first(),y:second(),tag:0)"]) +
                     fn(6, "dropped", [], "integer", ["return price(x:5,y:7,tag:second())"])).encode())
    dest, report = suite.edit("계산 순서", app, "extract", "price", "@return", "diff",
                              "--then", "signature", "price", "core", "--order", "y", "x", "--drop", "tag",
                              *links, "--case", "main")
    first, second = report["steps"]
    assert first["change"]["inputKeys"]["after"] == second["change"]["inputKeys"]["before"]
    assert second["change"]["forwardedSites"] == ["$0/6-2"] and report["changed"] == [app.name]
    assert report["results"][0]["value"] == "9"
    assert "core(x:first(),y:second())" in (dest/app.name).read_text(encoding="utf8")
    for folder in (suite.home, dest):
        image = folder/"순서.obc"
        run(suite.exe, "build", folder/app.name, image, *links)
        run(suite.exe, "run", image, "calls", error="순서.omni:6 [2-2] E_ZERO_DIVIDE")
        run(suite.exe, "run", image, "dropped", error="순서.omni:9 [3-2] E_ZERO_DIVIDE")
    print("한 원문 입력 · 첫 실패와 제거할 값의 실패 위치 보존, 잘못된 동명 함수 선택 거절")


def fixed(suite, links):
    first, other = suite.home/"client.omni", suite.home/"score.omni"
    def uid(path):
        return fixed_id("fees/1/"+path)
    params = [("x","integer"),("y","integer")]
    price = fn(4, "fee module:L visibility:public", params, "integer", ["return x-y"])
    price = price.replace("x-y", f'x@"{uid("4-1")}"-y@"{uid("4-2")}"')
    alternate = fn(5, "fee module:R visibility:public", params, "integer", ["return x-y"])
    other.write_bytes(pin(price+alternate, "fees", 1, False).replace("\n","\r\n").encode())
    left = f'L::fee@"{uid("4")}"(y@"{uid("4-2")}":2,x@"{uid("4-1")}":9)'
    right = "R::fee(y:2,x:9)"
    caller = main("LEFT + "+right).replace("LEFT", left)
    first.write_bytes(b"\xef\xbb\xbf"+pin(caller, "fees", 0, False).encode())
    flags = ["--source", other, "--order","y","x","--case","main"]
    suite.edit("두 함수",first, "signature","fee","compute", *flags, error="E_AMBIGUOUS")
    dest, report = suite.edit("기존 ID",first, "signature",uid("4"),"compute", *flags)
    info = report["change"]
    assert info["preservedIds"] == 13 and info["addedIds"] == 5 and info["calls"] == 1
    assert report["results"][0]["value"] == "14"
    assert info["helper"] == "L::compute" and info["functionId"] == uid("4")
    text = (dest/first.name).read_bytes()
    assert text.startswith(b"\xef\xbb\xbf") and right.encode() in text and info["helperId"].encode() in text
    data = (dest/other.name).read_bytes()
    assert b"\n" not in data.replace(b"\r\n",b"")
    view = inspect(suite.exe, dest/first.name, "--source",dest/other.name,"--edit-view")["editView"]
    rows = {r["node"]["id"]: r for r in view["statements"]}
    assert all(uid("4"+i) in rows for i in ("","-1","-2","-3","-4"))
    assert rows[uid("4-4")]["path"] != "4-4" and rows[uid("4-1")]["path"] == "4-1"
    # Both declarations give 7. A wrong selection still produces 14 and
    # even a perfect inverse of the wrong edit would agree with its plan.
    app = suite.home/"locked.omni"
    app.write_bytes(first.read_bytes()+other.read_bytes())
    args = [app, "signature", uid("4"), "compute", *links, "--app-file", app.name, *flags[2:]]
    saved, single = suite.edit("한 원문 고정", *args)
    assert single["results"] == report["results"] and single["changed"] == [app.name]
    assert single["change"]["helper"] == "L::compute"
    assert single["change"]["functionId"] == uid("4") and right.encode() in (saved/app.name).read_bytes()

    def wrong(a, rows, doc):
        return next(n for n in doc["nodes"] if n["id"] == uid("5"))

    with patch.object(refactor.refactor_app.Application, "select", staticmethod(wrong)):
        reject(suite, refactor.Project, args, "E_SCOPE")
        reject(suite, refactor.Project, [app, "signature", "L::fee", *args[3:]], "E_SCOPE")
    suite.edit("없는 별명", app, "signature", "Wrong::fee", *args[3:], error="E_ALIAS")
    suite.edit("범위 밖 입력", app, "signature", "A::make", *args[3:], error="E_SCOPE")
    print("고정 입력 · 선언과 본문 ID 유지, 다른 모듈의 동명 호출 보존, 바뀐 입력·호출·읽기 참조 재검사")


def guards(suite):
    home, exe = suite.home, suite.exe
    first, second = home/"run.omni", home/"diff.omni"
    first.write_bytes((main("both(a:8,b:8)") + fn(2, "both", [("a","integer"), ("b","integer")],
                                                 "integer", ["return diff(x:a,y:b)"])).encode())
    second.write_bytes(fn(1, "diff", [("x","integer"), ("y","integer")], "integer", ["return x-y"]).encode())
    params = [first, "signature", "diff", "converted", "--source", second,
              "--order", "y", "x", "--case", "main"]
    suite.edit("기본 입구", *params[:3], "주함수", *params[4:], error="E_ENTRY")
    suite.edit("전달 비용", *params, "--case", "diff", 8, 8, "--no-growth", error="E_GROWTH")
    opts = [CLI, *params, "--exe", exe, "--out", home/"wrong"]
    with patch.object(sys, "argv", list(map(str, opts))):
        args = refactor.cli()

    class WrongInput(refactor.Project):
        def execute(self, directory, image):
            if directory == self.after:
                p = directory/first.name
                original = p.read_bytes()
                swapped = original.replace(b"x:a,y:b", b"x:b,y:a")
                assert swapped != original
                p.write_bytes(swapped)
                self.generated[p.name] = digest(p)
                other = self.work/"other.obc"
                run(exe, "build", p, other, "--source", directory/second.name)
                assert run(exe, "run", other, "main") == "0"
                assert run(exe, "run", other, "both", "--arg", 9, "--arg", 3) == "-6"
            return super().execute(directory, image)

    with TemporaryDirectory(dir=home) as tmp:
        try:
            WrongInput(args, Path(tmp)).verify()
        except Refusal as error:
            assert "E_INVERSE" in str(error) and not args.out.exists(), error
        else:
            raise AssertionError("equal-valued wrong argument order passed")
    seen = lookup(suite, first, "diff", "--source", second)["seen"]
    first.write_bytes(main("diff(x:10,y:3)").encode())
    suite.edit("다른 호출", *params, "--seen", seen, error="E_STALE")
    dest, saved = suite.edit("두 단계", *params, "--then", "extract", "converted", "@return", "amount")
    assert saved["results"][0]["value"] == "7" and b"amount(" in (dest/second.name).read_bytes()
    dest, saved = suite.edit("세 단계", first, "extract", "diff", "@return", "valueOf",
                             "--then", "extract", "valueOf", "@return", "inner",
                             "--then", "signature", "diff", "converted", *params[4:])
    assert saved["results"][0]["value"] == "7" and b"converted(" in (dest/first.name).read_bytes()
    print("입력 변경 보호 · 결과가 같은 입력 교환, 기본 입구 충돌, 비용 증가와 판본 변경 거절, 두·세 단계 사본 확인")


def positions(suite):
    home, exe = suite.home, suite.exe
    first, lib = home/"divide.omni", home/"ratio.omni"
    first.write_bytes(main("ratio(n:3,d:2)", "rational").encode())
    lib.write_bytes(fn(1, "ratio", [("n","integer"),("d","integer")], "rational", ["return n/d"]).encode())
    dest, report = suite.edit("오류 위치", first, "signature", "ratio", "divide", "--source", lib,
                              "--case", "main", "--order", "d", "n")
    moved, = report["change"]["moved"]
    assert moved == dict(file=lib.name,before=["1-4",5],after=["2-4",10])
    for step, folder in (("before",home),("after",dest)):
        image = folder/"divide.obc"
        run(exe, "build", folder/first.name, image, "--source", folder/lib.name)
        path, line = moved[step]
        run(exe, "run", image, "ratio", "--arg", 1, "--arg", 0,
            error=f'{lib.name}:{line} [{path}] E_ZERO_DIVIDE')

    starting = fn(2, "begin", [], "result<result<integer,task_reason<text>>,task.start_error>",
                  ["const h value:propagate(task.start(worker(a:3,b:4),128))", "return ok(task.wait(h))"])
    first.write_bytes((main("7")+starting).encode())
    lib.write_bytes(fn(1, "worker", [("a","integer"),("b","integer")],
                       "result<integer,text>", ["return ok(a-b)"]).encode())
    suite.edit("작업 입구", first, "signature", "worker", "job", "--source", lib,
               "--case", "main", "--order", "b", "a", error="E_EFFECT")
    print("입력 변경 위치 · 기존 입구에서 발생한 실제 나눗셈 오류를 옮긴 본문까지 추적, 작업 시작 호출 거절")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="om-app-inputs-") as tmp:
        suite = Suite(Path(tmp), args.exe.absolute())
        real_apps(suite)
        listed_apps(suite)
        shared_app(suite)
        function_slots(suite)
        anchor_sources(suite)
        private(suite)
        lib = package(suite.exe, suite.home, "record", helper(1))
        links = ["--lock", lock(suite.exe, lib), "--library", lib]
        fixed(suite, links)
        single_order(suite, links)
        drop(suite)
        guards(suite)
        positions(suite)
