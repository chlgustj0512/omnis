"""An old and a new revision can coexist without exempting either app from verification."""
import argparse
import json
from pathlib import Path
from shutil import copyfile, copytree
from tempfile import TemporaryDirectory

from check_binary_stream import APPS, ENTRIES, LIB, LOCK, audio, check_case, maps
from check_fold_refactor import reject
from check_refactor import CLI, SHOP, Suite, digest, named, nodes, read, refactor, run, sub
from check_workspace import tree

WAVE = "녹음.omni"
LAND = "그림/지형.omni"
KEEP = ["--keep-app", WAVE]
GROUP = ["bundle", "바이트::정수읽기", "수형식", "--fields", "너비", "큰쪽먼저", "부호있음"]


def fixture(home):
    work = home / "시작"
    (work / LAND).parent.mkdir(parents=True)
    copyfile(LIB, work / LIB.name)
    cases = ["--usage"]
    for app, source, flag in [(WAVE, audio, ["--app-fold-case", WAVE]), (LAND, maps, ["--fold-case"])]:
        copyfile(APPS / Path(app).name, work / app)
        copyfile(LOCK, (work / app).with_suffix(".lock"))
        data = home / (Path(app).stem + ".bin")
        data.write_bytes(max((raw for raw, answer in source() if isinstance(answer, dict)), key=len))
        cases.extend([*flag, *ENTRIES, data])
    return work, cases


def timings(suite, work, cases, prior):
    """Optional, interleaved end-to-end timings. The memory counter excludes child processes."""
    from statistics import median
    from windows_memory import measure

    python, *tool = suite.tool
    request = [work / LAND, *GROUP, "--workspace", work]
    variants = {"연결 조회": [*tool, *request, *KEEP, "--list-apps"],
                "함께": [*tool, *request, *cases],
                "지형만": [*tool, *request, *KEEP, *cases]}
    if prior:
        previous = variants["함께"].copy()
        previous[previous.index(CLI)] = prior
        variants["이전판 함께"] = previous
    readings = {name: [] for name in variants}
    before = tree(work)
    for i in range(5):
        keys = list(variants)
        for name in keys[i % len(keys):] + keys[:i % len(keys)]:
            code, out, err, counters = measure(suite.home, python, list(map(str, variants[name])))
            assert code == 0 and not err, err.decode()
            row = json.loads(out)
            if name == "연결 조회":
                assert row["apps"][WAVE]["keep"] and not row["executed"]
            else:
                assert ("녹음.lock" in row["changed"]) == (name != "지형만")
                assert row["results"] and row["consumers"][WAVE]
            readings[name].append(dict(counters, calls=row["compilerCalls"]))
    assert tree(work) == before
    for name, rows in readings.items():
        print(name, [r["ms"] for r in rows], {k: median(r[k] for r in rows) for k in rows[0]})


