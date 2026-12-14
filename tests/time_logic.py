"""Process-to-process measurements include startup, frontend, emission and output."""
import statistics
import tempfile
from pathlib import Path
from time import perf_counter_ns

from check_logic import OUT, ROOT, EXE, PARENT, prepare, driver, digest, cli, BOARD, PROFILE, LINK
from test_circuits import fn


def measure(w):
    prepare(w, EXE)
    (w/"add.omni").write_text(fn(["signed<64>"]*2, "result<signed<64>,text>", "a + b"), "utf8")
    jobs = [("single", "build-circuit", BOARD, "한쪽", LINK),
            ("clock", "build-clock", BOARD, PROFILE, LINK),
            ("signed64", "build-circuit", "add.omni", "calc", [])]
    report = {}
    for label, cmd, src, target, args in jobs:
        durations = {"before": [], "after": []}
        runs = [("before", PARENT), ("after", EXE)]
        hashes = set()
        for i in range(12):
            for name, exe in runs[::1 if i % 2 else -1]:
                out = f"{label}{i}-{name}.v"
                start = perf_counter_ns()
                cli(w, cmd, src, target, out, *args, exe=exe)
                elapsed = perf_counter_ns() - start
                hashes.add(digest(w / out))
                if i:
                    durations[name].append(elapsed)
        assert len(hashes) == 1
        report[label] = dict(sha256=hashes.pop(), ns=durations,
                             medianMs={k: statistics.median(v)/1e6 for k, v in durations.items()})
    return dict(before=digest(PARENT), after=digest(EXE), cases=report)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        result = measure(Path(d))
    driver.sealed(OUT/"timings.json", result)
    print({name: row["medianMs"] for name, row in result["cases"].items()})
