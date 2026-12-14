"""Run the inherited suites against this exact binary, including prior editor tests."""
from unittest.mock import patch
import shutil
import sys
import regress_blocks as old
from build_arithmetic import ROOT, BASE, BIN, DEST
from regress_blocks import earlier, driver


def audit():
    with patch.multiple(old,EXE=BIN,OUT=BASE):
        return old.audit()


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    BASE.mkdir(exist_ok=True)
    for name in ("generator.obc","contracts.obc","profile.obc","generator.omni","contracts.omni",
                 "spans.obc","contrast.obc","quantities.obc","logic.obc"):
        path=ROOT/"build/readback"/name
        if not (DEST/name).exists():
            shutil.copyfile(path,DEST/name)
        assert (DEST/name).read_bytes()==path.read_bytes()
    with patch.multiple(earlier, EXE=BIN,OUT=BASE,__file__=__file__),patch.multiple(old,EXE=BIN,OUT=BASE):
        if "--case" in sys.argv:
            import test_standalone_build
            with patch.object(test_standalone_build,"corpus",old.corpus_with_addendum):
                earlier.check_case(sys.argv[-1])
        elif "--later" in sys.argv:
            assert (DEST/"contrast.obc").read_bytes()==(ROOT/"build/board/contrast.obc").read_bytes()
            driver.sealed(BASE/"legacy.json",earlier.check_later())
            print("PASS editor, comparison and selector")
        else:
            earlier.regress()
