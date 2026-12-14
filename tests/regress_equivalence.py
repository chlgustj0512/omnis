"""Exercise the old suites against the new, single-file compiler without changing any baseline."""
import check_goals as checks
import regress_goals as previous
from regress_goals import ROOT,read,patch,sys,tempfile,digest,Path

OUT=ROOT/"output/alternatives-0.23";EXE=ROOT/"build/alternatives/omnis.exe"
def audit():
    with patch.multiple(previous,OUT=OUT,EXE=EXE):
        return previous.audit()

def goals():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w,patch.object(checks,"EXE",EXE):
        result=checks.tests(Path(w))
    assert result==dict(read(previous.OUT/"proof.json"),binary=digest(EXE))
    return result

if __name__=="__main__":
    assert __debug__
    suites=previous.prior.inherited
    if "--case"in sys.argv:
        k=sys.argv[-1]
        assert k in suites.CHECKS
        with patch.multiple(suites,EXE=EXE,OUT=OUT):suites.run(k)
        sys.exit(0)
    if "--parallel"in sys.argv:
        import subprocess
        from concurrent.futures import ThreadPoolExecutor
        with patch.multiple(previous.prior,OUT=OUT,EXE=EXE):previous.prior.prepare()
        def test(k):
            if not (OUT/"regression"/(k+".json")).exists():
                subprocess.run([sys.executable,"-X","utf8",__file__,"--case",k],check=True)
        with ThreadPoolExecutor(max_workers=3)as pool:
            list(pool.map(test,suites.CHECKS))
    with patch.multiple(previous,OUT=OUT,EXE=EXE):previous.run()
    print("PASS legacy goals",len(goals()["warehouse"]["rejected"]))
