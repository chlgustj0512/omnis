"""Read-only multi-file discovery and real guarded edits. No model or private data."""
import argparse
import json
from pathlib import Path
import sys
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch
from unicodedata import normalize

from check_fold_refactor import reject
from check_linked_sources import LOCKS, READER, TOOLS, link, sources
from check_refactor import CLI, Refusal, Suite, digest, group, named, nodes, read, refactor, run
from check_linked_units import PUBLIC, main
from check_upgrade_contracts import CURRENT, lock, package
from check_workspace import tree
from test_channels import fn
from source_fixture import fixed_id, pin


def lookup(suite, first, *args):
    raw = run(*suite.tool, first, "explore", *args)
    report = json.loads(raw)
    assert report["operation"] == "explore" and report["executed"] is False
    assert report["compilerCalls"] == 1 and len(report["seen"]) == 64
    return report


def input_lists(suite):
    app = TOOLS.parents[1]/"선별고객.omapp"
    def query(path, *args):
        result = json.loads(run(*suite.tool, path, "explore", *args))
        assert result["executed"] is False and result["operation"] == "explore"
        return result

    before = digest(app)
    preview = json.loads(run(suite.exe, "check-target", "--inputs", app, "--json"))
    hit = query(app, "--request", "검색::모두맞음을 부르는 곳")
    assert hit["inputKey"] == preview["inputKey"] and hit["compilerCalls"] == 2
    assert {"선별처리", "검색::모두맞음"} <= {r["target"] for r in hit["functions"]}
    args = ["--seen", hit["seen"]]
    target = query(app, "검색::모두맞음", *args, "--app-file", "조건찾기.omni", "--callers")
    assert target["sourcePath"] == "src/tools/조건찾기.omni" and target["source"].startswith("6 함수 모두맞음")
    assert {(r["caller"], r["file"], r["position"]) for r in target["incoming"]} == {
        ("검색::주함수", "조건찾기.omni", "7-13-5-2"), ("검색::검색누적", "표누적.omni", "11-9-2"),
        ("검색::집계누적", "표누적.omni", "15-4"), ("선별처리", "선별고객.omni", "504-4")}
    run(*suite.tool, app, "explore", "주함수", error="E_AMBIGUOUS")
    run(*suite.tool, app, "explore", "선별처리", "--seen", target["seen"], error="E_STALE")
    package = query(app, "집계::요약", *args, "--callers", "--choices")
    assert package["file"] == "src/stdlib/aggregate/집계.ons" and package["id"]
    assert {r["caller"] for r in package["incoming"]} == {"주문읽기", "집계::summarize"}
    pick = query(app, "고객합산", "--choices", *args)
    choice, = pick["choices"]
    assert choice["sourcePath"] == "examples/data/고객표.omni" and choice["selector"] == "총액"
    first = "내역(고객:9,합계:있음(125),결제모름수:1,주문수:2,결제수:1,금액수:1)"
    refund = "내역(고객:9,합계:있음(-17),결제모름수:0,주문수:1,결제수:1,금액수:1)"
    cases = ["--case", "고객합산", first, refund, "--case", "고객합산", first, refund.replace("고객:9", "고객:8")]
    request = [app, "extract", "고객합산", choice["selector"], "합산액", "--seen", pick["seen"], *cases]
    trial = json.loads(run(*suite.tool, *request))
    dest = suite.home/"고객 사본"
    result = json.loads(run(*suite.tool, *request, "--out", dest, "--expect", trial["basis"]))
    assert result["changed"] == [choice["sourcePath"]] and tree(dest) == result["after"] == trial["after"]
    assert all(digest(app.parent/file) == h for file, h in result["before"].items())
    assert [r["value"] for r in result["results"]] == [
        "성공(내역(고객: 9, 합계: 있음(108), 결제모름수: 1, 주문수: 3, 결제수: 2, 금액수: 2))",
        '실패("E_CUSTOMER_MISMATCH")']
    keys = result["change"]["inputKeys"]
    assert keys["before"] == hit["inputKey"] != keys["after"]
    helper = query(dest/app.name, "합산액", "--callers")
    assert helper["inputKey"] == keys["after"] and helper["sourcePath"] == choice["sourcePath"]
    assert [r["caller"] for r in helper["incoming"]] == ["고객합산"]
    suite.edit("새 사본에 이전 조회", dest/app.name, *request[1:], error="E_STALE")
    suite.edit("연결 패키지 금지", app, "extract", "집계::요약", "@return", "계산", *args, error="E_SCOPE")
    listed_package(suite, app, package)
    assert digest(app) == before

    home = suite.home / "입력 목록"
    home.mkdir()
    listed, first, part = home/"앱.OMAPP", home/"처음.OMNI", home/"값.omni"
    first.write_bytes(b"1 function main\n1-1 output integer\n1-2 return 7\n")
    part.write_bytes(b"1 function main\n1-1 output integer\n1-2 return 3\n")
    listed.write_bytes("omnis-inputs/1\nsource 처음.OMNI\n".encode())
    single = query(listed, "main")
    assert "inputKey" not in single and single["file"] == first.name
    single_copy, _ = suite.edit("한 파일", listed, "extract", "main", "@return", "part",
                                "--seen", single["seen"], "--case", "main")
    assert run(suite.exe, "run", "--inputs", single_copy/listed.name, "main") == "7"
    # Reading the same damaged temporary source twice would agree on 8.
    class WrongBase(refactor.Project):
        def build(self, directory, image, app, lock):
            if directory == self.base:
                path = directory/app
                path.write_bytes(path.read_bytes().replace(b"return 7", b"return 8"))
            super().build(directory, image, app, lock)

    reject(suite, WrongBase, [listed, "extract", "main", "@return", "part",
                              "--seen", single["seen"], "--case", "main"], "E_STALE", first.name)
    listed.write_bytes(listed.read_bytes() + "module A 값.omni\n".encode())
    old = query(listed, "A::main")
    listed.write_bytes(listed.read_bytes().replace(b"module A", b"module B"))
    run(*suite.tool, listed, "explore", "B::main", "--seen", old["seen"], error="E_STALE")
    run(*suite.tool, listed, "explore", "--source", first, error="E_SCOPE")
    edit = [listed, "extract", "B::main", "@return", "part"]
    suite.edit("모듈 변경", *edit, "--seen", old["seen"], error="E_STALE")
    suite.edit("범위 밖 단계", *edit, "--then", "inline", "B::main", "part", error="E_SCOPE")
    suite.edit("동명 입구 거절", *edit, "--case", "main", "--then", "extract", "main", "@return", "part",
               error="E_AMBIGUOUS")
    first.write_bytes(first.read_bytes().replace(b"function main", b"function entry"))
    copied, report = suite.edit("연속 분리", *edit, "--case", "entry", "--then", "extract", "entry", "@return", "part")
    assert report["steps"][0]["changed"] == [part.name] and report["steps"][1]["changed"] == [first.name]
    assert (copied/listed.name).read_bytes() == listed.read_bytes()
    assert run(suite.exe, "run", "--inputs", copied/listed.name, "B::part") == "3"
    assert run(suite.exe, "run", "--inputs", copied/listed.name, "part") == "7"
    print("입력 목록 분리 · 합계와 고객 불일치, 호출 위치, 잠금 보존, 단일·연속 편집과 오래된 조회 거절")
    part.write_bytes(part.read_bytes().replace(b"return 3", b"return missing()"))
    failed = subprocess.run([*suite.tool, listed, "explore"], capture_output=True, timeout=30)
    assert failed.returncode and not failed.stdout
    assert failed.stderr.decode().strip().endswith("값.omni:3 [1-2]") and b"om-refactor-" not in failed.stderr
    print("입력 목록 조회 · 원문 모듈과 패키지, 파일 경계와 판본 변경, 단일 원문과 실제 호출자 확인")


