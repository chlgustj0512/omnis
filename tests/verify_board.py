"""15-1-3 release gate, with offline re-execution and optional independent HDL proof.

Run python -X utf8 tests/verify_board.py to validate the recorded checks, both
builds and the zip. --deep repeats the self-build, transition table and guide.
--external additionally requires local Icarus Verilog and Yosys. This gate does
not start a model, modify frozen baselines or issue commands over the network.
"""
import re
from zipfile import ZipFile
from unittest.mock import patch
from pypdf import PdfReader

import assembly_board as compiler
import check_board as checks
import package_board as package
import regress_board as regression
import board_page as page
from check_board import (
    ROOT, OUT, EXE, RELEASE, SOURCE, read, digest, driver, Path, sys, tempfile,
    SCORES, expected, cli, COMB, CLOCK
)
from verify_portable import hashes

VER = OUT / "verification.json"
PREV = ROOT/"output/contrast-0.23/verification.json"
DOC = ROOT/"docs/implementation/BOARD.md"
PLAN = DOC.with_name("BOARD-PLAN.md")


def history():
    assert digest(PREV) == "cacba3a8a99f777159573aab4d44d06589cba77b9097792f23ba81b1397c67c0"
    parent = read(PREV)
    for folder, section in ((ROOT,"sourceSha256"),(PREV.parent,"outputSha256")):
        for name, fingerprint in parent[section].items():
            assert digest(folder/name) == fingerprint, name
    old = {k:digest(PREV.parent/(k+".json")) for k in ("legacy","checks","guards","compatibility")}
    for binary, path in ((EXE,OUT),(RELEASE,OUT/"release")):
        fingerprint = digest(binary)
        assert fingerprint == digest(path/"omnis.exe")
        with patch.multiple(regression, EXE=binary, OUT=path):
            assert regression.audit() == 39
        assert read(path/"compatibility.json") == dict(read(PREV.parent/"compatibility.json"),binary=fingerprint)
        assert read(path/"legacy.json") == dict(binary=fingerprint,earlier=old)
    return parent


def check_solver():
    assembly = read(OUT/"assembly.json")
    assert compiler.audit() == {k:assembly[k] for k in compiler.audit()}
    assert compiler.previous_hardware() == assembly["controls"]
    assert assembly["rebuilt"] == read(compiler.BUILD/"rebuild.json") == read(compiler.SECOND/"rebuild.json")
    assert assembly["rebuilt"]["passes"] == 2
    for name, h in assembly["files"].items():
        for path in (compiler.BUILD,compiler.SECOND,ROOT/"build/contrast"):
            assert digest(path/name) == h, name
    for k in ("dev","release","seed"):
        c, s = [read(OUT/(k+"-"+target+".json")) for target in ("circuits","clock")]
        assert c["sat"] == len(c["cases"]) == 42 and c["negative_control"] and c["views"] == 12
        assert s["events"] == sum(row["samples"] for row in s["cases"]) == 741
        assert len(s["cases"]) == 8 and s["four_state_input_combinations"] == 64
        assert any(row["negative"] and row["transition_proof"] for row in s["cases"])
    r = read(OUT/"distribution.json")
    assert r["binary"] == digest(RELEASE)
    assert read(OUT/"development.json") == dict(r,binary=digest(EXE))
    assert r["calls"] == len(r["transitions"]) == 512 and r["combinational"] == 64
    assert r["transitions"] == [[*case,*expected(*case)] for case in SCORES]
    assert len(r["controls"]) == 23 and sum(code=="E_REVISION" for _,code in r["controls"]) == 2
    proof = read(OUT/"external.json")
    assert proof["compiler"] == r["binary"] and r["inputs"] == 2*proof["pulses"]+1 == 16897
    for label, name, block in (("combinational",COMB,"net"),("sequential",CLOCK,"clock")):
        assert proof[label]["file"] == r[block]["sha256"] == r["files"][name]
        assert proof[label]["passed"] and proof[label]["negative"]
    return r,proof


