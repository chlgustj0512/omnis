"""One request must update every selected direct consumer or publish nothing."""
import argparse
import json
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory

from check_refactor import ROOT, SHOP, Refusal, Suite, group, read, refactor, run


def check(home, exe):
    suite = Suite(home, exe)
    p = home/"한 폴더"
    shutil.copytree(SHOP, p)
    left, right = p/"가.ons", p/"나.ons"
    # An alias in the second app collides with the first app's destination.
    # A third app uses only the untouched module of the same package.
    for app, lib, module, alias, expr in (
            ("정산", left, "계산", "별도", "별도::차감(원가:11,할인:4)"),
            ("기본", left, "기본", "표준", "표준::기본값()"),
            ("비교", right, "외부", "가격", "가격::차감(원가:11,할인:4)")):
        run(exe, "lock", p/(app+".lock"), lib, module, alias)
        (p/(app+".omni")).write_bytes(f"1 함수 주함수\n1-1 출력 정수\n1-2 반환 {expr}\n".encode())
    args = [p/"가게.omni", "extract", "가격::차감", "중간", "기초",
            "--then", "bundle", "가격::차감", "가격표", "--then", "move", "가격", "별도",
            "--lock", p/"가게.lock"]
    # A genuine second revision with the same package identity.
    older, _ = suite.edit("다른판본", p/"가게.omni", "bundle", "가격::차감", "과거표", "--lock", p/"가게.lock")
    run(exe, "lock", p/"구판.lock", older/"가.ons", "계산", "별도")
    shutil.copyfile(p/"정산.omni", p/"구판.omni")
    initial = group(p)
    preview = json.loads(run(*suite.tool, *args[:-2], "--siblings"))
    assert preview["excludedLocks"] == {"구판.lock": "differentRevision"}
    assert set(preview["consumers"]) == {"정산.omni", "기본.omni", "비교.omni"}
    assert all(step["consumers"] == preview["consumers"] for step in preview["steps"])
    dest, report = suite.edit("함께 변경", *args, "--siblings", "--expect", preview["basis"])
    assert group(p) == initial and "구판.lock" not in group(dest) and "구판.omni" not in group(dest)
    assert report["consumers"] == preview["consumers"]
    assert report["consumers"]["정산.omni"][0]["value"] == "7"
    assert set(report["changed"]) == {"가.ons", "나.ons", "정산.lock", "가게.lock", "기본.lock", "비교.lock"}
    for name, owner, module, alias in (("정산", "나.ons", "계산", "별도"),
                                       ("기본", "가.ons", "기본", "표준"), ("비교", "나.ons", "외부", "가격")):
        link, = read(dest/(name+".lock"))["imports"]
        lib = read(dest/owner)
        assert link == dict(packageId=lib["packageId"], revision=lib["revision"], module=module, alias=alias)
        assert (dest/(name+".omni")).read_bytes() == (p/(name+".omni")).read_bytes()
    # The original client has direct links to both packages, while the other
    # apps need only one library apiece. Restore all links in a second edit.
    back, _ = suite.edit("되돌리기", dest/"가게.omni", "move", "가격", "기준",
                         "--lock", dest/"가게.lock", "--siblings")
    assert read(back/"정산.lock")["imports"][0]["packageId"] == read(left)["packageId"]
    assert read(back/"비교.lock") == read(p/"비교.lock")
    run(exe, "lock", p/"혼합.lock", older/"가.ons", "계산", "별도", right, "외부", "타사")
    suite.edit("혼합 거절", *args, "--siblings", error="E_MIXED")
    (p/"혼합.lock").unlink()
    src = p/"정산.omni"
    old = src.read_bytes()
    src.write_bytes(old + b"\n")
    suite.edit("원문 변경", *args, "--siblings", "--expect", preview["basis"], error="E_STALE")
    src.write_bytes(old.replace(b"11", b"invalid"))
    suite.edit("다른 앱 오류", *args, "--siblings", error="E_CONSUMER")
    src.unlink()
    suite.edit("빠진 원문", *args, "--siblings", error="E_CONSUMER")
    src.write_bytes(old)
    (p/"새.lock").write_bytes(b"invalid")
    suite.edit("깨진 잠금", *args, "--siblings", error="E_SCAN")
    (p/"새.lock").write_bytes((p/"구판.lock").read_bytes())
    suite.edit("새 잠금", *args, "--siblings", "--expect", preview["basis"], error="E_STALE")
    (p/"새.lock").unlink()
    assert group(p) == initial
    # The main app still returns the expected value. Only the second app
    # changes behaviour, and both versions still compile.
    class BrokenConsumer(refactor.Project):
        def check_consumers(self, directory, phase):
            if phase == "after":
                path = directory/"정산.omni"
                path.write_bytes(path.read_bytes().replace(b"11", b"12"))
            return super().check_consumers(directory, phase)

    args = argparse.Namespace(source=p/"가게.omni", lock=p/"가게.lock", exe=exe, library=[], siblings=True,
                              target="가격", action="move", item="별도", name=None, expect=None,
                              cases=[["주함수"]], out=home/"실패한 사본", show=False, then=[])
    for cls, code in ((BrokenConsumer, "E_BEHAVIOR"), (refactor.Project, "E_STALE")):
        with TemporaryDirectory(dir=home) as work:
            project = cls(args, Path(work))
            try:
                result = project.verify()
                if cls is refactor.Project:
                    (p/"새.lock").write_bytes((p/"구판.lock").read_bytes())
                project.publish(result)
            except Refusal as exc:
                assert code in str(exc) and not args.out.exists(), exc
            else:
                raise AssertionError(code)
            if cls is refactor.Project:
                (p/"새.lock").unlink()
            assert group(p) == initial
    print("연결 앱 검사 통과 · 앱 4개 동시 변경 3단계, 구판 1개 분리, 이동 복원, 거절 8건")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    with TemporaryDirectory(prefix="연결 앱 ") as tmp:
        check(Path(tmp), parser.parse_args().exe.absolute())
