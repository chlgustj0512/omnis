"""A last-line refusal must propagate from every command that emits HDL."""
import tempfile
from pathlib import Path

from check_logic import OUT, ROOT, EXE, BUILD, cli, driver, digest, prepare, BOARD, LINK, CLOCK, COMB, PROFILE

PROBE = BUILD / "probe/reject.exe"


def refuse(w):
    prepare(w, EXE)
    assert digest(PROBE) != digest(EXE)
    assert (BUILD/"probe/reject.omni").read_bytes() == (ROOT/"src/bootstrap/회로출력.omni").read_bytes().replace(
        '반환 성공("endmodule")'.encode(), '반환 실패("E_PROBE_LAST_LINE")'.encode())
    before = {f.name: digest(f) for f in w.iterdir()}
    jobs = [
        ["build", BOARD, "bad.v", "--circuit", "한쪽"],
        ["build-circuit", BOARD, "한쪽", "bad.v"],
        ["verify-circuit", BOARD, "한쪽", COMB],
        ["netlist", BOARD, "한쪽"], ["trace-circuit", BOARD, "한쪽"],
        ["build-clock", BOARD, PROFILE, "bad.v"], ["verify-clock", BOARD, PROFILE, CLOCK],
        ["map-clock", BOARD, PROFILE], ["trace-clock", BOARD, PROFILE],
    ]
    for args in jobs:
        cli(w, *args, *LINK, fail="E_PROBE_LAST_LINE", exe=PROBE)
        assert before == {f.name: digest(f) for f in w.iterdir()}
    for args in (["sim-clock", BOARD, PROFILE, "두버튼.wave"],
                 ["sim-circuit", BOARD, "한쪽", "0b010", "0b0", "0b1", "0b0"],
                 ["go", BOARD]):
        assert cli(w, *args, *LINK, exe=PROBE) == cli(w, *args, *LINK)
    return dict(probe=digest(PROBE), image=digest(BUILD/"probe/logic.obc"), binary=digest(EXE),
                rejected=[a[0] for a in jobs], independent=["sim-clock", "sim-circuit", "go"])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        report = refuse(Path(d))
    driver.sealed(OUT/"guard.json", report)
    print("PASS", report["rejected"], report["independent"])
