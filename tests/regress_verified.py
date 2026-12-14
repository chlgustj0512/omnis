"""Run the inherited suites against this exact binary, including prior editor tests."""
from unittest.mock import patch
import sys
import regress_blocks as old
from build_verified import ROOT, BASE, BIN, DEST
from regress_blocks import earlier, driver


def audit():
    with patch.multiple(old,EXE=BIN,OUT=BASE):
        return old.audit()


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    BASE.mkdir(exist_ok=True)
    from build_verified import verify_generation
    verify_generation()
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
