"""One package edit across consumers with overlapping, ordered source sets."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_app_tasks import split
from check_fold_refactor import reject
from check_linked_sources import APPS, LOCKS, READER, TOOLS, build, link, sources
from check_linked_units import PUBLIC, main
from check_refactor import ROOT, Suite, digest, named, refactor, run, sub
from check_source_keys import snapshot
from check_upgrade_contracts import package, review
from check_workspace import tree
from test_channels import fn


def shared(suite):
    home, exe = suite.home, suite.exe
    original = {p: digest(p) for p in [*LOCKS.values(), *sources("편집비용"), READER]}
    primary, cost = "tools/조건찾기.omni", "tools/편집비용.lock"
    order = ["tools/" + f.name for f in sources("편집비용")]
    common = [sources("정산")[0], "extract", "수읽기::십진읽기", "계수", "계수계산",
              *link("정산"), "--workspace", ROOT/"src"]
    group = ["--app-sources", cost, *order]
    plan = json.loads(run(*suite.tool, *common, *group, "--list-apps"))
    assert not plan["executed"] and not plan["compilerCalls"]
    assert {k: r["sources"] for k, r in plan["apps"].items()} == {primary: order[:-1], cost: order}
    lookup = json.loads(run(*suite.tool, common[0], "explore", common[2], *common[5:], "--choices"))
    assert lookup["file"] == "stdlib/numbers/수읽기.ons"
    data = home/"비용.csv"
    data.write_bytes("결과,재시도,o200k_base\n수정성공,0,4\n보류정답,0,3\n실패,1,5\n".encode())
    cases = ["--rows-case", "합산시작", "합산누적", "합산완료", "csv", TOOLS/"주문금액.csv",
             '"단가"', '있음("수량")', '있음("상품")', '[일치(열:"상태",내용:"확정")]', "64",
             "--app-rows-case", cost, "비용시작", "비용누적", "비용완료", "csv", data, '"o200k_base"', "[]",
             "--usage", "--run-memory", "64KiB"]
    dest = home/"둘 다"
    saved = json.loads(run(*suite.tool, *common, *group, *cases, "--seen", lookup["seen"], "--out", dest))
    lib = "stdlib/numbers/수읽기.ons"
    assert saved["changed"] == sorted([lib, "tools/정산.lock", cost])
    assert tree(dest) == saved["after"]
    assert all(digest(dest/name) == digest(ROOT/"src"/name) for name in order)
    groups = [["--consumer", app, LOCKS[app], sources(app)[0], *link(app)[:-4], READER] for app in APPS]
    rows = review(exe, dest/lib, *groups, expected=["implementation-changed"] * 2)
    change = saved["change"]
    for app, label, row, info in zip(APPS, (primary, cost), rows, (change, change["consumerChecks"][cost]), strict=True):
        key = "v2." + snapshot(sources(app))[0] + "."
        assert info["inputKeys"]["before"] == key + digest(LOCKS[app])
        assert info["inputKeys"]["after"] == row["candidateInputKey"] == key + digest(dest/"tools"/LOCKS[app].name)
        assert saved["appBindings"][label]["imports"][0]["file"] == lib
        usage = [saved["usage"][phase][label]["samples"] for phase in ("before", "after")]
        print(app, "명령·최고 바이트·시계 눈금", [[(r["instructions"], r["gcPeakBytes"], r["ticks"])
                                             for r in samples] for samples in usage])
    assert len(saved["results"]) == len(saved["consumers"][cost]) == 2
    for r in saved["results"]:
        assert r["result"]["root"]["payload"]["fields"]["총합"]["payload"]["value"] == "13/10"
    for r in saved["consumers"][cost]:
        fields = r["result"]["root"]["payload"]["fields"]
        assert fields["수정당"]["payload"]["value"] == "12" and fields["정답당"]["payload"]["value"] == "6"

    # Same files and same primary. Only the secondary order or retention policy changes.
    guard = ["--expect", saved["basis"]]
    keep = ["--keep-app", cost]
    suite.edit("순서", *common, *group[:-2], *group[-2:][::-1], *cases, *guard, error="E_STALE")
    suite.edit("유지 변경", *common, *group, *keep, *cases, *guard, error="E_STALE")
    for i, (spec, error) in enumerate([([*group, order[0]], "E_PAIR"), (group*2, "E_PAIR"),
                                        (group[:3], "E_PAIR"), ([*group, "../밖.omni"], "E_PATH")]):
        suite.edit(f"잘못된 묶음{i}", *common, *spec, *cases, error=error)
    kept = home/"유지"
    args = [*common, *group, *cases, *keep, "--then", "extract", "수읽기::계수계산", "반환", "다시계산"]
    report = json.loads(run(*suite.tool, *args, "--out", kept))
    old = report["appBindings"][cost]["imports"][0]["file"]
    assert tree(kept) == report["after"] and report["changed"] == sorted([lib, "tools/정산.lock", old])
    assert digest(kept/old) == digest(READER) and digest(kept/cost) == digest(LOCKS["편집비용"])
    image = home/"비용.obc"
    build(exe, "편집비용", image, True)
    assert report["keptImages"] == {cost: digest(image)}
    for step in report["steps"]:
        keys = step["change"]["consumerChecks"][cost]["inputKeys"]
        assert keys["before"] == keys["after"] == change["consumerChecks"][cost]["inputKeys"]["before"]
    assert all(digest(p) == h for p, h in original.items())
    print("공용 패키지 두 앱 · 정산과 편집비용의 검토 키, 입력 순서, 한도, 두 단계 판본 유지 확인")


def targeted(suite):
    work = suite.home/"범위"
    work.mkdir()
    lib = package(suite.exe, work, "공용", fn(1, "price" + PUBLIC, [("x", "integer")], "integer", ["return x"]) +
                  fn(2, "seven" + PUBLIC, [], "integer", ["return 7"]))
    first = work/"입구.omni"
    first.write_bytes(main("A::price(x:amount())").encode())
    for name, value in [("a", 7), ("b", 8)]:
        run(suite.exe, "lock", work/(name+".lock"), lib, "M", "A")
        (work/(name+".omni")).write_bytes(fn(2, "amount", [], "integer", [f"return {value}"]).encode())
    before = tree(work)
    common = [first, "extract", "A::price", "반환", "helper", "--source", work/"a.omni",
              "--lock", work/"a.lock", "--workspace", work, "--case", "main"]
    args = [*common, "--app-sources", "b.lock", first.name, "b.omni", "--app-case", "b.lock", "main"]
    preview = json.loads(run(*suite.tool, *args))
    assert preview["results"][0]["value"] == "7" and preview["consumers"]["b.lock"][0]["value"] == "8"

    class Wrong(refactor.Project):
        def write(self, file, doc):
            # A valid program, still correct for the primary, now wrong only for b.
            target = sub(doc, named(doc, "helper"))[-1]
            target["attributes"] = sub(doc, named(doc, "seven"))[-1]["attributes"].copy()
            return super().write(file, doc)

    reject(suite, Wrong, args, "E_BEHAVIOR", "b.lock")
    assert tree(work) == before
    second = work/"b.omni"
    second.write_bytes(second.read_bytes().replace(b"return 8", b"return 7"))
    assert tree(work) != before
    suite.edit("이전 판본", *args, "--expect", preview["basis"], error="E_STALE")
    print("추가 앱만 오답인 변경과 추가 원문만 달라진 미리보기 거절")

    # Only the secondary application transfers a reader. The other app
    # has neither its entry point nor its file permissions.
    text = (ROOT/"examples/files/읽기인계.omni").read_text(encoding="utf8")
    worker, app = split(work, text, "2 함수")
    # Explore a single-file primary before adding the multi-file consumer.
    first.write_bytes(main("A::price(x:7)").encode())
    scope = ["--lock", work/"a.lock", "--workspace", work]
    seen = json.loads(run(*suite.tool, first, "explore", "A::price", *scope))["seen"]
    args = [*common[:5], *scope, "--case", "main", "--seen", seen,
            "--app-sources", "b.lock", worker.name, app.name,
            "--app-task-case", "b.lock", "주함수", "file:자료", "--task-file", "자료", ROOT/"examples/files/인사.txt"]
    report = json.loads(run(*suite.tool, *args))
    check, = report["change"]["consumerChecks"]["b.lock"]["readerChecks"]
    assert check["entry"] == "주함수" and check["findings"] == 0
    assert "readerChecks" not in report["change"]
    for row in report["consumers"]["b.lock"]:
        assert row["value"] == "성공(성공(있음(79)))" and row["tasks"]["files"]["moves"] == 1
    first.write_bytes(main("A::price(x:8)").encode())
    suite.edit("조회 후 변경", *args, error="E_STALE")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    with TemporaryDirectory() as tmp:
        suite = Suite(Path(tmp), parser.parse_args().exe.resolve())
        targeted(suite)
        shared(suite)