def listed_package(suite, app, detail):
    choice, = detail["choices"]
    edit = [app, "extract", "집계::요약", choice["selector"], "주문집계핵심", "--seen", detail["seen"],
            "--edit-library", "집계", "--case", "주문읽기", '["9","승인","125"]',
            "--case", "주문읽기", '["9","대기","125"]', "--case", "주문읽기", '["9","오류","125"]']
    preview = json.loads(run(*suite.tool, *edit))
    dest = suite.home/"패키지 사본"
    result = json.loads(run(*suite.tool, *edit, "--out", dest, "--expect", preview["basis"]))
    lib, pin = detail["file"], "examples/data/결제.lock"
    assert result["changed"] == preview["changed"] == sorted([lib, pin])
    assert tree(dest) == result["after"] and all(digest(app.parent/f) == h for f, h in result["before"].items())
    assert [r["value"] for r in result["results"]] == [
        "성공(내역(고객: 9, 합계: 있음(125), 결제모름수: 0, 주문수: 1, 결제수: 1, 금액수: 1))",
        "성공(내역(고객: 9, 합계: 없음, 결제모름수: 1, 주문수: 1, 결제수: 0, 금액수: 0))",
        '실패("E_STATUS")']
    original, updated = read(app.parent/lib), read(dest/lib)
    helper = named(updated, "주문집계핵심")
    assert helper["attributes"]["visibility"] == "package" and nodes(original).keys() < nodes(updated).keys()
    assert named(updated, "요약")["id"] == result["change"]["functionId"] == detail["id"]
    assert nodes(updated)[choice["id"]]["attributes"]["value"][:2] == ["call", helper["id"]]
    expected = read(app.parent/pin)
    link, = [row for row in expected["imports"] if row["alias"] == "집계"]
    assert link["packageId"] == updated["packageId"] and link["revision"] != updated["revision"]
    link["revision"] = updated["revision"]
    assert read(dest/pin) == expected
    keys = result["change"]["inputKeys"]
    saved = dest/app.name
    assert keys["before"] == detail["inputKey"] != keys["after"]
    run(suite.exe, "build", "--inputs", saved, suite.home/"완료.obc", "--expect-inputs", keys["after"])
    run(suite.exe, "build", "--inputs", saved, suite.home/"오래됨.obc", "--expect-inputs", keys["before"],
        error="E_INPUT_LOCK")
    run(*suite.tool, saved, *edit[1:], error="E_STALE")
    (dest/pin).write_bytes((app.parent/pin).read_bytes())
    run(suite.exe, "build", "--inputs", saved, suite.home/"다른판.obc", error="E_REVISION")
    print("목록 패키지 분리 · 주문의 승인·대기·잘못된 상태, 기존 ID 보존과 해당 잠금 갱신, 이전 판본 거절")


