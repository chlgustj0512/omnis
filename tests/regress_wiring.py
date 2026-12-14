"""Run the existing 39 suites and editor checks against the new portable binary."""
import sys
from unittest.mock import patch

import regress_board as earlier
from regress_board import ROOT, driver

OUT = ROOT / "output/wiring-0.23"
BUILD = ROOT / "build/wiring"
EXE = BUILD / "omnis.exe"


def audit():
    with patch.multiple(earlier, EXE=EXE, OUT=OUT):
        return earlier.audit()


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    OUT.mkdir(exist_ok=True)
    with patch.multiple(earlier, EXE=EXE, OUT=OUT, __file__=__file__):
        if "--case" in sys.argv:
            earlier.check_case(sys.argv[-1])
        elif "--later" in sys.argv:
            assert (BUILD/"contrast.obc").read_bytes() == (ROOT/"build/board/contrast.obc").read_bytes()
            driver.sealed(OUT/"legacy.json", earlier.check_later())
            print("PASS editor, comparison and selector")
        else:
            earlier.regress()
