"""Run all previous native suites using the new compiler and preserved references."""
import regress_literals as last
from regress_literals import inherited,ROOT,copy_same,digest,patch,sys
PREVIOUS=ROOT/"build/probes/omnis.exe"
EXE=ROOT/"build/units/omnis.exe"
OUT=ROOT/"output/units-0.23"
def audit():
    with patch.multiple(last,EXE=EXE,OUT=OUT):
        return last.audit()
def prepare():
    with patch.multiple(last,EXE=EXE,OUT=OUT):last.prepare()
    for name in ("generator.obc","contracts.obc","profile.obc","generator.omni","contracts.omni"):
        assert digest(PREVIOUS.parent/name)==digest(EXE.parent/name)
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    prepare()
    with patch.multiple(inherited,EXE=EXE,OUT=OUT):
        for k in sys.argv[1:]or inherited.CHECKS:
            assert k in inherited.CHECKS
            inherited.run(k)
