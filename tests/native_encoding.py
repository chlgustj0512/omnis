"""Exercise the original source-program tests on both RV64 generation paths."""
import json
import os
import sys
import subprocess
import unittest
from unittest.mock import patch

import test_rv64 as raw
from build_encoding import BIN, BASE, PARENT, digest
from check_readback import driver,read


class Portable(raw.Rv):
    def cli(self,*args,error=None):
        if args[0]=="build-rv64":
            args=("build",args[1],args[2],"--rv64",*args[3:])
            # Also compare the complete output with the previous compiler
            # on all successful translations, including the ELF header.
            if not error:
                target=args[2]
                control=target.with_name("control-"+target.name)
                p=subprocess.run([PARENT,*args[:2],control,*args[3:]],capture_output=True,timeout=45,
                                 env=dict(os.environ,PATH=""))
                self.assertEqual(p.returncode,0,p.stderr.decode())
                result=super().cli(*args)
                self.assertEqual(target.read_bytes(),control.read_bytes())
                return result
        elif args[0]=="run":
            args=("go",*args[1:])
        return super().cli(*args,error=error)


def test():
    with patch.multiple(raw,EXE=BIN,runs=[]):
        result=unittest.TextTestRunner(verbosity=2).run(unittest.defaultTestLoader.loadTestsFromTestCase(Portable))
        if not result.wasSuccessful():
            raise RuntimeError("RV64 comparison failed")
        return dict(compiler=digest(BIN),reference=digest(PARENT),unicorn=raw.uc.__version__,
                    tests=result.testsRun,programs=raw.runs)


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    report=test()
    path=BASE/"native.json"
    if "--record" in sys.argv:
        driver.sealed(path,report)
    assert read(path)==report
    print("PASS",report["tests"],len(report["programs"]))
