"""Verify artifacts. --deep includes rebuilding from source, --external needs HDL test tools."""
from pathlib import Path
import re
import statistics
import sys
import tempfile

from check_gates import (OUT, BUILD, SECOND, ROOT, OLD, PARENT, EXE, IMAGE, WRITER, read, digest,
                         check, copy_same, driver)
import guard_gates
import package_gates
import control_gates
import explain_gates
import page_gates
import truth_gates
import regress_gates
from verify_portable import hashes

VER = OUT/"verification.json"
DOC = ROOT/"docs/implementation/GATES.md"


def verify():
    parent = OLD/"verification.json"
    assert digest(parent) == "833f05d6002b1ddbfdf7c9b248a3979e16680a518ee0d6b72d9ac7a56b670c53"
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
    assert regress_gates.audit() == 39 and read(OUT/"legacy.json")["binary"] == digest(EXE)
    for item in ("clock", "circuits"):
        path = BUILD / ("omnis-"+item+".json")
        report = read(path)
        assert report == dict(read(OLD/(item+".json")), executable_sha256=digest(EXE))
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
        assert guard_gates.refuse(Path(d)) == read(OUT/"guard.json")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        assert package_gates.inspect(Path(d)) == read(OUT/"package.json")
    assert len(read(OUT/"guard.json")["rejected"]) == 13
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        demo = explain_gates.test(Path(d))
        assert demo == read(OUT/"explain.json")
    assert page_gates.PAGE.read_bytes()==page_gates.render()
    h = digest(page_gates.PAGE)
    assert read(OUT/("screen-"+h[:10]+".json")) == dict(page=h,widths=[360,1080],inputPairs=16,shortcuts=3,external=0)
    truth = read(OUT/"truth.json")
    assert truth["binary"]==digest(EXE) and truth["previous"]==digest(PARENT)
    assert truth["plan"]==demo["plan"]["rulesSha256"]
    assert truth["checks"]==demo["checks"]==dict(gateChecks=480,selectorChecks=92,bitChecks=32)
    assert [(c["inputs"],c["samples"]) for c in truth["cases"]]==[(64,129),(256,513)]
    control = read(OUT/"control.json")
    assert control["before"]==digest(PARENT) and control["after"]==digest(EXE)
    assert control["outputs"]["emit"]==charts["circuit"]["sha256"]
    assert control["medianMs"]==control_gates.medians(control["ns"])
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
        text = path.read_text("utf8").split("**회로 연결 검사 시험판 ·")[0]
        assert "15-1-6" in text
        for link in re.findall(r"\]\((.*?)\)", text):
            target = (path.parent / link).resolve()
            assert target == VER or target.is_file(), target
    if "--deep" in sys.argv:
        check("assembly")
        check("distribution")
    if "--external" in sys.argv:
        check("external")
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            assert truth_gates.test(Path(d))==truth
    src = [*(ROOT/k for k in prev["sourceSha256"]), ROOT/"build-gates.ps1", DOC, WRITER,
           *(ROOT/"src/bootstrap/portable").glob("gates*"), explain_gates.RULES,
           *(ROOT/"tests").glob("*_gates.py"),page_gates.TEMPLATE,
           *(explain_gates.DEMO/k for k in (explain_gates.SOURCE,explain_gates.CLOCK,explain_gates.WAVE))]
    return dict(format="omnis-gates-verification/1", previous=digest(parent), writer=digest(IMAGE),
                executable=digest(EXE), package=digest(package_gates.ZIP), suites=39, rules=truth["plan"], signals=320, pulses=proof["pulses"],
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