def listed_aliases(suite):
    # Both aliases refer to the same package. The same name and result in
    # each module make the file digest and executable examples insufficient.
    home = suite.home/"동명 모듈"
    home.mkdir()
    other = fn(2, "처리" + PUBLIC.replace("module:M", "module:N"), [("수치", "signed<13>")], "integer", ["return 7"])
    lib = package(suite.exe, home, "공용", CURRENT + other)
    run(suite.exe, "lock", home/"앱.lock", lib, "M", "A", lib, "N", "B")
    (home/"앱.omni").write_bytes(main("A::처리(1) + B::처리(1)").encode())
    app = home/"앱.omapp"
    app.write_bytes("omnis-inputs/1\n원문 앱.omni\n잠금 앱.lock\n패키지 공용.ONS\n".encode())
    edit = [app, "extract", "B::처리", "@return", "fee", "--case", "main", "--show"]
    suite.edit("다른 별명", *edit, "--edit-library", "A", error="E_SCOPE")
    edit.extend(["--edit-library", "B"])
    suite.edit("원문으로 한정", *edit, "--app-file", "앱.omni", error="E_SCOPE")

    class WrongModule(refactor.Project):
        def subject(self, value=False):
            file, doc, path, _ = super().subject(value)
            return file, doc, path, refactor.function(doc, "처리", "M")

    reject(suite, WrongModule, edit, "E_SCOPE", "선언")
    edit.extend(["--then", "extract", "A::처리", "@return", "cost"])
    suite.edit("누락된 별명", *edit, error="E_SCOPE")
    copied, report = suite.edit("두 별명", *edit, "--edit-library", "A")
    first, second = report["steps"]
    assert first["change"]["inputKeys"]["after"] == second["change"]["inputKeys"]["before"]
    assert first["results"] == second["results"] and report["results"][0]["value"] == "14"
    final = read(copied/lib.name)
    assert named(final, "fee")["attributes"]["module"] == "N"
    assert named(final, "cost")["attributes"]["module"] == "M"


