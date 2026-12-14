"""Reuse the board experience only if both rendered traces still agree exactly."""
from pathlib import Path
import sys
import tempfile
from unittest.mock import patch

import logic_page
import package_logic
from check_wiring import OUT, OLD, EXE, ROOT, driver, read, copy_same, digest

ZIP = OUT/package_logic.ZIP.name
PAGE = OUT/logic_page.PAGE.name
GUIDE = OUT/package_logic.GUIDE.name
GUIDE_TEXT = package_logic.GUIDE_TEXT.replace("15-1-4", "15-1-5 시험판")


def inspect(w, create=False):
    with patch.object(logic_page, "OUT", OUT):
        assert logic_page.render() == logic_page.PAGE.read_bytes()
    if create:
        copy_same(logic_page.PAGE,PAGE)
        copy_same(EXE, OUT/"omnis.exe")
    assert PAGE.read_bytes() == logic_page.PAGE.read_bytes()
    assert read(OLD/("screen-"+digest(PAGE)[:10]+".json")) == dict(
        page=digest(PAGE),widths=[360,1080],states=512,lines=173,external=0)
    with patch.multiple(package_logic, OUT=OUT, EXE=EXE, ZIP=ZIP, GUIDE=GUIDE, PAGE=PAGE, GUIDE_TEXT=GUIDE_TEXT):
        return package_logic.inspect(w, create)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        result = inspect(Path(d), "--record" in sys.argv)
    if "--record" in sys.argv:
        driver.sealed(OUT/"package.json", result)
    assert result == read(OUT/"package.json")
    print("PASS", result["commands"],len(result["files"]),ZIP.stat().st_size)