def distribution(record):
    manifest = read(OUT/"package.json")
    assert manifest["commands"] == 12 and manifest["changedWave"]
    assert digest(package.ZIP) == manifest["archive"]
    assert package.GUIDE.read_bytes() == package.INSTRUCTIONS.encode()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        content = package.files(Path(d))
        with ZipFile(package.ZIP) as z:
            assert z.testzip() is None and sorted(z.namelist()) == sorted(content) == sorted(manifest["files"])
            for name, data in content.items():
                assert z.read(name) == data and digest(Path(d)/"kit"/name) == manifest["files"][name]
        # In particular, no adjacent checker, generator or source compiler is available.
        kit = Path(d)/"kit"
        assert list(kit.glob("*.exe")) == [kit/"omnis.exe"] and not list(kit.glob("*.obc"))
        assert cli(kit,"go",checks.BOARD,*checks.LINK) == checks.text([1,1,1])
    assert all(manifest["files"][k] == v for k,v in record["files"].items())
    assert page.render() == page.PAGE.read_bytes()
    h = digest(page.PAGE)
    assert read(OUT/("screen-"+h[:10]+".json")) == dict(page=h,widths=[360,1080],transitions=512,external=0)
    pages = [p.extract_text() for p in PdfReader(package.PDF).pages]
    assert len(pages)==2 and "한 번 눌렀는데" in pages[0]
    assert all(v in pages[1] for v in ("512","16,897","8,448","741","실제 칩"))
    for path in (ROOT/"README.md", DOC, PLAN):
        s = path.read_text("utf8")
        if path.name == "README.md":
            s = s.split("## ",2)[1]
        assert "15-1-3" in s
        for link in re.findall(r"\]\((.*?)\)",s):
            target = (path.parent/link).resolve()
            assert target == VER or target.is_file(),target


def check(deep=False,external=False):
    parent = history()
    result,proof = check_solver()
    distribution(result)
    if deep:
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            fresh = compiler.self_build(Path(d))
            assert all(read(OUT/"assembly.json")[k]==v for k,v in fresh.items())
        for exe,path in ((EXE,"development.json"),(RELEASE,"distribution.json")):
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
                assert checks.run(Path(d),exe) == read(OUT/path)
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            assert package.inspect(Path(d)) == read(OUT/"package.json")
    if external:
        import prove_board
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            assert prove_board.proof(Path(d)) == proof
    files = [
        *(ROOT/k for k in parent["sourceSha256"]), *SOURCE.iterdir(),
        *(ROOT/"tests"/name for name in ("assembly_board.py","check_board.py","regress_board.py","board_page.py",
            "verify_board.py","package_board.py","prove_board.py","test_circuits.py","test_clock.py")),
        ROOT/"src/bootstrap/portable/board.c",ROOT/"src/bootstrap/portable/board.inc",
        ROOT/"build-board.ps1", page.TEMPLATE, package.PDF, ROOT/"tmp/pdfs/review_board.py", DOC, PLAN,
    ]
    return dict(format="omnis-board-verification/1",previous=digest(PREV),development=digest(EXE),
                binary=digest(RELEASE),archive=digest(package.ZIP),assembly=digest(OUT/"assembly.json"),
                suitesPerBuild=39,combinationalProofs=42,clockSamples=741,transitions=len(result["transitions"]),
                externalPulses=proof["pulses"],sourceSha256=hashes(ROOT,files),
                outputSha256=hashes(OUT,[f for f in OUT.rglob("*") if f.is_file() and f!=VER]))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    data = check("--deep" in sys.argv,"--external" in sys.argv)
    if "--record" in sys.argv:
        driver.sealed(VER,data)
    assert read(VER)==data
    print("PASS",digest(VER),len(data["sourceSha256"]),len(data["outputSha256"]))
