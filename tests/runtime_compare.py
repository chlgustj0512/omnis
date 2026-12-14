"""Compare source, in-memory IR and, when requested, saved bytecode."""
import os
from pathlib import Path
import subprocess
import tempfile

obc_counts = {"executed": 0, "build_rejections": 0}


def compare_obc(args, reference, timeout):
    exe, _, source, *entry = args
    with tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1] / "tmp") as folder:
        image = Path(folder) / "compiled.obc"
        result = subprocess.run([exe, "build", source, image], capture_output=True, timeout=timeout)
        expected = reference.stderr
        if result.returncode == 0:
            result = subprocess.run([exe, "run", image, *entry], capture_output=True, timeout=timeout)
            # Only the filename prefix changes. Compare the rest including line, ID and message.
            prefix = str(source).encode() + b":"
            if expected.startswith(prefix):
                name = str(image) if b" E_ENTRY:" in expected else Path(source).name
                expected = name.encode() + b":" + expected[len(prefix):]
            kind = "executed"
        else:
            assert not image.exists()
            kind = "build_rejections"
        actual = (result.returncode, result.stdout, result.stderr)
        wanted = (reference.returncode, reference.stdout, expected)
        if actual != wanted:
            raise AssertionError(f"{source}, {kind}: expected {wanted!r}, got {actual!r}")
        obc_counts[kind] += 1


def run_cli(args, timeout):
    reference = subprocess.run(args, capture_output=True, timeout=timeout)
    if args[1] == "run":
        alternate = subprocess.run([args[0], "run-ir", *args[2:]], capture_output=True, timeout=timeout)
        for field in ("returncode", "stdout", "stderr"):
            before, after = getattr(reference, field), getattr(alternate, field)
            if before != after:
                raise AssertionError(f"{args[2:]}: {field} differs\n"
                                     f"run: {reference.returncode}, {reference.stdout!r}, {reference.stderr!r}\n"
                                     f"run-ir: {alternate.returncode}, {alternate.stdout!r}, {alternate.stderr!r}")
        if os.environ.get("OMNIS_TEST_OBC") == "1":
            compare_obc(args, reference, timeout)
    return reference