def real_apps(suite):
    # Start with the project inputs and a request. Names and coordinates
    # below are independent assertions on the responses, never search hints.
    old = {p: digest(p) for p in [*sources("편집비용"), *LOCKS.values(), READER]}
    first = sources("정산")[0]
    request = "선택한 주문의 총합을 정하는 곳을 보여줘"
    bill = lookup(suite, first, *link("정산"), "--request", normalize("NFD", request))
    item, = bill["functions"]
    assert item["target"] == "합산완료" and item["file"] == "열합계.omni"
    assert {hit["role"] for hit in item["matches"]} == {"var", "set", "writeField"}
    assert "source" not in bill and item["inputTypes"] == {"끝값": "합산중"}
    assert item["output"] == "result<합산표,표문제>"
    flags = [*link("정산"), "--app-file", item["file"]]
    info = lookup(suite, first, item["target"], *flags, "--choices", "--seen", bill["seen"])
    assert info["source"].startswith("26 함수 합산완료") and "25 함수" not in info["source"]
    choice, = [r for r in info["choices"] if r["kind"] == "return"]
    assert choice["position"] == "26-5" and choice["captured"] == ["끝값", "총합"]
    inputs = ["--rows-case", "합산시작", "합산누적", "합산완료", "csv", TOOLS/"주문금액.csv",
              '"단가"', '있음("수량")', '있음("상품")', '[일치(열:"상태",내용:"확정")]', "64"]
    args = [first, "extract", item["target"], choice["selector"], "결과만들기", *flags,
            "--seen", info["seen"], *inputs, "--run-memory", "64KiB"]
    preview = json.loads(run(*suite.tool, *args))
    _, saved = suite.edit("선택한 주문", *args, "--expect", preview["basis"])
    assert saved["changed"] == [item["file"]] and preview["after"] == saved["after"]
    assert saved["change"]["path"] == choice["position"]
    assert [r["result"]["root"]["payload"]["fields"]["총합"]["payload"]["value"]
            for r in saved["results"]] == ["13/10", "13/10"]

    flags = link("편집비용")
    request = "수정당 비용을 정하는 계산을 따로 떼고 싶어"
    result = lookup(suite, first, *flags, "--request", request)
    assert result["total"] == 3 and "question" in result
    item, = [r for r in result["functions"] if any(m["role"] == "writeField" for m in r["matches"])]
    assert item["file"] == "과제비용.omni" and item["target"] == "비용완료"
    hit, = item["matches"]
    assert hit == dict(name="수정당", role="writeField", position="33-5", binding="수정비용", declaration="33-4")
    info = lookup(suite, first, item["target"], *flags, "--choices", "--seen", result["seen"])
    assert info["calls"] == ["건당"] and info["output"] == "result<과제통계,표문제>"
    choice, = [c for c in info["choices"] if c["position"] == hit["declaration"]]
    assert choice["selector"] == hit["binding"] and choice["captured"] == ["끝값"]
    data = suite.home/"편집.csv"
    data.write_bytes("결과,재시도,o200k_base\n수정성공,0,4\n보류정답,0,3\n실패,1,5\n".encode())
    none = suite.home/"실패.csv"
    none.write_bytes("결과,재시도,o200k_base\n실패,2,8\n".encode())
    probes = []
    for path in (data, none):
        probes += ["--rows-case", "비용시작", "비용누적", "비용완료", "csv", path, '"o200k_base"', "[]"]
    args = [first, "extract", item["target"], choice["selector"], "성공원가", *flags,
            "--app-file", item["file"], "--seen", info["seen"], *probes, "--run-memory", "64KiB"]
    preview = json.loads(run(*suite.tool, *args))
    _, saved = suite.edit("수정 비용", *args, "--expect", preview["basis"])
    assert saved["changed"] == [item["file"]] and saved["change"]["path"] == hit["declaration"]
    for i, row in enumerate(saved["results"]):
        fields = row["result"]["root"]["payload"]["fields"]
        if i < 2:
            assert fields["수정당"]["payload"]["value"] == "12" and fields["정답당"]["payload"]["value"] == "6"
        else:
            assert fields["수정당"]["tag"] == "none"
    assert all(digest(path) == before for path, before in old.items())
    print("앱 조회와 분리 · 요청에서 정산과 비용의 결과 칸 추적, 기본·64KiB, 성공·보류·실패와 분모 0 구별")


