"""Reuse exactly the alternating old/new process benchmark on the same programs."""
from pathlib import Path
import tempfile
from unittest.mock import patch

from check_readback import ROOT, EXE, OUT, PARENT, driver
import time_logic


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d, patch.multiple(time_logic, EXE=EXE, PARENT=PARENT):
        times = time_logic.measure(Path(d))
    driver.sealed(OUT/"timings.json",times)
    print({k:v["medianMs"] for k,v in times["cases"].items()})
