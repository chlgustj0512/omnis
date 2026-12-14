"""Keep the very same two jobs, interleaving and sampling as stage 15-1-6."""
from unittest.mock import patch
from pathlib import Path
import tempfile
from check_readback import ROOT, EXE, PARENT, OUT, driver
import control_gates as control
from control_gates import medians

if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d, patch.multiple(control, EXE=EXE, PARENT=PARENT):
        result=control.measure(Path(d))
    driver.sealed(OUT/"control.json", result)
    print(result["medianMs"])
