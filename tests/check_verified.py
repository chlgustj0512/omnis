"""Reuse the existing board and integer suites with the new binary pair."""
from unittest.mock import patch
import sys
import check_current as suite
from build_verified import BASE,BIN,DEST,PARENT,previous,verify_predecessor,digest
from check_frames import driver,read


def replay(fn):
    with patch.multiple(suite,BIN=BIN,PARENT=PARENT,DEST=DEST,BASE=BASE,previous=previous):
        return fn()


def checked():
    return replay(suite.checked)


def legacy():
    return replay(suite.legacy)


if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    verify_predecessor()
    data=legacy() if "--legacy" in sys.argv else checked()
    for key,result in data.items():
        path=BASE/(key+".json")
        if "--record" in sys.argv:
            driver.sealed(path,result)
        assert read(path)==result
        print("PASS",key,digest(path))