def media(suite, work, cases):
    home, exe = suite.home, suite.exe
    baseline = tree(work)
    request = [work / LAND, *GROUP, "--workspace", work]
    plan = json.loads(run(*suite.tool, *request, *KEEP, "--list-apps"))
    assert not plan["executed"] and plan["compilerCalls"] == 0 and not plan["excludedLocks"]
    assert set(plan["apps"]) == {WAVE, LAND}
    for app, row in plan["apps"].items():
        assert row["keep"] == (app == WAVE)
        assert row["lock"] == Path(app).with_suffix(".lock").as_posix()
        assert row["imports"] == [dict(read(LOCK)["imports"][0], file=LIB.name)]
    assert tree(work) == baseline
    both, one = home / "함께", home / "지형만"
    records = {}
    for dest, flags in [(both, []), (one, KEEP)]:
        args = [*request, *cases, *flags]
        preview = json.loads(run(*suite.tool, *args))
        if flags:
            suite.edit("선택 해제", *request, *cases, "--expect", preview["basis"], error="E_STALE")
        report = json.loads(run(*suite.tool, *args, "--expect", preview["basis"], "--out", dest))
        records[dest] = report
        assert report["after"] == tree(dest) and report["before"] == baseline == tree(work)
        assert report["consumers"] == preview["consumers"] and report["results"] == preview["results"]
        assert report["consumerLocks"] == {WAVE: "녹음.lock"}
        change = report["change"]
        doc = read(dest / LIB.name)
        old = read(LIB)
        function = named(old, "정수읽기")
        assert change["functionId"] == function["id"] and change["fields"] == GROUP[4:]
        assert sub(old, function)[:8] == sub(doc, nodes(doc)[function["id"]])[:8]
        assert set(nodes(old)) <= nodes(doc).keys() and old["packageId"] == doc["packageId"]
        assert doc["revision"] != old["revision"]
        helper = sub(doc, named(doc, "정수읽기구현"))
        assert [slot["attributes"]["name"] for slot in helper[:5]] == ["조각", "기준", "시작", "앞", "묶은값"]
        record = nodes(doc)[helper[4]["attributes"]["type"][1]]
        assert record["kind"] == "record" and record["attributes"]["name"] == "수형식"
        assert [slot["attributes"]["name"] for slot in sub(doc, record)] == GROUP[4:]
        for app in (LAND, WAVE):
            retained = bool(flags and app == WAVE)
            lock = (dest / app).with_suffix(".lock")
            entry = read(lock)["imports"][0]
            expected = old if retained else doc
            assert entry == dict(read(LOCK)["imports"][0], revision=expected["revision"])
            if flags:
                binding = report["appBindings"][app]
                assert binding["keep"] == retained
                assert binding["lock"] == lock.relative_to(dest).as_posix()
                assert binding["imports"] == [dict(entry, file=binding["imports"][0]["file"])]
            assert (dest / app).read_bytes() == (work / app).read_bytes()
            start, end = (report["usage"][phase][app] for phase in ("before", "after"))
            stats = [row["samples"][0]["instructions"] for row in (start, end)]
            assert (start["imageSha256"] == end["imageSha256"]) == retained
            if retained:
                assert stats[0] == stats[1] and report["keptImages"] == {WAVE: start["imageSha256"]}
            print(dest.name, app, "· 명령", *stats, "· 최고", start["samples"][0]["gcPeakBytes"],
                  end["samples"][0]["gcPeakBytes"], "· 파일", start["imageBytes"], end["imageBytes"],
                  "· 실행기 호출", report["compilerCalls"])
    pinned = records[one]["appBindings"][WAVE]["imports"][0]["file"]
    assert records[one]["appBindings"][LAND]["imports"][0]["file"] == LIB.name
    assert set(records[one]["changed"]) == {"그림/지형.lock", LIB.name, pinned}
    assert set(records[both]["changed"]) == {"그림/지형.lock", LIB.name, "녹음.lock"}
    assert (one / pinned).read_bytes() == LIB.read_bytes()
    assert (one / "녹음.lock").read_bytes() == LOCK.read_bytes()
    # Rebuild without relying on the editor's catalog or on the reported success.
    for app, source in [(WAVE, audio), (LAND, maps)]:
        images = []
        for folder in (work, both, one):
            image = home / (folder.name + Path(app).stem + ".obc")
            lib = folder / (pinned if app == WAVE and folder == one else LIB.name)
            run(exe, "build", folder / app, image, "--lock", (folder / app).with_suffix(".lock"), "--library", lib)
            images.append(image)
        if app == WAVE:
            assert images[0].read_bytes() == images[2].read_bytes()
            wrong = home / "다른판본.obc"
            run(exe, "build", one / WAVE, wrong, "--lock", one / "녹음.lock",
                "--library", one / LIB.name, error="E_REVISION")
            assert not wrong.exists()
        n = failures = 0
        for raw, answer in source():
            outputs = [check_case(exe, image, home / "예시.bin", raw, answer) for image in images]
            assert outputs[0] == outputs[1] == outputs[2]
            n += 1
            failures += isinstance(answer, tuple)
        print(app, "· 원본과 두 사본", n, "건 중 실패 입력", failures)
    # A later edit can explicitly keep a now-different revision without making a third copy.
    edit = ["signature", "바이트::정수읽기구현", "합산", "--order", "기준", "조각", "시작", "앞", "묶은값"]
    for base, operation, dest in [(work, [*GROUP, "--then", *edit], home / "연속"),
                                  (one, edit, home / "재편집")]:
        result = json.loads(run(*suite.tool, base / LAND, *operation, "--workspace", base, *KEEP, *cases, "--out", dest))
        assert result["after"] == tree(dest) and tree(dest).keys() == tree(one).keys()
        assert result["keptImages"] == records[one]["keptImages"]
        assert result["appBindings"][WAVE] == records[one]["appBindings"][WAVE]
        if base == work:
            a, b = result["steps"]
            assert a["after"] == b["before"] and b["change"]["functionId"] == a["change"]["helperId"]
        else:
            assert set(result["changed"]) == {"그림/지형.lock", LIB.name}
    assert tree(work) == baseline and tree(one) == records[one]["after"]
    # Start with the preserved package, add a peer, and split *that* version.
    branch = home / "기존판에서"
    copytree(one, branch)
    copyfile(branch / WAVE, branch / "해설.omni")
    copyfile(branch / "녹음.lock", branch / "해설.lock")
    archive = tree(branch)
    again = home / "다시 분리"
    result = json.loads(run(*suite.tool, branch / WAVE, *GROUP, "--workspace", branch, "--keep-app", "해설.omni",
                            "--fold-case", *ENTRIES, home / "녹음.bin", "--app-fold-case", "해설.omni", *ENTRIES,
                            home / "녹음.bin", "--out", again))
    path = result["appBindings"]["해설.omni"]["imports"][0]["file"]
    assert path != pinned and digest(again / path) == baseline[LIB.name] != digest(again / pinned)
    assert result["excludedLocks"] == {"그림/지형.lock": "differentRevision"} and tree(branch) == archive


