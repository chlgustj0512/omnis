"""Measure preparation separately from execution. Preserve the same program."""
import argparse
import json
from shutil import copyfile
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unicodedata import normalize

from check_document_scale import low_budget
from check_local_scale import handled_program
from check_refactor import digest, run
from check_result_owners import previous_examples
from source_fixture import fixed_id, pin
from test_channels import fn
from windows_memory import measure

MIB = 1 << 20


def sample(exe, work, action, *paths, expanded=False, refuse=False):
    options = ["--build-memory", "256MiB"] if expanded else []
    code, out, err, process = measure(work, exe, ["--memory-stats", *options, action, *(p.name for p in paths)])
    *messages, last = err.decode().splitlines()
    memory = json.loads(last)
    assert memory["format"] == "omnis-memory/1" and memory["split"] == expanded
    assert memory["buildPeakBytes"] <= memory["buildLimitBytes"] == (256 if expanded else 128) * MIB
    assert memory["runLimitBytes"] == 128 * MIB
    if refuse:
        assert code == 3 and not out and "E_RESOURCE" in "\n".join(messages)
        assert not memory["runsStarted"] and not memory["runPeakBytes"]
        return
    assert code == 0 and not messages, (action, paths, code, messages)
    assert memory["runsStarted"] == int(action == "run")
    value = int(out) if action == "run" else json.loads(out)["bytes"]
    return value, memory, process


def scale(exe, work, count, previous):
    src = work / f"processed{count}.omni"
    src.write_bytes(handled_program(count).encode())
    before = digest(src)
    image = src.with_suffix(".obc")
    old_image = work / f"reference{count}.obc"  # same name length as the new output
    stats = []
    for tool in ([previous, exe] if previous else [exe]):
        old = tool == previous
        target = old_image if old else image
        # Same source name and data. Extra budget only to observe a refused
        # baseline. A failed attempt must not be counted as a fast execution.
        expanded = old and count >= 3072
        if expanded:
            sample(tool, work, "run", src, refuse=True)
            sample(tool, work, "build", src, target, refuse=True)
            assert not target.exists()
        value, direct, process = sample(tool, work, "run", src, expanded=expanded)
        size, build, _ = sample(tool, work, "build", src, target, expanded=expanded)
        result, loaded, _ = sample(tool, work, "run", target)
        assert value == result == count and size == target.stat().st_size
        assert direct["runPeakBytes"] == loaded["runPeakBytes"]
        assert digest(src) == before
        stats.append(dict(direct=direct["buildPeakBytes"], build=build["buildPeakBytes"],
                          load=loaded["buildPeakBytes"], run=direct["runPeakBytes"], process=process))
    if previous:
        assert old_image.read_bytes() == image.read_bytes()
        assert stats[0]["run"] == stats[1]["run"], (count, stats)
        assert stats[0]["load"] >= stats[1]["load"], (count, stats)
        for key in ("direct", "build"):
            assert stats[0][key] > stats[1][key], (count, key, stats)
        print(json.dumps(dict(count=count, sourceBytes=src.stat().st_size, imageBytes=size,
                              previous=stats[0], current=stats[1])))
    if count == 4096:
        low_budget(exe, src, image)
        assert run(exe, "run", image) == str(count)


def rejection(exe, *args, error):
    result = subprocess.run([exe, *args], capture_output=True, timeout=120)
    assert result.returncode == 2 and not result.stdout and error.encode() in result.stderr, result
    return result.stderr.decode().strip()


def diagnostics(exe, work, previous):
    # Normalization applies to the name while every code point in a literal
    # survives. Decode a short escape, a four-byte character and a decomposed Korean name.
    name = normalize("NFD", "노래")
    code = (fn(1, "main", [], "text", [f'const {name} value:"기타\\n🎶{name}"', "return 노래"]) +
            fn(2, "fault", [("n", "integer")], "rational", ["return 1/n"]))
    src = work / "음악.omni"
    src.write_bytes(pin(code, "prepare", 0, True).encode())
    saved, image = src.with_suffix(".ons"), src.with_suffix(".obc")
    run(exe, "pack", saved, src)
    run(exe, "build", src, image)
    identity = fixed_id("prepare/0/2-3")
    for path in (src, saved, image):
        assert run(exe, "run", path, "main").splitlines() == ["기타", "🎶" + name]
        assert run(exe, "run", path, "fault", "--arg", "3") == "1/3"
        cmd = ["run", path, "fault", "--arg", "0"]
        failure = rejection(exe, *cmd, error=":9 [2-3] E_ZERO_DIVIDE")
        assert f"[id={identity}]" in failure and (src if path == image else path).name in failure
        if previous:
            assert failure == rejection(previous, *cmd, error="E_ZERO_DIVIDE")
    # Exercise the last missing result and its declaring position separately
    # from the success case, including the diagnostic after many equal rows.
    bad = work / "미처리.omni"
    bad.write_bytes(handled_program(512, drop_last=True).encode())
    reason = rejection(exe, "run", bad, error="E_UNHANDLED")
    assert "[1-1026]" in reason and "'r511'" in reason, reason
    if previous:
        assert reason == rejection(previous, "run", bad, error="E_UNHANDLED")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--previous", type=Path, help="6bfb3f4 executable for the paired measurements")
    args = parser.parse_args()
    runner = args.exe.resolve(strict=True)
    prior = args.previous.resolve(strict=True) if args.previous else None
    with TemporaryDirectory() as folder:
        root = Path(folder)
        if prior:
            # Both executables account for the length of argv[0].
            prior = copyfile(prior, root / "old.exe")
            runner = copyfile(runner, root / "new.exe")
        diagnostics(runner, root, prior)
        for n in ((1, 64, 256, 512, 1024, 2048, 3072, 4096) if prior else (1, 4096)):
            scale(runner, root, n, prior)
        if prior:
            previous_examples(runner, root, prior)
    print("원문 준비 · 기본 128MiB에서 순차 결과 4,096개, 실행 파일과 오류 위치, 낮은 한도에서 원본 보호 확인")
