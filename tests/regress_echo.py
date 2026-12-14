"""Re-exercise previous paths on the new executable. Reuse the previous test oracles."""
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
import sys
import native_side, test_side, stream_edit,stream_guards,test_echo
from trial_echo import ROOT,OUT,read,digest,seal,prior
from native_echo import EXE

def check():
    with patch.multiple(native_side,EXE=EXE,PREVIOUS=prior.OUT/"omnis.exe",
                        cli=lambda *args,exe=EXE:native_side.test_scalar.cli(*args,exe=exe)):
        doc=native_side.check()
    old=read(prior.OUT/"native.json")
    assert doc==dict(old,host=digest(EXE))
    with patch.object(test_side,"EXE",EXE):
        assert test_side.check()==read(prior.OUT/"precheck.json")
    with patch.object(test_echo.t,"EXE",EXE):
        assert test_echo.check()==read(OUT/"precheck.json")
    with TemporaryDirectory(dir=ROOT/"tmp",prefix="회귀 ") as folder,patch.object(stream_edit,"EXE",EXE),patch.object(stream_guards,"EXE",EXE):
        guards=stream_guards.check(Path(folder))
        assert guards==read(prior.EXE.parent/"guards.json")
        stream_edit.scenario(Path(folder),"긴이모지","봄"+"👨‍👩‍👧‍👦"*1060+"날",
            [0,*[3+25*j for j in range(1061)],26506],3,1057,"꽃")
    return dict(previousModule=doc["module"],host=doc["host"],matched=doc["native"],
            requests=True,groups=doc["library"],distinct=doc["distinct"],stream=True,
            previousGuardRejections=guards["failedSavesWithoutFiles"])

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    result=check();dst=OUT/"regression.json"
    if "--record" in sys.argv and not dst.exists():seal(dst,result)
    assert read(dst)==result
    print("PASS",result)