def errors(suite, work, cases):
    request = [work / LAND, *GROUP, "--workspace", work]
    args = [*request, *cases]
    before = tree(work)
    for title, app, code in [("대상 자체", LAND, "E_KEEP"), ("없는 앱", "가상.omni", "E_KEEP"),
                             ("외부", "../녹음.omni", "E_PATH")]:
        suite.edit(title, *args, "--keep-app", app, error=code)
    suite.edit("중복", *args, *KEEP, *KEEP, error="E_KEEP")
    suite.edit("증가 금지", *args, *KEEP, "--no-growth", error="E_GROWTH")
    suite.edit("조회뿐", *request, "--list-apps", error="E_SCOPE")
    suite.edit("잘못된 예시", *request, *KEEP, "--fold-case", *ENTRIES, suite.home / "지형.bin",
               "--app-case", WAVE, "없는함수", error="E_CONSUMER")
    suite.edit("동시 변경", work / LAND, "share", "바이트::다음위치", "누적", "반환.바이트수",
               "--also", WAVE, "누적", "반환.바이트수", "--workspace", work, *cases, *KEEP, error="E_KEEP")

    class WrongLock(refactor.Project):
        def check_consumers(self, directory, phase):
            if phase == "after":
                copyfile(directory / self.lock, directory / "녹음.lock")
                self.generated["녹음.lock"] = digest(directory / "녹음.lock")
            return super().check_consumers(directory, phase)

    class WrongLibrary(refactor.Project):
        def build(self, directory, image, app, lock):
            if app == WAVE and directory == self.after:
                lock = self.lock
            super().build(directory, image, app, lock)

    for mutant in (WrongLock, WrongLibrary):
        reject(suite, mutant, [*args, *KEEP], "E_SCOPE")
    assert tree(work) == before


def group(suite):
    root = suite.home / "한잠금"
    copytree(SHOP, root)
    source = root / "가게.omni"
    for name in ("가", "나"):
        copyfile(source, root / (name + ".omni"))
    copyfile(root / "가게.lock", root / "공유.lock")
    args = [source, "move", "가격", "별도", "--workspace", root, "--keep-app", "가.omni"]
    pairs = ["--pair", "공유.lock", "가.omni", "--pair", "공유.lock", "나.omni"]
    suite.edit("주 잠금", *args, "--pair", "가게.lock", "가.omni", *pairs[3:], error="E_KEEP")
    suite.edit("부분 잠금", *args, *pairs, error="E_KEEP")
    before = tree(root)
    out, result = suite.edit("공동 보존", *args, *pairs, "--keep-app", "나.omni")
    assert tree(root) == before and digest(out / "공유.lock") == before["공유.lock"]
    kept = result["appBindings"]["가.omni"]
    assert kept == result["appBindings"]["나.omni"] and kept["keep"]
    assert len(list(out.glob("*.ons"))) == 4
    for entry in kept["imports"]:
        name = entry["file"]
        assert digest(out / name) in (before["가.ons"], before["나.ons"])
        assert read(out / name)["revision"] == entry["revision"]


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--measure", action="store_true")
    parser.add_argument("--prior-editor", type=Path, help="이전판 refactor.py와 함께 미리보기 비용 비교")
    options = parser.parse_args()
    with TemporaryDirectory(prefix="옴니스 판본 ") as tmp:
        checks = Suite(Path(tmp), options.exe.resolve())
        root, probes = fixture(checks.home)
        if options.measure or options.prior_editor:
            timings(checks, root, probes, options.prior_editor.resolve() if options.prior_editor else None)
            raise SystemExit(0)
        media(checks, root, probes)
        errors(checks, root, probes)
        group(checks)
        print("판본 유지 · 녹음과 지형, 적용 범위 변경, 두 단계와 재편집, 공유 잠금과 모듈 이동 통과")
