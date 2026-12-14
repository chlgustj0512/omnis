"""All hardware commands must pass through the Omnis selector."""
import tempfile
from pathlib import Path

from regress_wiring import OUT, ROOT, EXE, BUILD
from check_logic import cli, driver, digest, prepare, BOARD, LINK, CLOCK, COMB, PROFILE

PROBE = BUILD / "probe/reject.exe"


def refuse(w):
    prepare(w, EXE)
    assert digest(PROBE) != digest(EXE)
    assert (BUILD/"probe/reject.omni").read_bytes() == (ROOT/"src/bootstrap/wiring/회로출력.omni").read_bytes().replace(
        '반환 성공(포함)'.encode(), '반환 실패("E_PROBE_ROUTE")'.encode())
    before = {f.name: digest(f) for f in w.iterdir()}
    jobs = [
        ["build", BOARD, "bad.v", "--circuit", "한쪽"],
        ["build-circuit", BOARD, "한쪽", "bad.v"],
        ["verify-circuit", BOARD, "한쪽", COMB],
        ["netlist", BOARD, "한쪽"], ["trace-circuit", BOARD, "한쪽"],
        ["build-clock", BOARD, PROFILE, "bad.v"], ["verify-clock", BOARD, PROFILE, CLOCK],
        ["map-clock", BOARD, PROFILE], ["trace-clock", BOARD, PROFILE],
        ["sim-clock", BOARD, PROFILE, "두버튼.wave"],
        ["sim-circuit", BOARD, "한쪽", "0b010", "0b0", "0b1", "0b0"],
    ]
    for args in jobs:
        cli(w, *args, *LINK, fail="E_PROBE_ROUTE", exe=PROBE)
        assert before == {f.name: digest(f) for f in w.iterdir()}
    for args in (["go", BOARD],):
        assert cli(w, *args, *LINK, exe=PROBE) == cli(w, *args, *LINK)
    return dict(probe=digest(PROBE), image=digest(BUILD/"probe/logic.obc"), binary=digest(EXE),
                rejected=[a[0] for a in jobs], independent=["go"])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        report = refuse(Path(d))
    driver.sealed(OUT/"guard.json", report)
    print("PASS", report["rejected"], report["independent"])
