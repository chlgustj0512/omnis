"""Distinguish command heap limits, program output and OS process counters."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import ROOT, digest, run
from windows_memory import measure


MIB = 1 << 20
SOURCE = ROOT / "examples/systems/메모리예산.omni"


def large_source(count=130):
    # Duplicate expressions deliberately exercise the ordinary compiler's
    # plan reuse. All 130 independently callable functions remain in the OBC.
    row = ",".join(["1"] * 1100)
    return "\n".join(f"{i} 함수 함수{i}\n{i}-1 출력 목록<정수>\n{i}-2 반환 [{row}]"
                     for i in range(1, count + 1)).encode()


def trial(w, exe, args, *, fail=False, observe=True):
    cmd = (["--memory-stats"] if observe else []) + args
    code, out, err, process = measure(w, exe, cmd)
    lines = err.decode("utf8").splitlines()
    sample = json.loads(lines.pop()) if observe else None
    if sample:
        assert sample["format"] == "omnis-memory/1"
        assert 0 <= sample["buildPeakBytes"] <= sample["buildLimitBytes"]
        assert 0 <= sample["runPeakBytes"] <= sample["runLimitBytes"]
    if fail:
        assert code == 3 and not out and any("E_RESOURCE" in line and "메모리" in line for line in lines), (cmd, code, err)
    else:
        assert not code and not lines, (cmd, code, err)
    return out, dict(exit=code, process=process, managed=sample)


def large_cases(w, exe, baseline=None):
    source, target = w / "넓게.omni", w / "넓게.obc"
    source.write_bytes(large_source())
    (w / SOURCE.name).write_bytes(SOURCE.read_bytes())
    before = digest(source), digest(SOURCE)
    rows = {}
    build = ["build", source.name, target.name]
    store = ["run", SOURCE.name, "모두보관", "--arg", "144"]
    stream = [*store[:2], "하나씩", *store[3:]]
    expected = str(144 * MIB).encode()

    if baseline:
        for name, cmd in [("oldBuild", build), ("oldStore", store), ("oldStream", stream)]:
            out, rows[name] = trial(w, baseline, cmd, fail=cmd != stream, observe=False)
            assert not target.exists()
            if cmd == stream:
                assert out.strip() == expected

    # The original 130-function case now fits the shared budget. Keep the
    # identical input and move the refusal test to a larger program.
    out, rows["sharedBuild"] = trial(w, exe, build)
    assert json.loads(out)["bytes"] == target.stat().st_size
    shared = rows["sharedBuild"]["managed"]
    assert not shared["split"] and shared["buildLimitBytes"] == 128 * MIB and not shared["runsStarted"]
    extra = w / "같은내용.obc"
    out, rows["largerBuild"] = trial(w, exe, ["--build-memory", "192MiB", *build[:-1], extra.name])
    assert json.loads(out)["bytes"] == extra.stat().st_size
    assert not rows["largerBuild"]["managed"]["runsStarted"] and digest(extra) == digest(target)
    larger, expanded = w / "더넓게.omni", w / "더넓게.obc"
    larger.write_bytes(large_source(150))
    original = digest(larger)
    expand = ["build", larger.name, expanded.name]
    _, rows["overBudget"] = trial(w, exe, expand, fail=True)
    limited = rows["overBudget"]["managed"]
    assert not expanded.exists() and not limited["split"] and limited["buildLimitBytes"] == 128 * MIB
    assert not limited["runsStarted"] and digest(larger) == original
    out, rows["expandedBuild"] = trial(w, exe, ["--build-memory", "192MiB", *expand])
    assert json.loads(out)["bytes"] == expanded.stat().st_size and digest(larger) == original
    assert rows["expandedBuild"]["managed"]["buildPeakBytes"] > 128 * MIB
    assert rows["expandedBuild"]["managed"]["runsStarted"] == 0
    assert json.loads(run(exe, "run", expanded, "함수150")) == [1] * 1100
    for entry in ("함수1", "함수130"):
        values = run(exe, "--build-memory", "64MiB", "--run-memory", "2MiB", "run", target, entry)
        assert json.loads(values) == [1] * 1100
    _, rows["sharedStore"] = trial(w, exe, store, fail=True)
    _, rows["smallStore"] = trial(w, exe, ["--build-memory", "192MiB", "--run-memory", "128MiB", *store], fail=True)
    for label, size, args in [("largerStore", "192MiB", store), ("smallStream", "8MiB", stream)]:
        out, row = trial(w, exe, ["--build-memory", "1MiB", "--run-memory", size, *args])
        assert row["managed"]["runsStarted"] == 1 and out.strip() == expected
        rows[label] = row | {"result": int(out)}
    assert rows["largerStore"]["managed"]["runPeakBytes"] > 144 * MIB
    assert (digest(source), digest(w / SOURCE.name)) == before
    return dict(format="omnis-budget-check/1", runner=digest(exe),
                baseline=digest(baseline) if baseline else None, sample=before[1],
                source=before[0], sourceBytes=source.stat().st_size,
                image=digest(target), imageBytes=target.stat().st_size,
                expandedSource=original, expandedImage=digest(expanded), rows=rows)


def boundaries(w, exe):
    # Use a small collection threshold. A generous budget can yield a higher
    # peak on the same input because unreachable values survive longer.
    short = w / "단문.omni"
    short.write_bytes('1 함수 주함수\n1-1 출력 글자\n1-2 반환 "안녕"\n'.encode())
    args = ["run", short.name]
    _, row = trial(w, exe, ["--run-memory", "256", *args])
    build, runtime = (row["managed"][key] for key in ("buildPeakBytes", "runPeakBytes"))
    for b, r in [(build, runtime), (build-1, runtime), (build, runtime-1)]:
        fail = b < build or r < runtime
        out, record = trial(w, exe, ["--build-memory", str(b), "--run-memory", str(r), *args],
                            fail=fail)
        assert record["managed"]["runsStarted"] == int(b == build)
        if not fail:
            assert out.decode().strip() == "안녕"

    echo = w / "입력.omni"
    echo.write_bytes('1 함수 그대로\n1-1 입력 이름 종류:글자\n1-2 출력 글자\n1-3 반환 이름\n'.encode())
    for option in ["--build-memory", "--run-memory", "--memory-stats"]:
        assert run(exe, "--run-memory", "1KiB", "run", echo, "그대로", "--arg",
                   json.dumps(option)) == option
    game = w / "전달.obc"
    run(exe, "build", ROOT/"examples/tasks/게임입력전달.omni", game)
    large_heap = ["--run-memory", "1GiB", "run", game]
    ordinary = run(exe, "run", game)
    assert "모름" in ordinary and "없음" in ordinary
    assert run(exe, *large_heap) == ordinary
    assert run(exe, *large_heap, "--channel-bytes", "0") == '실패("no_space")'
    run(exe, *large_heap, "--channel-bytes", str(128*MIB+1), error="E_CHANNEL_BUDGET")


def controls(w, exe):
    prefix = ["--build-memory", "1MiB", "--run-memory", "6144KiB"]
    package, target, other = w/"예시.ons", w/"첫.obc", w/"둘.obc"
    original = digest(SOURCE)
    run(exe, "pack", package, SOURCE)
    run(exe, "build", SOURCE, target)
    run(exe, "--build-memory", "1048576", "build", SOURCE, other)
    assert target.read_bytes() == other.read_bytes()
    saved = digest(package), digest(target)
    # This command uses a different loader and allocator from direct source runs.
    image_task = ["run", target, "모두보관", "--arg", "144"]
    run(exe, *image_task, error="E_RESOURCE")
    assert run(exe, "--run-memory", "192MiB", *image_task) == str(144 * MIB)
    for cmd, path in [("run", target), ("run", package), ("go", SOURCE), ("run", SOURCE)]:
        task = [cmd, path, "모두보관", "--arg", "4"]
        result = run(exe, *task)
        assert result == str(4 * MIB) == run(exe, *prefix, *task)
        run(exe, "--run-memory", "1", *task, error="--run-memory")
        run(exe, "--run-memory", "1GiB", "--build-memory", "1", *task, error="--build-memory")
    fresh = w/"실패.obc"
    for out in [fresh, target]:
        run(exe, "--build-memory", "64KiB", "build", SOURCE, out, error="--build-memory")
    assert not fresh.exists()
    for value in ["", "0", "-1", "+1", "12 ", "1.5MiB", "1MB", "KiB", "1025MiB",
                  "2GiB", "1073741825", "9"*90]:
        run(exe, "--build-memory", value, "build", SOURCE, fresh, error="E_ARGUMENT")
    for args in [prefix, ["--memory-stats"] * 2, ["--build-memory", "1"] * 2]:
        run(exe, *args, "build", SOURCE, fresh, error="E_ARGUMENT")
    run(exe, "--run-memory", error="E_ARGUMENT")
    run(exe, "--memory-stats", "pack", fresh, SOURCE, error="E_ARGUMENT")
    run(exe, "--run-memory", "2", "--run-memory", "1", "run", target, error="E_ARGUMENT")
    assert not fresh.exists()

    base = ["run-many", target, "--expect", saved[1]]
    case = ["--case", "모두보관", "--arg", "4"]
    out, row = trial(w, exe, [*prefix, *base, "--usage", "--unbox-inputs", *case*3])
    report = json.loads(out)
    assert report["results"] == json.loads(run(exe, *base, *case*3))["results"]
    assert len(report["usage"]["samples"]) == row["managed"]["runsStarted"] == 3
    assert 4*MIB < row["managed"]["runPeakBytes"] <= 6*MIB
    _, row = trial(w, exe, [*prefix, *base, *case, *case[:-1], "9"], fail=True)
    assert row["managed"]["runsStarted"] == 2
    # Retaining a large result after the case must not bypass the build limit.
    retained = ["--run-memory", "16MiB", *base, "--case", "조각만들기"]
    run(exe, "--build-memory", "128KiB", *retained, error="검산 결과가")
    kept = json.loads(run(exe, "--build-memory", "2MiB", *retained))
    assert json.loads(kept["results"][0]["value"]) == "0123456789abcdef" * 4**7
    run(exe, *prefix, *base[:-1], "0"*64, *case, error="E_EXPECT")
    run(exe, *prefix, "run", target, "모두보관", "--arg", "4")
    assert digest(SOURCE) == original and saved == (digest(package), digest(target))


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="옴니스 예산 ") as folder:
        w = Path(folder)
        exe = args.exe.resolve(strict=True)
        boundaries(w, exe)
        controls(w, exe)
        results = large_cases(w, exe, args.baseline.resolve(strict=True) if args.baseline else None)
        if args.json:
            print(json.dumps(results, indent=2))
        else:
            print("빌드·실행 예산 통과 · 130·150개 함수, 144MiB 보관과 분할, 고갈 후 재실행, 원본 보존")
