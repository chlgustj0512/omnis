"""Verify intervening editor and text stages against the new compiler."""
from trial_spans import *
import legacy_batch
import check_spans
import check_anchors
import regress_contrast as rc

def check():
    with patch.object(legacy_batch,"BATCH",rc.EXE):
        a=legacy_batch.run()
        assert a==dict(read(OUT/"legacy.json"),binary=digest(rc.EXE))
    with patch.object(check_spans,"EXE",rc.EXE),patch.object(check_anchors,"EXE",rc.EXE):
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
            b=check_spans.tests(Path(d))
            assert b==dict(read(OUT/"checks.json"),binary=digest(rc.EXE))
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
            c=check_anchors.tests(Path(d))
            earlier=read(OUT/"anchors.json")
            assert c==dict(earlier,binary=digest(rc.EXE),batch=dict(earlier["batch"],binary=digest(rc.EXE)))
    return dict(binary=digest(rc.EXE),legacy=digest(OUT/"legacy.json"),spans=digest(OUT/"checks.json"),
                anchors=digest(OUT/"anchors.json"))
if __name__=="__main__":
    assert __debug__
    r=check()
    driver.sealed(rc.OUT/"legacy.json",r)
    print("PASS",r)
