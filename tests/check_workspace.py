"""Multi-folder refactoring. Check bindings, original bytes and every selected entry."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from check_refactor import DATA, ROOT, SHOP, Refusal, Suite, digest, read, refactor, run


def tree(root):
    return {p.relative_to(root).as_posix(): digest(p) for p in root.rglob("*") if p.is_file()}


def inspect(home, exe):
    suite = Suite(home, exe)
    w = home/"여러 가게"
    shutil.copytree(SHOP, w/"가게")
    shutil.copytree(DATA/"정산", w/"정산")
    primary = w/"가게/가게.omni"
    left, right = w/"가게/가.ons", w/"가게/나.ons"
    replica = w/"다른 폴더/중첩/가.ons"
    replica.parent.mkdir(parents=True)
    shutil.copyfile(left, replica)
    # A package referenced only in a later step and a non-matching app/lock name.
    audit = w/"다른 폴더/보고.omni"
    audit.write_bytes("1 함수 보고\n1-1 출력 정수\n1-2 반환 가격::차감(원가:10,할인:4)\n".encode())
    run(exe, "lock", w/"정산/별칭.lock", right, "외부", "가격")
    pair = ["--pair", "정산/별칭.lock", "다른 폴더/보고.omni",
            "--app-case", "다른 폴더/보고.omni", "보고"]
    cash = "정산/가게.omni"
    cases = ["--app-case", cash, "주함수", "--app-case", cash, "차액", 3, 7]
    # One more app intentionally shares the primary lock file.
    shared = "다른 폴더/별도 서비스.omni"
    shutil.copyfile(primary, w/shared)
    share = ["--pair", "가게/가게.lock", shared]
    stale, _ = suite.edit("다른 판본", SHOP/"가게.omni", "bundle", "가격::차감", "구판표",
                          "--lock", SHOP/"가게.lock")
    run(exe, "lock", w/"정산/보관.lock", stale/"가.ons", "계산", "단가")
    shutil.copyfile(w/cash, w/"정산/보관.omni")
    before = tree(w)
    args = [primary, "extract", "가격::차감", "중간", "기초", "--workspace", w]
    sequence = [*args, "--then", "bundle", "가격::차감", "가격표", "--then", "move", "가격", "별도"]
    all_apps = [*sequence, *pair, *share, *cases]
    # Siblings mode deliberately cannot see any of the consumers in other folders.
    local = json.loads(run(*suite.tool, primary, "move", "가격", "별도", "--siblings"))
    assert not local["consumers"] and set(local["changed"]) == {"가게.lock", "가.ons", "나.ons"}
    # The report app uses a different package. It is unaffected until move.
    short = json.loads(run(*suite.tool, *args, *cases))
    assert short["excludedLocks"] == {"정산/보관.lock": "differentRevision", "정산/별칭.lock": "unrelated"}
    assert list(short["consumers"]) == [cash]
    preview = json.loads(run(*suite.tool, *all_apps, "--show"))
    output = home/"일괄 변경"
    report = json.loads(run(*suite.tool, *all_apps, "--expect", preview["basis"], "--out", output))
    assert tree(w) == before and tree(output) == report["after"]
    assert report["consumerLocks"] == {cash: "정산/가게.lock", "다른 폴더/보고.omni": "정산/별칭.lock",
                                      shared: "가게/가게.lock"}
    assert report["excludedLocks"] == {"정산/보관.lock": "differentRevision"}
    assert "정산/보관.omni" not in report["after"] and "정산/보관.lock" not in report["after"]
    assert set(report["changed"]) == {"가게/가.ons", "가게/나.ons", "가게/가게.lock", "정산/가게.lock",
                                      "정산/별칭.lock", "다른 폴더/중첩/가.ons"}
    assert all(r["consumers"] == preview["consumers"] for r in report["steps"])
    assert [r["value"] for r in report["consumers"][cash]] == ["7", "-4"]
    assert report["consumers"][shared] == report["results"]
    assert report["consumers"]["다른 폴더/보고.omni"][0]["value"] == "6"
    assert (output/replica.relative_to(w)).read_bytes() == (output/"가게/가.ons").read_bytes()
    assert len(report["packageCopies"]) == 1
    for name, lock in report["consumerLocks"].items():
        assert digest(output/name) == before[name]
        for link in read(output/lock)["imports"]:
            lib = read(output/("가게/가.ons" if link["module"] == "기본" else "가게/나.ons"))
            assert (link["packageId"], link["revision"]) == (lib["packageId"], lib["revision"])
    # Use the saved hierarchy as the next input. Rebinding must remain possible.
    back = home/"재편집"
    run(*suite.tool, output/"가게/가게.omni", "move", "가격", "기준", "--workspace", output,
        *pair, *share, *cases, "--out", back)
    assert read(back/"정산/가게.lock")["imports"][0]["packageId"] == read(left)["packageId"]
    assert (back/"정산/별칭.lock").read_bytes() == (w/"정산/별칭.lock").read_bytes()

    suite.edit("대응 원문 불명", *sequence, error="E_CONSUMER")
    suite.edit("예시 누락", *sequence, *pair[:3], error="E_CONSUMER")
    suite.edit("겹치는 원문", *sequence, *pair, "--pair", "가게/가게.lock", cash, error="E_PATH")
    suite.edit("실수로 다른 앱", *args, "--app-case", "정산/보관.omni", "주함수", error="E_CASE")
    suite.edit("경로 범위 이탈", *args, "--pair", "정산/가게.lock", "../밖.omni", error="E_PATH")
    suite.edit("작업 영역 이탈", *args, "--library", SHOP/"가.ons", error="E_ROOT")
    suite.edit("유지 조건 변경", *all_apps[:-1], 8, "--expect", preview["basis"], error="E_STALE")
    suite.edit("잘못 지정한 잠금", *args, *pair, error="E_PAIR")
    replica.write_bytes(replica.read_bytes()+b" ")
    suite.edit("같은 판본 다른 내용", *args, error="E_LIBRARY")
    shutil.copyfile(left, replica)
    assert tree(w) == before

    inject(w, home, exe, cases, before)
    mixed(home, exe, suite)
    print("작업 폴더 검사 통과 · 앱 4개, 실행 예시 5개, 3단계, 저장 후 재편집, 판본 혼합, 거절 13건")


def inject(w, home, exe, cases, before):
    class Alter(refactor.Project):
        def check_consumers(self, directory, phase):
            if phase == "after":
                path = directory/"정산/가게.omni"
                path.write_bytes(path.read_bytes().replace("원가:판매가".encode(), self.change.encode()))
            return super().check_consumers(directory, phase)

    args = argparse.Namespace(source=w/"가게/가게.omni", lock=w/"가게/가게.lock", workspace=w, pair=[],
                              exe=exe, library=[], target="가격::차감", action="extract", item="중간",
                              name="기초", expect=None, cases=[["주함수"]], out=home/"최종 검사 실패",
                              app_case=[cases[1:3], list(map(str, cases[4:]))], show=False, then=[])
    for change, code in (("원가:판매가 + (판매가 - 11)", "E_BEHAVIOR"), ("원가:판매가 + 0", "E_SCOPE"),
                         (None, "E_STALE")):
        with TemporaryDirectory(dir=home) as work:
            project = (Alter if change else refactor.Project)(args, Path(work))
            project.change = change
            try:
                report = project.verify()
                if not change:
                    shutil.copyfile(w/"가게/나.ons", w/"정산/추가.ons")
                project.publish(report)
            except Refusal as exc:
                assert code in str(exc) and not args.out.exists(), exc
                if code == "E_BEHAVIOR":
                    assert "정산/가게.omni" in str(exc) and "2번째" in str(exc)
            else:
                raise AssertionError(code)
            if not change:
                (w/"정산/추가.ons").unlink()
            assert tree(w) == before


def mixed(home, exe, suite):
    p = home/"두 판본"
    shutil.copytree(SHOP, p)
    older, _ = suite.edit("옛 외부", SHOP/"가게.omni", "bundle", "별도::차감", "이전표",
                          "--lock", SHOP/"가게.lock")
    q = p/"지점"
    q.mkdir()
    shutil.copyfile(older/"나.ons", q/"나.ons")
    run(exe, "lock", q/"아침.lock", p/"가.ons", "기본", "다른", q/"나.ons", "외부", "기존")
    (q/"아침.omni").write_bytes("1 함수 주함수\n1-1 출력 정수\n1-2 반환 기존::차감(원가:다른::기본값(),할인:1)\n".encode())
    args = [p/"가게.omni", "move", "가격", "별도", "--workspace", p]
    output = home/"혼합 결과"
    baseline = tree(p)
    report = json.loads(run(*suite.tool, *args, "--out", output))
    assert report["retainedPins"] == {"지점/아침.lock": [read(q/"나.ons")["packageId"]]}
    assert (output/"지점/나.ons").read_bytes() == (q/"나.ons").read_bytes()
    assert (output/"가게.lock").read_bytes() != (p/"가게.lock").read_bytes()
    retained = next(r for r in read(output/"지점/아침.lock")["imports"] if r["alias"] == "기존")
    assert retained["revision"] == read(q/"나.ons")["revision"] and tree(p) == baseline
    run(exe, "lock", q/"저녁.lock", p/"가.ons", "계산", "다른", q/"나.ons", "외부", "기존")
    (q/"저녁.omni").write_bytes("1 함수 주함수\n1-1 출력 정수\n1-2 반환 다른::차감(원가:5,할인:2)\n".encode())
    suite.edit("목적지 판본 충돌", *args, error="E_MIXED")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    with TemporaryDirectory(prefix="옴니스 작업 영역 ") as tmp:
        inspect(Path(tmp), parser.parse_args().exe.absolute())
