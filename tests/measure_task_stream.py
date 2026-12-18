"""Optional Windows process measurement. Never a requirement for building OMNIS."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory, TemporaryFile
from time import perf_counter, sleep

from source_fixture import pin
from test_chunk_budget import counting_stream, EXAMPLE


def measure(editor, exe, mib, budget):
    import psutil
    with TemporaryDirectory() as tmp, TemporaryFile() as out, TemporaryFile() as err:
        home = Path(tmp)
        src, data, target = home / "large.omni", home / "large.bin", home / "copy"
        raw = pin(counting_stream(EXAMPLE.read_text("utf8")), "large", 0, True).encode()
        src.write_bytes(raw)
        with data.open("wb") as output:
            block = bytes(range(256)) * 4096
            for _ in range(mib):
                output.write(block)
            output.write(b"trailer")
        size = data.stat().st_size
        command = [sys.executable, "-B", "-X", "utf8", editor, "--exe", exe, "--json", src,
                   "extract", "보내기작업", "위치", "처음위치", "--task-case", "주함수", "file:원본",
                   "--task-file", "원본", data, "--chunk-bytes", str(budget), "--out", target]
        started = perf_counter()
        peak = 0
        with subprocess.Popen(command, stdout=out, stderr=err) as child:
            process = psutil.Process(child.pid)
            while child.poll() is None:
                try:
                    peak = max(peak, process.memory_info().peak_wset)
                except psutil.NoSuchProcess:
                    break
                sleep(0.01)
        elapsed = perf_counter() - started
        out.seek(0)
        err.seek(0)
        assert src.read_bytes() == raw and peak
        row = dict(bytes=size, budget=budget, editorPeakWorkingBytes=peak, seconds=round(elapsed, 3))
        if child.returncode:
            error = err.read()
            assert b"E_TASK_REVIEW" in error and not out.read() and not target.exists(), error
            return dict(row, error="E_TASK_REVIEW")
        assert target.is_dir() and not err.read()
        cases = json.load(out)["results"]
        assert [case["quantum"] for case in cases] == [32, 1]
        assert all(case["value"] == f"성공(성공({size}))" for case in cases)
        summary = json.dumps(cases, sort_keys=True, separators=(",", ":")).encode()
        return dict(row, resultsSha256=sha256(summary).hexdigest(),
                    reads=[case["tasks"]["files"]["reads"] for case in cases])


def scratch(exe):
    """Measure normalized journal bytes separately from complete CLI working sets."""
    from contextlib import ExitStack
    from random import Random
    from unittest.mock import patch
    from check_chunk_refactor import BUDGET, Pinned, digest, forms, refactor_tasks
    from refactor_trace import Journal, capture, zlib

    if zlib is None:
        raise RuntimeError("압축 비교에는 Python zlib 모듈이 필요합니다.")
    for limit, varied in ((4144, False), (1072, False), (1072, True)):
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            _, _, image = forms(exe, home, "large", counting_stream(EXAMPLE.read_text("utf8")))
            path = home / "large.bin"
            rng = Random(812)
            with path.open("wb") as output:
                for _ in range(16):
                    output.write(rng.randbytes(1024 * 1024) if varied else bytes(range(256)) * 4096)
                output.write(b"trailer")
            cmd = [exe, "audit-tasks", image, "--review-files", "--stream", "주함수", "--task-quantum", "32",
                   "--channel-bytes", str(BUDGET), "--chunk-bytes", str(limit), "--read-file", path]
            before = None
            for compressed in (False, True):
                def journal(stack):
                    store = Journal(stack)
                    store.compressed = compressed
                    return store
                with ExitStack() as stack, patch.object(refactor_tasks, "Journal", journal):
                    source = Pinned.open(path, stack)
                    checks = []
                    result = refactor_tasks.review(capture(cmd), digest(image), "주함수", ["file:src"], 32, BUDGET,
                                                    False, details=(stack, checks), pins={1: source}, chunk_bytes=limit)
                    assert before is None or result == before
                    before = result
                    store = checks[0].records.journal
                    yield dict(budget=limit, varied=varied, compressed=compressed,
                               events=result[0]["reviewEvents"], diskBytes=store.file.seek(0, 2),
                               cachedBytes=store.size)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--repeat", type=int, default=1)
    cli.add_argument("--previous", type=Path, nargs=2, metavar=("EDITOR", "EXE"))
    cli.add_argument("--scratch", action="store_true")
    args = cli.parse_args()
    if args.scratch:
        for item in scratch(args.exe.resolve(strict=True)):
            print(json.dumps(item), flush=True)
    else:
        editor = Path(__file__).resolve().parents[1] / "src/tools/refactor.py"
        versions = [("after", editor, args.exe)]
        if args.previous:
            versions.insert(0, ("before", *args.previous))
        for i in range(args.repeat):
            for m, b in ((1, 4144), (16, 4144), (16, 1072)):
                for tag, path, runner in versions[::1 if i % 2 == 0 else -1]:
                    result = measure(path, runner, m, b)
                    print(json.dumps(dict(index=i, run=tag, **result)), flush=True)
