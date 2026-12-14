"""Compare independent builds, self-assembled libraries and the seed hardware checks."""
from check_board import (
    ROOT, EXE, OUT, OLD, RELEASE, SEED, Path, read, digest, driver,
    tempfile, json, cli, shutil, sys
)
from regress_goals import copy_same
import struct
import subprocess

BUILD = EXE.parent
SECOND = BUILD / "independent"
AUX = {
    "profile.obc": "src/bootstrap/lower/실행규격.omni",
    "quantities.obc": "src/tools/수량근거.omni",
    "spans.obc": "src/bootstrap/원문구간.omni",
    "contrast.obc": "src/bootstrap/구별입력.omni",
}


def sections(exe):
    b = exe.read_bytes()
    pe, = struct.unpack_from("<I", b, 60)
    assert b[pe:pe+4] == b"PE\0\0"
    count, = struct.unpack_from("<H", b, pe+6)
    size, = struct.unpack_from("<H", b, pe+20)
    results = {}
    for i in range(count):
        k, _, _, n, offset = struct.unpack_from("<8sIIII", b, pe+24+size+40*i)
        assert offset+n <= len(b)
        results[k.rstrip(b"\0").decode()] = b[offset:offset+n]
    return results


def self_build(w):
    exe = w / "omnis.exe"
    shutil.copyfile(RELEASE, exe)
    rebuilt = json.loads(cli(w, "rebuild", ROOT / "src/bootstrap", "own"))
    assert rebuilt["passes"] == 2 and rebuilt == read(BUILD/"rebuild.json") == read(SECOND/"rebuild.json")
    for name, fingerprint in rebuilt["files"].items():
        assert digest(w/"own"/name) == fingerprint
    for name, src in AUX.items():
        cli(w, "build", ROOT/src, w/"own"/name)
    inventory = {}
    for name in ("generator.omni","generator.obc","contracts.omni","contracts.obc",*AUX):
        inventory[name] = digest(w/"own"/name)
        for path in (BUILD, SECOND, ROOT/"build/contrast"):
            assert (path/name).read_bytes() == (w/"own"/name).read_bytes(), name
    return dict(rebuilt=rebuilt, files=inventory)


def previous_hardware(record=False):
    proofs = {}
    for k in ("circuits", "clock"):
        report = "omnis-" + k + ".json"
        reference = BUILD / "reference"
        assert digest(reference / SEED.name) == digest(SEED)
        original = read(reference/report)
        # Retain the historical measurements too. Their original binaries were different.
        assert original == dict(read(SEED.parent/report), executable_sha256=digest(SEED))
        if record:
            copy_same(reference/report, OUT / ("seed-"+k+".json"))
        assert read(OUT / ("seed-"+k+".json")) == original
        assert original["passed"] and original["executable_sha256"] == digest(SEED)
        for label, exe in (("dev", EXE), ("release", RELEASE)):
            saved = OUT / (label+"-"+k+".json")
            data = exe.parent/report
            assert read(data) == dict(original, executable_sha256=digest(exe))
            if record:
                copy_same(data, saved)
            assert saved.read_bytes() == data.read_bytes()
            proofs[saved.name] = digest(saved)
    return proofs


def audit():
    a, b = [sections(p) for p in (EXE, SECOND/"omnis.exe")]
    assert set(a) == set(b)
    different = [k for k in a if a[k] != b[k]]
    assert set(different) <= {".buildid"}
    assert RELEASE.read_bytes() == (SECOND/"release/omnis.exe").read_bytes()
    return dict(parent=digest(OLD),seed=digest(SEED),debug=[digest(EXE), digest(SECOND/"omnis.exe")],
                differentSections=different, release=digest(RELEASE), size=RELEASE.stat().st_size,
                secondRelease=digest(SECOND/"release/omnis.exe"))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--reference" in sys.argv:
        target = BUILD / "reference" / SEED.name
        copy_same(SEED, target)
        for name in ("test_circuits.py", "test_clock.py"):
            subprocess.run([sys.executable, "-X", "utf8", ROOT/"tests"/name, target], check=True)
    save = "--record" in sys.argv
    result = dict(**audit(), controls=previous_hardware(save))
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        result.update(self_build(Path(d)))
    if save:
        driver.sealed(OUT/"assembly.json",result)
    assert result == read(OUT/"assembly.json")
    print("PASS", result["release"], result["rebuilt"]["sources"], result["differentSections"])
