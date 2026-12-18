"""Check known working sizes and report the separate per-signature limit."""
import argparse
import json
from hashlib import sha256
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
        yield f"nodes-{n}", program, "1", False


def function_source(n):
    helpers = "".join(fn(i, f"f{i}", [], "integer", [f"return {i}"]) for i in range(1, n))
    return helpers + fn(n, "main", [], "integer", [f"return f1() + f{n-1}()"])


def build_functions(exe, source, image, n, previous):
    result = run([exe, "--memory-stats", "build", source, image, "--stats"],
                 capture_output=True, timeout=180)
    if result.returncode:
        assert previous and n > 4096 and result.returncode == 3 and not image.exists(), result
        assert b"[4097] E_RESOURCE" in result.stderr and not result.stdout, result
        print(n, "previous", "E_RESOURCE")
        return None
    stats = json.loads(result.stdout)
    memory = json.loads(result.stderr)
    data = image.read_bytes()
    assert stats["keptFunctions"] == n and stats["bytes"] == len(data)
    print(n, "previous" if previous else "current", source.stat().st_size,
          memory["buildPeakBytes"], len(data), sha256(data).hexdigest())
    return data


def probe_functions(exe, work, previous):
    """The old cliff must stay open for source, build and saved execution."""
    for n in (2, 4095, 4096, 4097, 8193):
        path = work / f"functions-{n}.omni"
        path.write_bytes(function_source(n).encode())
        image = path.with_suffix(".updated.obc")
        current = build_functions(exe, path, image, n, False)
        for program in (path, image):
            result = run([exe, "run", program, "main"], capture_output=True, timeout=180)
            assert result.returncode == 0 and not result.stderr, result
            assert result.stdout.decode().strip() == str(n), result
        if previous:
            old = build_functions(previous, path, path.with_suffix(".original.obc"), n, True)
            if old is not None:
                assert current == old, n
            else:
                result = run([previous, "run", image, "main"], capture_output=True, timeout=180)
                assert result.returncode and b"E_OBC" in result.stderr and not result.stdout, result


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
    cli.add_argument("--previous", type=Path, help="이전 실행기와 함수 수별 결과·메모리·파일 비교")
    args = cli.parse_args()
    with TemporaryDirectory() as home:
        exe = args.exe.resolve(strict=True)
        probe(exe, Path(home))
        if args.functions or args.previous:
            probe_functions(exe, Path(home), args.previous.resolve(strict=True) if args.previous else None)
