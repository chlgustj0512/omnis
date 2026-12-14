"""Exact agreement on preceding test suites, including application unit inference."""
import choices_lab as c
import check_choices as checks
import check_motion_units as motion
from regress_successor import EXE,OUT,patch,sys,tempfile,ROOT,Path,read,digest
def run():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d,patch.multiple(c,EXE=EXE,IMAGE=OUT/"근거확장.obc"),patch.multiple(checks,EXE=EXE,IMAGE=OUT/"근거확장.obc"),patch.object(motion,"EXE",EXE):
        w=Path(d)
        r=checks.test(w)
        r["priorChecks"]=checks.legacy(w)
        assert r==dict(read(c.OUT/"checks.json"),binary=digest(EXE))
        m=motion.test(w)
        assert m==dict(read(c.OUT/"motion.json"),binary=digest(EXE))
        return dict(binary=digest(EXE),controls=digest(c.OUT/"checks.json"),motion=digest(c.OUT/"motion.json"))
if __name__=="__main__":
    assert __debug__
    c.driver.sealed(OUT/"legacy.json",run())
    print("PASS legacy choices, quantities, equivalence, motion")
