"""Reuse the inherited suites without updating their expected outputs."""
import regress_units as prior
import check_units as units
import check_probes as probes
from check_units import ROOT,digest
from unittest.mock import patch
from pathlib import Path
import sys,tempfile,json

BUILD=ROOT/"build/goals"
EXE=BUILD/"omnis.exe"
OUT=ROOT/"output/goals-0.23"
copy_same=prior.copy_same
def read(path):return json.loads(path.read_bytes())
def save(name,data):
    with patch.object(units,"OUT",OUT):units.save(name,data)
def audit():
    with patch.multiple(prior,EXE=EXE,OUT=OUT):return prior.audit()
def old_probes():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d,patch.object(probes,"EXE",EXE):
        result=probes.test(Path(d))
    assert result==read(probes.OUT/"proof.json")
    return digest(probes.OUT/"proof.json")
def old_units():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d,patch.object(units,"EXE",EXE),patch.object(units.call,"__kwdefaults__",dict(fail=None,exe=EXE)):
        result=units.verify(Path(d))
    assert result==dict(read(units.OUT/"checks.json"),binary=digest(EXE))
    return digest(units.OUT/"checks.json")
def run():
    with patch.multiple(prior,EXE=EXE,OUT=OUT):
        prior.prepare()
        with patch.multiple(prior.inherited,EXE=EXE,OUT=OUT):
            for k in prior.inherited.CHECKS:
                if (OUT/"regression"/(k+".json")).exists()and "--all"not in sys.argv:continue
                prior.inherited.run(k)
    print("PASS",audit(),flush=True)
    save("compatibility",dict(binary=digest(EXE),suites=audit(),probes=old_probes(),units=old_units()))
    print("PASS executable probes and units")
if __name__=="__main__":
    assert __debug__
    run()
