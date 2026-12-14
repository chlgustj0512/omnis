"""Verify artifacts. --deep includes rebuilding from source, --external needs HDL test tools."""
from pathlib import Path
import re
import statistics
import sys
import tempfile

from check_logic import (OUT, BUILD, SECOND, ROOT, OLD, PARENT, EXE, IMAGE, WRITER, read, digest,
                         check, copy_same, driver)
import guard_logic
import logic_page
import package_logic
import regress_logic
from verify_portable import hashes

VER = OUT/"verification.json"
DOC = ROOT/"docs/implementation/LOGIC.md"


def verify():
    parent = OLD/"verification.json"
    assert digest(parent) == "9daf3714c9712650dadf3deb272bbefcb73163a2de4e7e2d130f056837b41b72"
    prev = read(parent)
    for scope, folder in [("sourceSha256", ROOT), ("outputSha256", OLD)]:
        for rel, h in prev[scope].items():
            assert digest(folder/rel) == h, rel
    assembly = read(OUT/"assembly.json")
    assert assembly["parent"] == digest(PARENT)
    assert assembly["binary"] == digest(EXE) == digest(OUT/"omnis.exe") == digest(SECOND/"omnis.exe")
    assert assembly["size"] == EXE.stat().st_size
    assert assembly["rebuilt"]["sources"] == 51 and assembly["rebuilt"]["passes"] == 2
    for directory in BUILD, SECOND:
        for file, h in assembly["files"].items():
            assert digest(directory/file) == h
    assert regress_logic.audit() == 39 and read(OUT/"legacy.json")["binary"] == digest(EXE)
    for item in ("clock", "circuits"):
        path = BUILD / ("omnis-"+item+".json")
        report = read(path)
        assert report == dict(read(OLD/("release-"+item+".json")), executable_sha256=digest(EXE))
        if "--record" in sys.argv:
            copy_same(path, OUT/(item+".json"))
        assert read(OUT/(item+".json")) == report
    circuits = read(OUT/"circuits.json")
    clock = read(OUT/"clock.json")
    assert len(circuits["cases"]) == circuits["sat"] == 42 and circuits["negative_control"]
    assert clock["events"] == 741 and len(clock["cases"]) == 8 and clock["four_state_input_combinations"] == 64
    assert read(OUT/"distribution.json") == dict(read(OLD/"distribution.json"), binary=digest(EXE))
    assert read(OUT/"external.json") == dict(read(OLD/"external.json"), compiler=digest(EXE))
    proof = read(OUT/"external.json")
    assert proof["pulses"] == 8448
    charts = read(OUT/"traces.json")
    for kind, label, count in [("circuit", "combinational", 71), ("clock", "sequential", 102)]:
        rows = charts[kind]
        assert rows["writerSha256"] == digest(IMAGE) and len(rows["lines"]) == count
        assert rows["sha256"] == proof[label]["file"] and proof[label]["negative"]
    check("traces")
    check("edges")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        assert guard_logic.refuse(Path(d)) == read(OUT/"guard.json")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        assert package_logic.inspect(Path(d)) == read(OUT/"package.json")
    assert logic_page.render() == logic_page.PAGE.read_bytes()
    h = digest(logic_page.PAGE)
    assert read(OUT/("screen-"+h[:10]+".json")) == dict(page=h, widths=[360,1080], states=512, lines=173, external=0)
    time = read(OUT/"timings.json")
    assert time["before"] == digest(PARENT) and time["after"] == digest(EXE)
    for k, ref in (("single", charts["circuit"]["sha256"]), ("clock", charts["clock"]["sha256"]),
                   ("signed64", read(OUT/"edges.json")["sum"])):
        row = time["cases"][k]
        assert row["sha256"] == ref
        for arm in ("before", "after"):
            values = row["ns"][arm]
            assert len(values) == 11 and min(values) > 0
            assert statistics.median(values)/1e6 == row["medianMs"][arm]
    for path in (ROOT/"README.md", DOC):
        text = path.read_text("utf8").split("**AI 편집 실험 ·")[0]
        assert "15-1-4" in text
        for link in re.findall(r"\]\((.*?)\)", text):
            target = (path.parent / link).resolve()
            assert target == VER or target.is_file(), target
    if "--deep" in sys.argv:
        check("assembly")
        check("distribution")
    if "--external" in sys.argv:
        check("external")
    src = [*(ROOT/k for k in prev["sourceSha256"]), ROOT/"build-logic.ps1", DOC, WRITER,
           *(ROOT/"src/bootstrap/portable").glob("logic*"), logic_page.TEMPLATE,
           *(ROOT/"tests"/filename for filename in ("regress_logic.py", "guard_logic.py", "probe-logic.ps1",
              "check_logic.py", "time_logic.py", "logic_page.py", "package_logic.py", "verify_logic.py"))]
    return dict(format="omnis-logic-verification/1", previous=digest(parent), writer=digest(IMAGE),
                executable=digest(EXE), package=digest(package_logic.ZIP), suites=39, pulses=proof["pulses"],
                proofs=circuits["sat"], samples=clock["events"], sourceSha256=hashes(ROOT, src),
                outputSha256=hashes(OUT, [p for p in OUT.rglob("*") if p.is_file() and p!=VER]))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data = verify()
    if "--record" in sys.argv:
        driver.sealed(VER, data)
    assert read(VER) == data
    print("PASS", digest(VER), len(data["sourceSha256"]), len(data["outputSha256"]))
