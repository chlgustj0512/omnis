"""Run prior native, editing and solver checks against the board build."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import subprocess
import sys
import tempfile
from unittest.mock import patch

import regress_contrast as baseline
from regress_contrast import ROOT, digest, read, previous
import legacy_contrast as legacy
import check_contrast as solver
import guard_contrast as guards
from trial_contrast import driver

EXE = ROOT / "build/board/omnis.exe"
OUT = ROOT / "output/board-0.23"
suites = previous.prior.inherited


def audit():
    with patch.multiple(baseline, EXE=EXE, OUT=OUT):
        return baseline.audit()


def check_later():
    with patch.object(baseline, "EXE", EXE):
        baseline.goals()
        assert legacy.check() == dict(read(baseline.OUT / "legacy.json"), binary=digest(EXE))
    for module, test, name in ((solver, solver.tests, "checks"), (guards, guards.test, "guards")):
        with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as d, patch.object(module, "EXE", EXE):
            with patch.object(solver, "ENGINE", ROOT / "build/board/contrast.obc"):
                assert test(Path(d)) == dict(read(baseline.OUT / (name + ".json")), binary=digest(EXE))
    return dict(binary=digest(EXE), earlier={k: digest(baseline.OUT / (k + ".json"))
                                            for k in ("legacy", "checks", "guards", "compatibility")})


def check_case(k):
    assert k in suites.CHECKS
    with patch.multiple(suites, EXE=EXE, OUT=OUT):
        suites.run(k)


def regress():
    with patch.multiple(previous.prior, OUT=OUT, EXE=EXE):
        previous.prior.prepare()

    def launch(k):
        path = OUT / "regression" / (k + ".json")
        if "--resume" in sys.argv and path.exists():
            assert read(path)["binary"] == digest(EXE)
            return  # audit() rechecks all signatures, including resumed cases.
        mode = ["--release"] if "--release" in sys.argv else []
        subprocess.run([sys.executable, "-X", "utf8", __file__, *mode, "--case", k], check=True)

    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(launch, suites.CHECKS))
    with patch.multiple(previous, OUT=OUT, EXE=EXE):
        previous.run()
    assert read(OUT / "compatibility.json") == dict(read(baseline.OUT / "compatibility.json"), binary=digest(EXE))
    print("PASS", audit(), "native suites")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    if "--release" in sys.argv:
        OUT = OUT / "release"
        OUT.mkdir(exist_ok=True)
        parent = EXE.parent
        EXE = parent / "release/omnis.exe"
        if "--case" not in sys.argv:
            # Test-only fixtures for legacy comparisons. The scratch build for
            # the older native suites and the editor check have disjoint inputs.
            files = ("quantities.obc", "spans.obc", "contrast.obc") if "--later" in sys.argv else (
                "generator.obc", "contracts.obc", "profile.obc", "contracts.omni", "generator.omni")
            for file in files:
                previous.copy_same(parent / file, EXE.parent / file)
    if "--case" in sys.argv:
        check_case(sys.argv[-1])
    elif "--later" in sys.argv:
        OUT.mkdir(exist_ok=True)
        driver.sealed(OUT / "legacy.json", check_later())
        print("PASS editor and selector")
    else:
        regress()
