"""Verify artifacts. --deep includes rebuilding from source, --external needs HDL test tools."""
from pathlib import Path
import re
import statistics
import sys
import tempfile

from check_readback import (OUT, BUILD, SECOND, ROOT, OLD, PARENT, EXE, IMAGE, WRITER, read, digest,
                         check, copy_same, driver)
import guard_readback
import package_readback
import control_readback
import phase_readback
import replay_readback
import test_bootstrap_expr
import regress_readback
from verify_portable import hashes

VER = OUT/"verification.json"
DOC = ROOT/"docs/implementation/READBACK.md"


def verify():
    parent = OLD/"verification.json"
    assert digest(parent) == "6d3c51e0ca721362766ecaad41b74111910e2d49586f421424e9a9f1d5922cdb"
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
    assert regress_readback.audit() == 39 and read(OUT/"legacy.json")["binary"] == digest(EXE)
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
        assert guard_readback.audit("guard", Path(d)) == read(OUT/"guard.json")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        assert package_readback.inspect(Path(d)) == read(OUT/"package.json")
    assert len(read(OUT/"guard.json")["rejected"]) == 13
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        demo = guard_readback.audit("explain", Path(d))
        assert demo == read(OUT/"explain.json")
    proof_add = read(OUT/"corpus-addendum.json")
    assert proof_add["binary"]==digest(EXE) and proof_add["previous"]==digest(PARENT)
    assert proof_add["reference"]==digest(test_bootstrap_expr.EXE)
    extra = ROOT/"examples/gates/같은계산.omni"
    assert digest(extra)==proof_add["sourceHash"] and proof_add["source"]==extra.relative_to(ROOT).as_posix()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        from test_standalone_build import build, execute
        for k,exe in enumerate((EXE, PARENT, test_bootstrap_expr.EXE)):
            image=Path(d)/f"example{k}.obc"
            if exe==test_bootstrap_expr.EXE:
                # The seed reports successful compilation in text, not as JSON.
                proc=execute(exe,"build",extra,image)
                assert proc.returncode==0 and digest(image)==proof_add["result"]["sha256"]
            else:
                info=build(extra,image,exe=exe)
                assert proof_add["result"]==dict(info,sha256=digest(image))
    replay=read(OUT/"replay.json")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        assert replay_readback.test(Path(d))==replay
    assert replay["board"]["stats"]["normal"]["linkedScanPeakBytes"]==30946
    assert replay["large"]["stats"]["normal"]["linkedScanReuses"]==374
    assert len(replay["errors"])==9
    truth = read(OUT/"truth.json")
    assert truth["binary"]==digest(EXE) and truth["previous"]==digest(PARENT)
    assert truth["plan"]==demo["plan"]["rulesSha256"]
    assert truth["checks"]==demo["checks"]==dict(gateChecks=480,selectorChecks=92,bitChecks=32)
    assert [(c["inputs"],c["samples"]) for c in truth["cases"]]==[(64,129),(256,513)]
    control = read(OUT/"control.json")
    assert control["before"]==digest(PARENT) and control["after"]==digest(EXE)
    assert control["outputs"]["emit"]==charts["circuit"]["sha256"]
    assert control["medianMs"]==control_readback.medians(control["ns"])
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
    for name,arms in (("before",["wiring","gates"]),("after",["gates","readback"])):
        report=read(OUT/f"phases-{name}.json")
        assert report["fields"]==phase_readback.FIELDS
        assert report["tools"]=={a:digest(BUILD/"profile"/a/"measure.exe") for a in arms}
        assert set(report["cases"])=={"ordinary","emit","simple","signed64"}
        for key,case in report["cases"].items():
            if key in control["outputs"]:
                assert case["output"]==control["outputs"][key]
            elif key=="signed64":
                assert case["output"]==read(OUT/"edges.json")["sum"]
            assert case["medianMs"]=={a:phase_readback.medians(case["samples"][a]) for a in arms}
            for a in arms:
                expected={"simple":[1,11,1],"signed64":[1,5,1]}.get(key,[3,41 if a=="readback" else 56,2])
                assert all(r["counts"]==expected for r in case["samples"][a])
        if name=="before":
            base=report
        else:
            assert all(c["output"]==base["cases"][k]["output"] for k,c in report["cases"].items())
    for path in (ROOT/"README.md", DOC):
        text = path.read_text("utf8").split("**같은 계산을 두 번 하면? ·")[0]
        assert "15-1-7" in text
        for link in re.findall(r"\]\((.*?)\)", text):
            target = (path.parent / link).resolve()
            assert target == VER or target.is_file(), target
    if "--deep" in sys.argv:
        check("assembly")
        check("distribution")
    if "--external" in sys.argv:
        check("external")
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            assert guard_readback.audit("truth",Path(d))==truth
    src = [*(ROOT/k for k in prev["sourceSha256"]), ROOT/"build-readback.ps1", DOC, WRITER,
           ROOT/"src/bootstrap/portable/readback.inc", *(ROOT/"tests").glob("*_readback.py")]
    return dict(format="omnis-readback-verification/1", previous=digest(parent), writer=digest(IMAGE),
                executable=digest(EXE), package=digest(package_readback.ZIP), suites=39, rules=truth["plan"], signals=320, pulses=proof["pulses"],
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
