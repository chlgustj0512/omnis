"""Replay gate checks, including the deliberately incorrect table, on the new release."""
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

import guard_gates
import explain_gates
import truth_gates
from check_readback import BUILD, EXE, SECOND, PARENT, OLD, ROOT, OUT, read, driver, digest


def audit(name, w):
    if name=="guard":
        with patch.multiple(guard_gates, EXE=EXE, BUILD=BUILD, PROBE=BUILD/"probe/omnis.exe"):
            report=guard_gates.refuse(w)
        assert report["rejected"]==read(OLD/"guard.json")["rejected"]
    elif name=="explain":
        with patch.multiple(explain_gates, EXE=EXE, PARENT=PARENT, BUILD=BUILD, SECOND=SECOND):
            report=explain_gates.test(w)
        assert report==dict(read(OLD/"explain.json"),binary=digest(EXE))
    elif name=="truth":
        with patch.multiple(truth_gates, EXE=EXE, PARENT=PARENT):
            report=truth_gates.test(w)
        assert report==dict(read(OLD/"truth.json"),binary=digest(EXE),previous=digest(PARENT))
    else:
        raise ValueError(name)
    return report


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    for name in (["truth"] if "--external" in sys.argv else ["guard","explain"]):
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
            result=audit(name,Path(d))
        driver.sealed(OUT/(name+".json"),result)
        print("PASS",name,flush=True)
