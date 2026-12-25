"""Refactor checked app files without concatenation or importing package source."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_fold_refactor import reject
from check_refactor import CLI, ROOT, Refusal, Suite, digest, read, refactor, run
from check_rows_refactor import PROGRAM, sample, table
from check_linked_sources import TOOLS, READER, LOCKS, build, link, receipts, sources
from check_linked_units import helper, main
from check_upgrade_contracts import CURRENT, package, lock
from check_target import inspect
from source_fixture import fixed_id, pin
from test_channels import fn


def settlement(suite):
    exe, home = suite.exe, suite.home
    first, _, target = sources("정산")
    originals = {f: digest(f) for f in [*sources("편집비용"), *LOCKS.values(), READER]}
    cost = home / "편집비용.obc"
    build(exe, "편집비용", cost, True)
    cost_results = receipts(exe, cost, home)

    args = [first, "extract", "합산완료", "반환", "결과만들기", *link("정산"), "--usage",
            "--show", "--run-memory", "64KiB"]
    for state in ("확정", "해당없음"):
        args += ["--rows-case", "합산시작", "합산누적", "합산완료", "csv", TOOLS/"주문금액.csv",
                 '"단가"', '있음("수량")', '있음("상품")', f'[일치(열:"상태",내용:"{state}")]', "64"]
    bad = home/"오류.csv"
    bad.write_bytes("단가,수량\n1,2\n1/0,1\n".encode())
    args += ["--rows-case", "합산시작", "합산누적", "합산완료", "csv", bad,
             '"단가"', '있음("수량")', "없음", "[]", "64"]
    preview = json.loads(run(*suite.tool, *args))
    dest, result = suite.edit("정산 사본", *args, "--expect", preview["basis"])
    assert result["changed"] == [target.name] and result["after"] == preview["after"]
    assert result["change"]["captured"] == ["끝값", "총합"]
    assert result["change"]["appFile"] == target.name and result["change"]["path"] == "26-5"
    assert result["change"]["addedIds"] == 0 and result["change"]["preservedIds"] == 0
    assert [s.get("runLimitBytes") for s in result["results"]] == [None, 65536]*3
    for i, case in enumerate(result["results"]):
        fields = case["result"]["root"]["payload"]["fields"]
        if i < 2:
            assert fields["총합"]["payload"]["value"] == "13/10" and fields["선택행"]["value"] == "5"
            assert [g["fields"]["합계"]["value"] for g in fields["항목들"]["list"]] == ["3/10", "1", "0"]
        elif i < 4:
            assert fields["총합"]["tag"] == "none" and fields["선택행"]["value"] == "0"
        else:
            assert case["result"]["root"]["tag"] == "err"
            assert [fields[k]["value"] for k in ("코드", "행번호", "열이름")] == ["E_ZERO_DIVIDE", "2", "단가"]
    keys = result["change"]["inputKeys"]
    opts = [dest/v.name if isinstance(v, Path) else v for v in link("정산")]
    after = home / "계산후.obc"
    run(exe, "build", dest/first.name, after, *opts, "--expect-inputs", keys["before"], error="E_INPUT_SOURCE")
    assert not after.exists()
    run(exe, "build", dest/first.name, after, *opts, "--expect-inputs", keys["after"])
    before = home / "계산전.obc"
    build(exe, "정산", before, True)
    assert receipts(exe, before, home) == receipts(exe, after, home)
    twin = home / "편집비용 원판.obc"
    build(exe, "편집비용", twin, True)
    assert twin.read_bytes() == cost.read_bytes() and receipts(exe, twin, home) == cost_results
    assert all(digest(f) == value for f, value in originals.items())
    print("정산 원문 분리 · 단일 파일 변경, 기본·64KiB, 정확 합계와 없음, 잘못된 행·열, 비용 검산 재현")


def pinned(suite):
    home, exe = suite.home, suite.exe
    lib = package(exe, home, "기록", helper(1))
    manifest = lock(exe, lib)
    first, second = home/"입구.omni", home/"표.omni"
    first.write_bytes(main("요금()").encode())
    body = fn(1, "요금", [], "integer", ["const sample value:A::make(a:2)", "return A::read(r:sample)"])
    original = pin(body, "pinned", 1, False)
    uid = fixed_id("pinned/1/1-2")
    text = original.replace("r:sample)", f'r:sample@"{uid}")')
    second.write_bytes(b"\xef\xbb\xbf" + text.replace("\n", "\r\n").encode())
    flags = ["--source", second, "--lock", manifest, "--library", lib]
    plain = inspect(exe, first, *flags)
    inspected = inspect(exe, first, *flags, "--edit-view")
    assert inspected.pop("editView") == inspect(exe, first, *flags, "--edit-view", "--recheck-libraries")["editView"]
    assert inspected == plain
    entry = fixed_id("pinned/1/1")
    args = [first, "extract", entry, "반환", "정리", *flags, "--case", "main"]
    dest, report = suite.edit("고정 사본", *args, "--app-file", second.name)
    assert report["changed"] == [second.name] and report["change"]["preservedIds"] == 4
    assert report["change"]["addedIds"] == 4
    assert report["change"]["movedValue"]["before"]["id"] == fixed_id("pinned/1/1-3")
    assert report["change"]["movedValue"]["after"]["id"] in (dest/second.name).read_text(encoding="utf8")
    value = (dest/second.name).read_bytes()
    assert value.startswith(b"\xef\xbb\xbf") and b"\n" not in value.replace(b"\r\n", b"")
    assert b"A::R" in value and value.count(f'@"{uid}"'.encode()) == 1
    assert f'@id:"{entry}"'.encode() in value and (dest/lib.name).read_bytes() == lib.read_bytes()
    suite.edit("다른 파일", *args, "--app-file", first.name, error="E_MISSING")
    # The single-file key hashes source text without its BOM. Multi-file
    # reviews bind labels and order as well, so the keys cannot be exchanged.
    linked = flags[2:]
    plain = inspect(exe, second, *linked)
    single = inspect(exe, second, *linked, "--edit-view")
    source_hash = sha256(second.read_bytes()[3:]).hexdigest()
    key = f"v1.{source_hash}.{digest(manifest)}"
    assert single["sources"] == [dict(file=second.name, sourceTextSha256=source_hash)]
    assert single["inputKey"] == key and "inputKey" not in plain and single["sha256"] == plain["sha256"]
    assert single == inspect(exe, second, *linked, "--edit-view", "--recheck-libraries")
    inspect(exe, second, *linked, "--edit-view", "--expect-inputs", inspected["inputKey"], error="E_ARGUMENT")
    inspect(exe, first, *flags, "--edit-view", "--expect-inputs", key, error="E_ARGUMENT")
    solo, result = suite.edit("한 파일 고정", second, "extract", entry, "반환", "정리", *linked, "--case", "요금")
    assert result["change"]["inputKeys"]["before"] == key and result["change"]["preservedIds"] == 4
    # main in the first file just calls 요금. The single file starts there directly.
    assert result["results"] == [dict(report["results"][0], entry="요금", value="7")]
    assert report["results"][0]["entry"] == "main" and report["results"][0]["value"] == "7"
    assert result["changed"] == [second.name]
    raw = (solo/second.name).read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf") and b"\n" not in raw.replace(b"\r\n", b"")
    assert raw.count(f'@"{uid}"'.encode()) == 1
    inspect(exe, solo/second.name, *linked, "--edit-view", "--expect-inputs", key, error="E_INPUT_SOURCE")
    print("고정 참조 분리 · 다른 파일의 같은 번호, 외부 묶음 자료형, 기존 ID와 줄바꿈 보존")


def direct(suite):
    source = ROOT/"examples/refactor/03-차액.omni"
    before = source.read_bytes()
    view = inspect(suite.exe, source, "--edit-view")
    assert "inputKey" not in view and view["sources"] == [
        dict(file=source.name, sourceTextSha256=sha256(before).hexdigest())]
    flags = ["--app-file", source.name]
    seen = json.loads(run(*suite.tool, source, "explore", "차액", *flags))["seen"]
    args = [source, "extract", "차액", "반환", "계산", "--case", "주함수", "--seen", seen]
    dest, report = suite.edit("단독 원문", *args, *flags)
    change = report["change"]
    assert (change["preservedIds"], change["addedIds"], report["results"][0]["value"]) == (8, 5, "5")
    edited = (dest/source.name).read_bytes().splitlines(keepends=True)
    assert [i for i, line in enumerate(before.splitlines(keepends=True), 1) if edited[i-1] != line] == [5]
    assert all(row["node"]["id"].encode() in edited[row["line"]-1] for row in view["editView"]["statements"])
    suite.edit("다른 저장 형식", *args, "--expect", report["basis"], error="E_STALE")
    assert source.read_bytes() == before


def scope(suite):
    home, exe = suite.home, suite.exe
    first, left, right = [home/(name+".omni") for name in ("main", "left", "right")]
    first.write_bytes(main("Left::fee() + Right::fee()").encode())
    for path in (left, right):
        path.write_bytes(fn(1, "fee module:"+path.stem.title()+" visibility:public",
                            [], "integer", ["return 7"]).encode())
    flags = ["--source", left, "--source", right, "--case", "main"]
    args = [first, "extract", "fee", "@return", "subtotal", *flags]
    suite.edit("동명 모호", *args, error="E_AMBIGUOUS")
    suite.edit("위치 키", first, "extract", "$2/1", "반환", "소계", *flags, error="E_MISSING")
    suite.edit("이전 탐색", *args, "--seen", "0"*64, error="E_STALE")
    select = [*args, "--app-file", right.name]
    dest, actual = suite.edit("오른쪽만", *select)
    assert actual["changed"] == [right.name] and actual["change"]["function"] == "Right::fee"
    assert (dest/left.name).read_bytes() == left.read_bytes() and b"subtotal" in (dest/right.name).read_bytes()
    suite.edit("추가 명령 금지", *select, "--no-growth", error="E_GROWTH")
    guard = ["--expect", actual["basis"]]
    suite.edit("범위 변경", *args, "--app-file", left.name, *guard, error="E_STALE")
    swapped = [x if x not in (left, right) else left if x == right else right for x in select]
    suite.edit("순서 변경", *swapped, *guard, error="E_STALE")
    left.write_bytes(left.read_bytes()+b"\n")
    suite.edit("다른 파일 변경", *select, *guard, error="E_STALE")
    _, steps = suite.edit("두 단계", first, "extract", "Left::fee", "반환", "소계",
                          *flags, "--then", "extract", "Right::fee", "반환", "소계")
    assert steps["changed"] == [left.name, right.name]
    a, b = [s["change"]["inputKeys"] for s in steps["steps"]]
    assert a["after"] == b["before"] and a["before"] != b["after"]
    # A single source is now inspectable. Without its two dependencies
    # this particular source must still fail at the unresolved call.
    missing = inspect(exe, first, "--edit-view", error="E_NAME")
    assert missing["error"] == inspect(exe, first, error="E_NAME")["error"]
    inspect(exe, first, "--edit-view", "--rv64-virt", error="E_ARGUMENT")
    inspect(exe, first, *flags[:4], "--edit-view", "--edit-view", error="E_ARGUMENT")
    print("앱 변경 범위 · 동명 함수 선택, 두 단계 분리, 파일·순서·미수정 원문의 변경 거절")


def row_limit(suite):
    parts = PROGRAM.split("\n\n")
    first, mid, last = [table(suite, f"단계{i}.omni", code) for i, code in enumerate(parts)]
    data = table(suite, "행.csv", "가격,판매\n" + "A,A\nB,B\n"*32)
    args = [first, "extract", "갱신", "대상", "따로계산", "--source", mid, "--source", last, *sample(data)]
    _, saved = suite.edit("표 분리", *args, "--run-memory", "4KiB", "--usage")
    assert saved["changed"] == [mid.name]
    assert [r["result"]["root"]["payload"]["value"] for r in saved["results"]] == ["34", "34"]
    suite.edit("분리 후 한도 초과", *args, "--run-memory", "1280", error="변경 후 실행 한도 1280")
    print("표 입력 세 파일 · 중간 파일의 추론한 값 분리, 4KiB에서 34, 1280바이트 사본 중단 거절")


def effects(suite):
    examples = ROOT/"examples/effects"
    first = suite.home/"안내 함수.omni"
    first.write_bytes((examples/"안내판.omni").read_text(encoding="utf8").split("2 함수")[0].encode())
    second = suite.home/"독립.omni"
    second.write_bytes(main("7").encode())
    flags = ["--source", second, "--lock", examples/"기준.lock", "--library", examples/"기준.ons"]
    view = inspect(suite.exe, first, *flags, "--edit-view")["editView"]
    assert {e["operation"] for e in view["effects"]["$0/1"]} == {"file.open_read", "file.byte_at"}
    assert not view["effects"]["$1/1"]
    detail = json.loads(run(*suite.tool, first, "explore", "안내", *flags, "--choices"))
    assert detail["effects"] == view["effects"]["$0/1"] and not detail["executed"]
    assert not detail["choices"] and detail["omitted"] == {"E_EFFECT": 2}
    suite.edit("간접 읽기", first, "extract", "안내", "반환", "조회", *flags, "--case", "main", error="E_EFFECT")
    print("외부 작용 · 실행 예시에서 사용하지 않는 함수도 연결한 패키지를 통한 파일 읽기 확인")


def fault(suite):
    exe, home = suite.exe, suite.home
    first, calc = home/"호출.omni", home/"계산.omni"
    first.write_bytes(main("ratio(2)", "rational").encode())
    calc.write_bytes(fn(1, "ratio", [("den", "integer")], "rational", ["return 1/den"]).encode())
    dest, report = suite.edit("나눗셈", first, "extract", "ratio", "반환", "몫",
                              "--case", "main", "--source", calc)
    mapping = report["change"]["movedValue"]
    assert mapping["before"] == dict(file=calc.name, path="1-3", line=4)
    assert mapping["after"] == dict(file=calc.name, path="2-3", line=9)
    for side, folder in [("before", home), ("after", dest)]:
        output = home/(side + "-divide.obc")
        run(exe, "build", folder/first.name, output, "--source", folder/calc.name,
            "--expect-inputs", report["change"]["inputKeys"][side])
        row = mapping[side]
        run(exe, "run", output, "ratio", "--arg", 0,
            error=f'{row["file"]}:{row["line"]} [{row["path"]}] E_ZERO_DIVIDE')
    print("옮긴 식 위치 · 실제 0 나눗셈 오류의 파일·줄·구조번호를 변경 전후에 대조")


def packages(suite):
    home, exe = suite.home, suite.exe
    first, second = home/"주문.omni", home/"요금.omni"
    first.write_bytes(main("price() + B::처리(1)").encode())
    second.write_bytes(fn(1, "price", [], "integer", ["return A::처리(1)"]).encode())
    left = package(exe, home, "왼쪽", CURRENT, key="left")
    right = package(exe, home, "오른쪽", CURRENT, key="right")
    manifest = home/"둘.lock"
    run(exe, "lock", manifest, left, "M", "A", right, "M", "B")
    flags = ["--source", second, "--lock", manifest, "--library", right, "--library", left]
    args = [first, "extract", "A::처리", "@return", "fee", *flags, "--case", "main"]
    view = json.loads(run(*suite.tool, first, "explore", "A::처리", "--callers", *flags))
    assert view["file"] == left.name and view["target"] == "A::처리"
    assert [row["caller"] for row in view["incoming"]] == ["price"]
    suite.edit("파일 밖", *args, "--app-file", second.name, error="E_SCOPE")
    suite.edit("별명 누락", first, "extract", "처리", "@return", "fee", *flags, "--case", "main", error="E_MISSING")
    dest, report = suite.edit("두 패키지", *args, "--then", "extract", "price", "@return", "amount")
    a, b = report["steps"]
    assert set(a["changed"]) == {manifest.name, left.name} and b["changed"] == [second.name]
    assert a["change"]["inputKeys"]["after"] == b["change"]["inputKeys"]["before"]
    assert a["results"] == b["results"] and a["results"][0]["value"] == "14"
    assert digest(first) == digest(dest/first.name) and digest(right) == digest(dest/right.name)
    links = {r["alias"]: r for r in read(dest/manifest.name)["imports"]}
    assert links["B"]["revision"] == read(right)["revision"]
    assert links["A"]["revision"] == read(dest/left.name)["revision"] != read(left)["revision"]
    only = home/"한곳.omni"
    only.write_bytes(main("A::처리(1) + B::처리(1)").encode())
    _, both = suite.edit("패키지와 한 원문", only, *args[1:5], *flags[2:], "--case", "main",
                         "--then", "extract", "main", "@return", "amount")
    package_step, local = both["steps"]
    assert set(package_step["changed"]) == {left.name, manifest.name} and local["changed"] == [only.name]
    assert package_step["change"]["inputKeys"]["after"] == local["change"]["inputKeys"]["before"]
    assert local["results"] == a["results"]
    copied = [dest/p.name if isinstance(p, Path) else p for p in flags]
    def lookup(target):
        return json.loads(run(*suite.tool, dest/first.name, "explore", target, *copied, "--callers"))
    helper, = lookup("A::처리")["calls"]
    assert helper == "A::fee" and lookup(helper)["incoming"][0]["caller"] == "A::처리"

    class Redirect(refactor.Project):
        def execute(self, directory, image):
            if directory == self.after:
                path = directory/second.name
                path.write_bytes(path.read_bytes().replace(b"A::", b"B::"))
                other = self.work/"redirect.obc"
                run(exe, "build", directory/first.name, other, "--source", path,
                    *self.library_args(directory, self.lock))
                assert run(exe, "run", other, "main") == "14"
            return super().execute(directory, image)

    reject(suite, Redirect, args, "E_INVERSE")
    # A valid replacement with the same names, IDs and return value is still another revision.
    old = json.loads(run(*suite.tool, *args))
    replacement = package(exe, home, "새판", CURRENT.replace("return 7", "return 3+4"), key="left")
    assert read(replacement)["packageId"] == read(left)["packageId"]
    left.write_bytes(replacement.read_bytes())
    updated = home/"새판.lock"
    run(exe, "lock", updated, left, "M", "A", right, "M", "B")
    manifest.write_bytes(updated.read_bytes())
    suite.edit("다른 조회 판본", *args, "--seen", view["seen"], error="E_STALE")
    suite.edit("다른 저장 판본", *args, "--expect", old["basis"], error="E_STALE")
    print("연결 패키지 · 별명으로 같은 이름·값 구별, 연속 편집과 변경 범위, 같은 출력의 잘못된 연결·이전 판본 거절")


def negative(suite):
    home, exe = suite.home, suite.exe
    first, second = home/"begin.omni", home/"work.omni"
    first.write_bytes(main("pick()").encode())
    body = fn(3, "pick", [], "integer", ["return one()"]) + fn(1, "one", [], "integer", ["return 7"])
    second.write_bytes((body + fn(2, "two", [], "integer", ["return 7"])).encode())
    argv = [CLI, first, "extract", "pick", "반환", "selected", "--source", second, "--exe", exe,
            "--out", home/"forbidden", "--case", "main"]
    with patch.object(sys, "argv", list(map(str, argv))):
        args = refactor.cli()
    # Inject an equal-valued, valid alternate call after the editor's inverse check.
    class WrongTarget(refactor.Project):
        def execute(self, directory, image):
            if directory == self.after:
                p = directory/second.name
                text = p.read_bytes()
                changed = text.replace(b"one()", b"two()")
                assert text != changed
                p.write_bytes(changed)
                self.generated[p.name] = digest(p)
                alt = self.work/"other.obc"
                run(exe, "build", directory/first.name, alt, "--source", p)
                assert run(exe, "run", alt, "main") == "7"
            return super().execute(directory, image)

    for cls, error in ((WrongTarget, "E_INVERSE"), (refactor.Project, "E_STALE")):
        with TemporaryDirectory(dir=home) as tmp:
            project = cls(args, Path(tmp))
            try:
                report = project.verify()
                first.write_bytes(first.read_bytes()+b"\n")
                project.publish(report)
            except Refusal as err:
                assert error in str(err) and not args.out.exists(), (error, err)
            else:
                raise AssertionError(error)
    print("연결 검증 · 출력이 같은 호출 교체와 검토 중 다른 파일 변경은 사본 저장 전에 거절")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    cli = parser.parse_args()
    with TemporaryDirectory(prefix="om-app-") as tmp:
        suite = Suite(Path(tmp), cli.exe.absolute())
        settlement(suite)
        pinned(suite)
        direct(suite)
        scope(suite)
        row_limit(suite)
        effects(suite)
        fault(suite)
        packages(suite)
        negative(suite)
