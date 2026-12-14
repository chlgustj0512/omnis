"""Exercise the existing full fixed-width suite without replacing its archived reports."""
import unittest,sys
from unittest.mock import patch
from build_widths import BASE,BIN,digest
from check_widths import driver,read
import test_fixed as suite

def check():
    seed=suite.ROOT/"build/omnis.exe"
    tests=unittest.defaultTestLoader.loadTestsFromTestCase(suite.Machine)
    with patch.multiple(suite,EXE=seed,comparisons=[],stress=False):
        result=unittest.TextTestRunner(verbosity=2).run(tests)
        assert result.wasSuccessful() and not result.skipped
        data=suite.comparisons
    assert len(data)==128
    # The portable executable exposes build --rv64 and run, not the seed's
    # run-ir or run-revisions. Use the exact same predicate generator.
    from build_widths import PARENT,ROOT,execute
    from check_widths import independent
    import tempfile
    from pathlib import Path
    paired=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as home:
        p=Path(home)
        src=p/"판정.omni"
        for i,(w,s) in enumerate((w,s) for w in range(1,65) for s in (False,True)):
            text,n=suite.matrix(w,s)
            assert n==data[i]["checks"] and suite.ty(w,s)==data[i]["type"]
            src.write_bytes(text.encode())
            old,new,obj=[p/f"{i}.{ext}" for ext in ("ref.bin","new.bin","obc")]
            execute(PARENT,"build",src,old,"--rv64")
            execute(BIN,"build",src,new,"--rv64")
            assert new.read_bytes()==old.read_bytes()
            execute(BIN,"build",src,obj)
            assert execute(BIN,"run",obj)==independent(new.read_bytes())[0]==execute(BIN,"run-rv64",new)=="0"
            paired.append(dict(source=digest(src),image=digest(new),object=digest(obj),checks=n,type=data[i]["type"]))
    return dict(binary=digest(BIN),previous=digest(PARENT),seed=digest(seed),methods=result.testsRun,
                matrix=paired,checks=sum(x["checks"] for x in paired))

if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    v=check()
    path=BASE/"matrix.json"
    if "--record" in sys.argv:
        driver.sealed(path,v)
    assert v==read(path)
    print(v['checks'])
