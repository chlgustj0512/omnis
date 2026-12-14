"""Check the frozen comparison, regrade saved edits and verify offline distribution."""
import re
import tempfile
from zipfile import ZipFile
from pypdf import PdfReader
from trial_contrast import (
    ROOT, OUT, EXE, PLAN, PREV, LOCK, SUITE, TOOLS, ARMS, Path, checks, driver,
    digest, read, play, sys, t,
)
import regress_contrast as regression
import audit_contrast as audit
import guard_contrast as guards
import package_contrast as kit
import map_contrast as page
import switch_contrast as sw
import legacy_contrast as legacy
from verify_portable import hashes

VER = OUT / "verification.json"
DOC = PLAN.with_name("CONTRAST.md")
TRIAL = PLAN.with_name("CONTRAST-TRIAL.md")


def check_history():
    assert digest(PREV) == "7df38fc04b3d4d56cb7494c022f5f70b5a2253a2943616f6bba34623d52a4b9c"
    parent = read(PREV)
    for folder, key in ((ROOT, "sourceSha256"), (t.OUT, "outputSha256")):
        for name, expected in parent[key].items():
            assert digest(folder / name) == expected, name
    binary = digest(EXE)
    assert binary == digest(regression.EXE) and regression.audit() == 39
    assert read(OUT / "compatibility.json") == dict(read(t.OUT / "compatibility.json"), binary=binary)
    assert read(OUT / "legacy.json") == dict(
        binary=binary, legacy=digest(t.OUT / "legacy.json"),
        spans=digest(t.OUT / "checks.json"), anchors=digest(t.OUT / "anchors.json"))
    tested = read(OUT / "checks.json")
    assert tested["binary"] == read(OUT / "guards.json")["binary"] == binary
    assert tested["engine"] == digest(checks.ENGINE)
    assert (tested["matrices"], tested["directErrors"], len(tested["rejected"])) == (130, 5, 12)
    return parent


def check_trial():
    assert digest(LOCK) == "d3dc76398e3eea6e7978a4f3f5ec510b50573784fe4dc186b2d99c160dcbb35a"
    assert digest(SUITE) == "2747cc872a48e6e8c7ea547924745414e81c9e2814487a3bf1d18e4a49c67e26"
    result = read(OUT / "trial.json")
    assert (result["episodes"], result["actualModelCalls"]) == (32, 64)
    # audit() also recomputes the trial report from the original requests and replies.
    observed = audit.audit()
    assert observed == read(OUT / "audit.json")
    batch = observed["batch"]
    assert len(batch["records"]) == 16 and batch["images"] == 9
    assert all(r["matchedStates"] == 7 for r in batch["records"])
    for arm in ARMS:
        single, located, ask = (result["summary"][g][arm] for g in ("single", "located", "ask"))
        assert single["tasks"] == 12 and single["wrong"] == 0
        assert located["tasks"] == located["success"] == ask["tasks"] == ask["asked"] == 2
        assert ask["success"] == 0 and ask["perSuccess"] is None
    return result


def check_distribution(result):
    assert kit.guide() == kit.GUIDE.read_bytes()
    assert digest(kit.ZIP) == read(OUT / "package.json")["archive"]
    with ZipFile(kit.ZIP) as z:
        contents = kit.files()
        assert z.testzip() is None and sorted(z.namelist()) == sorted(contents)
        for name, data in contents.items():
            assert z.read(name) == data, name
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as directory:
        # Rebuild from the saved compiler. The independent HDL run has its own record.
        assert sw.run(Path(directory)) == read(OUT / "switch.json")
    assert page.PAGE.read_bytes() == page.render()
    h = digest(page.PAGE)
    assert read(OUT / ("screen-" + h[:10] + ".json")) == dict(
        page=h, widths=[360, 1080], requests=16, combinations=8, external=0)
    pages = [p.extract_text() for p in PdfReader(kit.PDF).pages]
    assert len(pages) == 2 and "상자" in pages[1]
    for path in (PLAN, DOC, TRIAL, PLAN.with_name("AI-EDIT-REVIEW.md"), ROOT / "README.md"):
        s = path.read_text("utf8")
        if path.name == "README.md":
            s = s.split("## ", 2)[1]
        if path.name == "AI-EDIT-REVIEW.md":
            s = s.split("## 2-3-1-106")[0]
        if path not in (PLAN, DOC):
            for item in result["summary"]["single"].values():
                labels = (f'{item["success"]}/{item["tasks"]}', f'{item["perSuccess"]["includingSetupMs"]/1000:.2f}')
                for label in labels:
                    assert label in pages[0] and label in s, (path, label)
        assert ("10-1-3-69" if path == DOC else "2-3-1-107") in s
        for link in re.findall(r"\]\((.*?)\)", s):
            f = (path.parent / link).resolve()
            assert f == VER or f.is_file(), f


def check(deep=False):
    parent = check_history()
    result = check_trial()
    check_distribution(result)
    if deep:
        play(False)
        for test, name in ((checks.tests, "checks"), (guards.test, "guards"), (kit.inspect, "package")):
            with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as directory:
                assert test(Path(directory)) == read(OUT / (name + ".json"))
        assert legacy.check() == read(OUT / "legacy.json")
        regression.goals()
    src = [
        *(ROOT / k for k in parent["sourceSha256"]), *(ROOT / k for k in read(LOCK)["files"]),
        *(ROOT / "tests").glob("*contrast*.py"), page.TEMPLATE, ROOT / "build-contrast.ps1",
        ROOT / "src/bootstrap/portable/contrast.c", ROOT / "src/bootstrap/portable/contrast_data.c",
        checks.KERNEL, checks.DEMO, checks.STATES, sw.SWITCH, sw.CLIENT, TOOLS / "omnis_examples.py",
        PLAN, DOC, TRIAL, kit.PDF, ROOT / "tmp/pdfs/review_contrast.py",
    ]
    return dict(
        format="omnis-contrast-verification/1", previous=digest(PREV), binary=digest(EXE),
        kernel=digest(checks.ENGINE), suites=39, episodes=result["episodes"],
        actualModelCalls=result["actualModelCalls"], protocol=digest(LOCK), cases=digest(SUITE),
        audit=digest(OUT / "audit.json"), archive=digest(kit.ZIP), switches=digest(sw.ZIP),
        sourceSha256=hashes(ROOT, src),
        outputSha256=hashes(OUT, [p for p in OUT.rglob("*") if p.is_file() and p != VER]))


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run with assertions enabled")
    state = check("--deep" in sys.argv)
    if "--record" in sys.argv:
        driver.sealed(VER, state)
    assert read(VER) == state
    print("PASS", digest(VER), len(state["sourceSha256"]), len(state["outputSha256"]))
