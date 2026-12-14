"""Same paired timing protocol as the preceding build."""
from unittest.mock import patch
from pathlib import Path
import sys
import time_relocation as previous
from build_arithmetic import BASE, BIN, PARENT
if __name__=="__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    path=BASE/"time.json"
    if "--record" in sys.argv:
        assert not path.exists()
        with patch.multiple(previous,BIN=BIN,PARENT=PARENT):
            previous.driver.sealed(path,previous.run())
    print([x["medianMs"] for x in previous.read(path)["results"]])
