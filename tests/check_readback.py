"""Reapply the archived writer, board and external checks with the previous stage as control."""
import sys
from unittest.mock import patch

import check_logic as baseline
from check_logic import digest, cli, driver, read, copy_same
from regress_readback import ROOT, OUT, BUILD, EXE

OLD = ROOT / "output/gates-0.23"
PARENT = OLD/"omnis.exe"
WRITER = ROOT/"src/bootstrap/wiring/회로출력.omni"
IMAGE = BUILD/"logic.obc"
RULES = ROOT/"src/bootstrap/gates/회로규칙.omni"
SECOND = BUILD/"independent"


def check(action, record=False):
    with patch.multiple(baseline, BUILD=BUILD, SECOND=SECOND, EXE=EXE, PARENT=PARENT,
                        WRITER=WRITER, IMAGE=IMAGE, OUT=OUT, OLD=OLD):
        baseline.check(action, record)
    if action in ("edges","traces"):
        assert read(OUT/(action+".json")) == read(OLD/(action+".json"))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    OUT.mkdir(exist_ok=True)
    for arg in sys.argv[1:]:
        if not arg.startswith("--"):
            check(arg, "--record" in sys.argv)
