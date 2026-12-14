"""All hardware commands must pass through the generated table for these nontrivial inputs."""
import tempfile
from pathlib import Path

from regress_gates import OUT, ROOT, EXE, BUILD
from check_logic import cli, driver, digest, prepare, BOARD, LINK, CLOCK, COMB, PROFILE

PROBE = BUILD / "probe/omnis.exe"


def refuse(w):
    prepare(w, EXE)
    assert digest(PROBE) != digest(EXE)
    assert (BUILD/"probe/probe.omni").read_bytes() == (ROOT/"src/bootstrap/gates/회로규칙.omni").read_bytes().replace(
        '반환 5'.encode(), '반환 9'.encode())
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
        ["explain-circuit", BOARD, "한쪽"], ["explain-clock", BOARD, PROFILE],
    ]
    for args in jobs:
        cli(w, *args, *LINK, fail="E_GATE_PLAN", exe=PROBE)
        assert before == {f.name: digest(f) for f in w.iterdir()}
    for args in (["go", BOARD],):
        assert cli(w, *args, *LINK, exe=PROBE) == cli(w, *args, *LINK)
    return dict(probe=digest(PROBE), image=digest(BUILD/"probe/rules.obc"), binary=digest(EXE),
                rejected=[a[0] for a in jobs], independent=["go"])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        report = refuse(Path(d))
    driver.sealed(OUT/"guard.json", report)
    print("PASS", report["rejected"], report["independent"])
