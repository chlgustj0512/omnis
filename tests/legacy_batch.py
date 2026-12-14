"""Fill the gap between the inherited VM suites and the new run-many command."""
from phrases_lab import *
import successor_lab as lab64
import check_successor as tests64
import legacy_successor as legacy
import check_phrases as pc
import phrases_lab as phlab
from check_batch import BATCH,DEST
def run():
    with patch.object(legacy,"EXE",BATCH):
        prior=legacy.run()
        assert prior==dict(read(old.OUT/"legacy.json"),binary=digest(BATCH))
    print("PASS inherited choices, equivalence and quantities",flush=True)
    with patch.object(tests64,"EXE",BATCH),patch.object(lab64,"EXE",BATCH):
        r=tests64.tests()
        assert r==dict(read(old.OUT/"checks.json"),binary=digest(BATCH))
        print("PASS successor parity",flush=True)
        with patch.object(pc,"EXE",BATCH),patch.object(phlab,"EXE",BATCH):
            s=pc.tests()
            assert s==dict(read(OUT/"checks.json"),compiler=digest(BATCH))
    return dict(binary=digest(BATCH),earlier=digest(old.OUT/"legacy.json"),copies=digest(old.OUT/"checks.json"),phrases=digest(OUT/"checks.json"))
if __name__=="__main__":
    assert __debug__
    result=run()
    driver.sealed(DEST/"legacy.json",result)
    print("PASS",result)
