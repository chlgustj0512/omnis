"""Report acceptance at the reviewed host boundaries. A lifted limit is allowed."""
import argparse
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory

from test_channels import fn


def fixtures():
    for n in (16, 17):
        args = [(f"p{i}", "integer") for i in range(n)]
        call = "helper(" + ",".join(f"p{i}:{i}" for i in range(n)) + ")"
        yield f"parameters-{n}", (fn(1, "helper", args, "integer", ["return p0"]) +
                                  fn(2, "main", [], "integer", ["return " + call])), "0", n > 16
    rest = "".join(fn(i, f"f{i-1}", [], "integer", ["return 1"]) for i in range(2, 1366))
    for n in (4095, 4096, 4097):
        extra = ["const a value:0", "const b value:0"][:n-4095]
        program = fn(1, "main", [], "integer", extra + ["return 1"]) + rest
        assert len(program.splitlines()) == n
        yield f"nodes-{n}", program, "1", n > 4096


def probe_functions(exe, work):
    """A document can have many statements before it has too many functions."""
    for n in (4095, 4096, 4097):
        path = work / f"functions-{n}.omni"
        helpers = "".join(fn(i, f"f{i}", [], "integer", [f"return {i}"]) for i in range(1, n))
        source = helpers + fn(n, "main", [], "integer", [f"return f1() + f{n-1}()"])
        size = path.write_bytes(source.encode())
        image = path.with_suffix(".obc")
        direct = run([exe, "run", path, "main"], capture_output=True, timeout=180)
        build = run([exe, "build", path, image], capture_output=True, timeout=180)
        if direct.returncode or build.returncode:
            assert n > 4096 and not image.exists(), (n, direct, build)
            for result in (direct, build):
                assert result.returncode == 3 and not result.stdout and b"E_RESOURCE" in result.stderr, result
                assert f"[{n}]".encode() in result.stderr, result
            verdict = "E_RESOURCE"
        else:
            saved = run([exe, "run", image, "main"], capture_output=True, timeout=180)
            assert saved.returncode == 0 and not (direct.stderr or build.stderr or saved.stderr)
            assert direct.stdout == saved.stdout and direct.stdout.decode().strip() == str(n)
            verdict = str(n)
        print(path.stem, size, verdict)


def probe(exe, work):
    for name, source, value, may_exceed in fixtures():
        path = work / (name + ".omni")
        size = path.write_bytes(source.encode())
        result = run([exe, "run", path], capture_output=True, timeout=120)
        if result.returncode:
            assert may_exceed and result.returncode == 3 and not result.stdout, (name, result)
            assert b"E_RESOURCE" in result.stderr, (name, result.stderr)
            verdict = "E_RESOURCE"
        else:
            assert result.stdout.decode().strip() == value and not result.stderr, (name, result)
            verdict = value
        print(name, size, verdict)


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--functions", action="store_true", help="함수 수 경계에서 원문과 빌드 결과도 비교")
    args = cli.parse_args()
    with TemporaryDirectory() as home:
        exe = args.exe.resolve(strict=True)
        probe(exe, Path(home))
        if args.functions:
            probe_functions(exe, Path(home))
