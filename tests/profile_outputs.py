"""Compare full output, variable output and an intentionally empty output."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_outputs import AMPLIFY, ROUTE, FILTER, SOURCE, case, command, digest, run
from profile_regions import compare_blocks


def inputs(name, silent=False):
    rows = []
    for i in range(32):
        if name == AMPLIFY:
            samples = [((i*53+j*7021) % 65536)-32768 for j in range(64)]
            rows.append(case(name, samples, (i % 5)-2))
        elif name == ROUTE:
            x = 2**31-3 if i%2 else -2**31+2
            rows.append(case(name, [(j*17+i)%47-23 for j in range(64)], x))
        else:
            assert name == FILTER
            samples = [0 if silent or j%(i%8+1) else j-32 for j in range(64)]
            rows.append(case(name, samples))
    cases, expected = zip(*rows)
    return command(cases), list(expected)


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    exe = parser.parse_args().exe.resolve(strict=True)
    with TemporaryDirectory(prefix="결과 비용 ") as folder:
        w = Path(folder)
        image = w/"예제.obc"
        names = (AMPLIFY, ROUTE, FILTER)
        run(exe, "build", SOURCE, image, *(s for n in names for s in ("--require-region", n)))
        studies = [compare_blocks(w, exe, image, name, inputs) for name in names]
        silent = compare_blocks(w, exe, image, FILTER, lambda n: inputs(n, silent=True))
        silent["silent"] = True
        studies.append(silent)
        print(json.dumps(dict(format="omnis-output-study/1", runner=digest(exe),
                              source=digest(SOURCE), image=digest(image), studies=studies),
                         ensure_ascii=False, indent=2))
