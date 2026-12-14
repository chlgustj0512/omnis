"""Reapply the archived writer, board and external checks with the previous stage as control."""
import sys
from unittest.mock import patch

import check_logic as baseline
from check_logic import digest, cli, driver, read, copy_same
from regress_wiring import ROOT, OUT, BUILD, EXE

OLD = ROOT / "output/logic-0.23"
PARENT = OLD/"omnis.exe"
WRITER = ROOT/"src/bootstrap/wiring/회로출력.omni"
IMAGE = BUILD/"logic.obc"
SECOND = BUILD/"independent"


def check(action, record=False):
    with patch.multiple(baseline, BUILD=BUILD, SECOND=SECOND, EXE=EXE, PARENT=PARENT,
                        WRITER=WRITER, IMAGE=IMAGE, OUT=OUT, OLD=OLD):
        baseline.check(action, record)
    if action == "traces":
        before = read(OLD/"traces.json")
        for item in before.values():
            assert item["writerSha256"] == digest(ROOT/"build/logic/logic.obc")
            item["writerSha256"] = digest(IMAGE)
        assert read(OUT/"traces.json") == before
    if action == "edges":
        assert read(OUT/"edges.json") == read(OLD/"edges.json")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    OUT.mkdir(exist_ok=True)
    for arg in sys.argv[1:]:
        if not arg.startswith("--"):
            check(arg, "--record" in sys.argv)