def links(suite):
    first = sources("편집비용")[0]
    flags = link("편집비용")
    area = lookup(suite, first, *flags)
    original = {"건당", "검색누적", "검색시작", "검색완료", "모두맞음", "비용누적", "비용시작", "비용완료",
                "열검사", "열번호", "열확인", "주함수", "준비", "집계누적", "집계시작", "집계완료", "칸읽기",
                "합산누적", "합산시작", "합산완료", "행계산", "횟수읽기"}
    expected = original | {"합산행읽기", "항목반영"}
    assert len(area["functions"]) == 20 and area["hasMore"] and area["total"] == len(expected)
    second = lookup(suite, first, *flags, "--page", 2, "--seen", area["seen"])
    assert not second["hasMore"] and second["page"] == 2
    names = [r["target"] for r in [*area["functions"], *second["functions"]]]
    assert len(names) == len(expected) and set(names) == expected
    run(*suite.tool, first, "explore", *flags, "--page", 3, error="E_RANGE")
    view = lookup(suite, first, "열검사", *flags, "--callers", "--choices", "--app-file", "열합계.omni")
    assert {r["file"] for r in view["incoming"]} == {"과제비용.omni", "열합계.omni"}
    assert {(r["position"], r["line"]) for r in view["incoming"] if r["caller"] == "비용시작"} == {
        ("29-7", 33), ("29-8", 34)}
    assert view["omitted"] == {"E_AMBIGUOUS": 2} and len(view["choices"]) == 1
    reads = lookup(suite, first, "행계산", *flags, "--choices")
    assert {"수읽기::분수읽기", "수읽기::정수읽기"} <= set(reads["calls"])
    assert reads["omitted"]["E_CONTROL"] > 0
    missing = lookup(suite, first, *flags, "--request", "사이트 제목을 꾸며 줘")
    assert not missing["functions"] and missing["question"]
    run(*suite.tool, first, "explore", *link("정산"), "--seen", area["seen"], error="E_STALE")
    print("연결 조회 · 기존 22개와 정산 공용 함수 2개, 별명과 외부 호출, 다른 파일의 호출 위치, 다중 반환과 실패 전파 거절")


def adversarial(suite):
    home = suite.home
    first, left, right = (home/(name+".omni") for name in ("run", "left", "right"))
    first.write_bytes(main("L::fee() + R::fee() + R::fee()").encode())
    for i, path in enumerate((left, right)):
        body = fn(1, "fee module:" + "LR"[i] + " visibility:public", [], "integer", ["return 7"])
        path.write_bytes(pin(body, "app", i, False).encode())
    flags = ["--source", left, "--source", right]
    listed = lookup(suite, first, *flags, "--request", "fee 계산을 분리해줘")
    assert {e["target"] for e in listed["functions"]} >= {"L::fee", "R::fee"}
    assert listed["question"] and "source" not in listed
    run(*suite.tool, first, "explore", "fee", *flags, error="E_AMBIGUOUS")
    limited = [*flags, "--app-file", right.name, "--seen", listed["seen"]]
    picked = lookup(suite, first, "fee", *limited, "--callers", "--choices")
    assert picked["target"] == "R::fee" and picked["id"] == fixed_id("app/1/1")
    assert picked["incoming"] == [dict(caller="main", calls=2, position="1-2", line=3, file=first.name)]
    assert picked["file"] == right.name and len(picked["choices"]) == 1
    seen = ["--seen", picked["seen"]]
    args = [first, "extract", "fee", picked["choices"][0]["selector"], "newFee", "--case", "main"]
    _, change = suite.edit("fixed", *args, *flags, "--app-file", right.name, *seen)
    assert change["changed"] == [right.name]
    suite.edit("다른 범위", *args, *flags, "--app-file", left.name, *seen, error="E_STALE")
    run(*suite.tool, first, "explore", *flags, *seen, error="E_STALE")
    original = left.read_bytes()
    left.write_bytes(original+b"\n")
    suite.edit("입력변경", *args, *flags, "--app-file", right.name, *seen, error="E_STALE")
    left.write_bytes(original)
    run(*suite.tool, first, "explore", *flags[2:], *flags[:2], "--seen", listed["seen"], error="E_STALE")
    # A physical line can be inside an expression, and a second root can
    # occur between two siblings. Return only lines owned by the selected root.
    text = "3 함수 계산\r\n1 함수 이웃\r\n1-1 출력 글자\r\n1-2 반환 \"숨은금액\"\r\n3-1 출력 정수\r\n3-2 반환 (1 +\r\n    2)\r\n"
    left.write_bytes(b"\xef\xbb\xbf" + text.encode())
    first.write_bytes(main("계산()").encode())
    detail = lookup(suite, first, "계산", *flags, "--callers", "--choices")
    assert "이웃" not in detail["source"] and "숨은금액" not in detail["source"]
    assert "    2)" in detail["source"] and detail["choices"][0]["line"] == 6
    assert not lookup(suite, first, *flags, "--request", "숨은금액을 옮겨줘")["functions"]
    print("조회 범위 · 겹친 번호와 동명 함수·고정 ID, 파일·순서·판본 변경 거절, 여러 줄과 섞인 물리 순서 확인")


