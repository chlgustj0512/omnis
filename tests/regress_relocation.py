"""Run the existing 39 suites and editor checks against the new portable binary."""
import sys
from unittest.mock import patch

import regress_board as earlier
from regress_board import ROOT, driver

OUT = ROOT / "output/relocation-0.23"
BUILD = ROOT / "build/relocation"
EXE = BUILD / "omnis.exe"


def corpus_with_addendum(work, compiler, reference, build):
    # Run the original comparison on ALL files first. Its frozen manifest
    # predates the one 15-1-6 example, whose evidence is filed separately.
    from test_bootstrap_expr import corpus, digest
    data = corpus(work, compiler, reference, build)
    name = "examples/gates/같은계산.omni"
    control = ROOT/"output/gates-0.23/omnis.exe"
    previous = work/"gate-example.obc"
    info = build(ROOT/name, previous, exe=control)
    extra = data["byteIdentical"][name]
    assert extra == dict(info, sha256=digest(previous))
    driver.sealed(OUT/"corpus-addendum.json", dict(source=name, sourceHash=digest(ROOT/name),
                  previous=digest(control), binary=digest(EXE), reference=digest(reference), result=extra))
    del data["byteIdentical"][name]
    return data


def audit():
    with patch.multiple(earlier, EXE=EXE, OUT=OUT):
        return earlier.audit()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    OUT.mkdir(exist_ok=True)
    import shutil
    for name in ("generator.obc","contracts.obc","profile.obc","generator.omni","contracts.omni",
                 "spans.obc","contrast.obc","quantities.obc","logic.obc"):
        path=ROOT/"build/readback"/name
        if not (BUILD/name).exists():
            shutil.copyfile(path,BUILD/name)
        assert (BUILD/name).read_bytes()==path.read_bytes()
    with patch.multiple(earlier, EXE=EXE, OUT=OUT, __file__=__file__):
        if "--case" in sys.argv:
            import test_standalone_build
            with patch.object(test_standalone_build, "corpus", corpus_with_addendum):
                earlier.check_case(sys.argv[-1])
        elif "--later" in sys.argv:
            assert (BUILD/"contrast.obc").read_bytes() == (ROOT/"build/board/contrast.obc").read_bytes()
            driver.sealed(OUT/"legacy.json", earlier.check_later())
            print("PASS editor, comparison and selector")
        else:
            earlier.regress()
