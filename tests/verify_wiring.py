"""Verify artifacts. --deep includes rebuilding from source, --external needs HDL test tools."""
from pathlib import Path
import re
import statistics
import sys
import tempfile

from check_wiring import (OUT, BUILD, SECOND, ROOT, OLD, PARENT, EXE, IMAGE, WRITER, read, digest,
                         check, copy_same, driver)
import guard_wiring
import package_wiring
import profile_wiring
import route_wiring
import regress_wiring
from verify_portable import hashes

VER = OUT/"verification.json"
DOC = ROOT/"docs/implementation/WIRING.md"


def verify():
    parent = OLD/"verification.json"
    assert digest(parent) == "087232e30d83f9ff867ccc829240f3c64efd27054c7793224771f122759d5843"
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
    assert regress_wiring.audit() == 39 and read(OUT/"legacy.json")["binary"] == digest(EXE)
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
        assert guard_wiring.refuse(Path(d)) == read(OUT/"guard.json")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        assert package_wiring.inspect(Path(d)) == read(OUT/"package.json")
    routes = read(OUT/"routes.json")
    assert routes["image"] == digest(IMAGE) and routes["binary"] == digest(EXE)
    assert routes["symbols"] == 16384 and routes["maxReply"] == 256
    assert len(routes["graphs"]) == 160 and sum(routes["rejected"].values()) == 26
    assert len(read(OUT/"guard.json")["rejected"]) == 11
    metrics = read(OUT/"profile.json")
    assert metrics["fields"] == profile_wiring.FIELDS
    for arm in ("before","after"):
        assert metrics["binaries"][arm] == digest(BUILD/"profile"/arm/"measure.exe")
    time = read(OUT/"timings.json")
    assert time["before"] == digest(PARENT) and time["after"] == digest(EXE)
    for k, ref in (("single", charts["circuit"]["sha256"]), ("clock", charts["clock"]["sha256"]),
                   ("signed64", read(OUT/"edges.json")["sum"])):
        row = time["cases"][k]
        detail = metrics["cases"][k]
        assert row["sha256"] == ref == detail["sha256"]
        assert detail["medianMs"] == profile_wiring.medians(detail["samples"])
        for arm in ("before", "after"):
            values = row["ns"][arm]
            assert len(values) == 11 and min(values) > 0
            assert statistics.median(values)/1e6 == row["medianMs"][arm]
    for path in (ROOT/"README.md", DOC):
        text = path.read_text("utf8").split("**회로 한 줄 따라가기 ·")[0]
        assert "15-1-5" in text
        for link in re.findall(r"\]\((.*?)\)", text):
            target = (path.parent / link).resolve()
            assert target == VER or target.is_file(), target
    if "--deep" in sys.argv:
        assert route_wiring.check() == routes
        check("assembly")
        check("distribution")
    if "--external" in sys.argv:
        check("external")
    src = [*(ROOT/k for k in prev["sourceSha256"]), ROOT/"build-wiring.ps1", DOC, WRITER,
           *(ROOT/"src/bootstrap/portable").glob("wiring*"),
           *(ROOT/"tests").glob("*_wiring.py"), ROOT/"tests/probe-wiring.ps1"]
    return dict(format="omnis-wiring-verification/1", previous=digest(parent), writer=digest(IMAGE),
                executable=digest(EXE), package=digest(package_wiring.ZIP), suites=39, pulses=proof["pulses"],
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