def freshness(suite):
    exe, home = suite.exe, suite.home
    first, other = home/"caller.omni", home/"local.omni"
    first.write_bytes(main("price()").encode())
    other.write_bytes(fn(1, "price", [], "integer", ["return A::처리(1)"]).encode())
    old = package(exe, home, "before", CURRENT)
    new = package(exe, home, "after", CURRENT.replace("return 7", "return 8"))
    manifest = lock(exe, old)
    replacement = lock(exe, new)
    options = ["--source", other, "--lock", manifest, "--library", old]
    previous = lookup(suite, first, *options, "--request", "처리를 부르는 부분을 찾아 줘")
    item, = previous["functions"]
    assert item["target"] == "price" and item["calls"] == ["A::처리"]
    assert item["matches"] == [dict(name="처리", role="call", position="1-2")]
    # Replace files under the exact same names with another valid pair.
    manifest.write_bytes(replacement.read_bytes())
    old.write_bytes(new.read_bytes())
    fresh = lookup(suite, first, *options)
    assert fresh["seen"] != previous["seen"]
    stale = ["--seen", previous["seen"]]
    run(*suite.tool, first, "explore", "price", *options, *stale, error="E_STALE")
    suite.edit("잘못된 판본", first, "extract", "price", "@return", "amount", *options, *stale,
               "--case", "main", error="E_STALE")

    # No execution, image publication or second linkage when only looking up.
    command = [CLI, first, "explore", *options, "--exe", exe, "--json"]
    with patch.object(sys, "argv", list(map(str, command))):
        args = refactor.cli()
    original = group(home)
    checked = refactor.Project.run
    def changed(project, *parts, **kw):
        assert parts[0] == "check-target" and "--edit-view" in parts
        reply = checked(project, *parts, **kw)
        other.write_bytes(other.read_bytes()+b"\n")
        return reply

    with patch.object(refactor.Project, "run", changed), patch("builtins.print") as emitted:
        try:
            refactor.main(args)
        except Refusal as error:
            assert "E_STALE" in str(error)
        else:
            raise AssertionError("published a stale app view")
        emitted.assert_not_called()
    assert group(home) == {**original, other.name: digest(other)}
    print("조회 판본 · 같은 파일명의 유효한 잠금·패키지 교체 거절, 조회 도중 원문 변경은 출력 전 거절")


def measure(suite):
    """Optional local tokenizer measurements of CLI replies only."""
    from review_representation import DATA, tiktoken, tokenizers
    qwen = tokenizers.Tokenizer.from_file(str(DATA/"qwen-coder.json"))
    encoders = [tiktoken.get_encoding(name) for name in ("o200k_base", "cl100k_base")]
    print("JSON 응답 · 바이트 o200k_base cl100k_base qwen2.5-coder")
    for app, request, field in (("정산", "선택한 주문의 총합을 정하는 곳을 보여줘", "총합"),
                                ("편집비용", "수정당 비용을 정하는 계산을 따로 떼고 싶어", "수정당")):
        first, flags = sources(app)[0], link(app)
        raw = run(suite.exe, "check-target", first, *flags, "--edit-view", "--json")
        query = run(*suite.tool, first, "explore", *flags, "--request", request)
        answers = json.loads(query)
        row, = [f for f in answers["functions"]
                if any(h["name"] == field and h["role"] == "writeField" for h in f["matches"])]
        source = run(*suite.tool, first, "explore", row["target"], *flags, "--seen", answers["seen"],
                     "--choices", "--callers")
        assert json.loads(source)["file"] == row["file"]
        for title, data in (("전체", raw), ("후보", query), ("선택 함수", source)):
            print(app, title, len(data.encode()), *(len(enc.encode_ordinary(data)) for enc in encoders),
                  len(qwen.encode(data, add_special_tokens=False).ids))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--measure", action="store_true", help="로컬 사전으로 JSON 응답 크기를 추가 측정")
    cli = parser.parse_args()
    with TemporaryDirectory(prefix="om-app-query-") as tmp:
        suite = Suite(Path(tmp), cli.exe.absolute())
        real_apps(suite)
        input_lists(suite)
        listed_aliases(suite)
        links(suite)
        adversarial(suite)
        freshness(suite)
        if cli.measure:
            measure(suite)
