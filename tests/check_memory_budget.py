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


def arithmetic(w, exe):
    # The discarded lists used to survive longer under a larger allowance.
    # 2257 bytes worked, 2258 failed partway through the power.
    src = w / "power.omni"
    src.write_bytes(b"""1 function calc
1-1 input n type:integer
1-2 input x type:integer
1-3 output integer
1-4 var temp type:integer value:0
1-5 loop mode:times count:n
1-5-1 set target:temp value:list.length([x,x,x])
1-6 return x^511%5
""")
    image = src.with_suffix(".obc")
    run(exe, "build", src, image)
    args = ["calc", "--arg", "3", "--arg", "2"]
    expected = str(pow(2, 511, 5))
    for limit in (2257, 2258, 2495, 2496):
        for path in (src, image):
            assert run(exe, "--run-memory", limit, "run", path, *args) == expected
    batch = run(exe, "--run-memory", 2258, "run-many", image, "--case", *args)
    assert json.loads(batch)["results"][0]["value"] == expected
    _, failure = trial(w, exe, ["--run-memory", "1280", "run", image.name, *args], fail=True)
    assert failure["managed"]["runPeakBytes"] <= 1280

    # Both lists are read after the power. A later digit allocation can
    # still need spare cells from the second list after trimming the first.
    src = w / "lists.omni"
    src.write_bytes(b"""1 function main
1-1 output integer
1-2 var a type:list<text> value:[]
1-3 loop mode:times count:9
1-3-1 set target:a value:list.append(a,"k")
1-4 var b type:list<text> value:[]
1-5 loop mode:times count:9
1-5-1 set target:b value:list.append(b,"k")
1-6 const z value:2^500
1-7 return z+list.length(a)+list.length(b)
""")
    for limit in (3548, 3887, 3888, 4163):
        assert run(exe, "--run-memory", limit, "run", src) == str(2**500 + 18)

    # (2**64 - 1) + seven sevenths. Each image owns its recovery point.
    seven = w / "seven.obc"
    run(exe, "build", ROOT / "examples/numbers/일곱조각.omni", seven)
    limits = (1441, 1442, 1536)
    jobs = [v for n in limits for v in ("--image", seven, "주함수", "--image-memory", n)]
    rows = json.loads(run(exe, "run-images", "--slice-instructions", 1, *jobs))["images"]
    for row, limit in zip(rows, limits, strict=True):
        assert row["value"] == str(2**64) and row["memoryPeakBytes"] <= limit, row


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


def file_drivers(w, exe):
    from check_binary_stream import APPS, LIB, LOCK
    from check_rows_refactor import CALLS, PROGRAM
    from check_stream_bytes import ENTRIES, SWAP, built, program, swap
    from test_fold_file import GENERIC, SIMPLE

    def build(name, text):
        src = w/(name+".omni")
        src.write_text(text, encoding="utf8")
        return built(exe, src)

    def expect(cmd, *, dest=None):
        # Every command owns exactly one run. Reject both before the first
        # callback and during execution without leaving partial output.
        before = set(w.iterdir())
        for phase, runs in [("build", 0), ("run", 1)]:
            _, row = trial(w, exe, ["--"+phase+"-memory", "1", *cmd], fail=True)
            assert row["managed"]["runsStarted"] == runs and set(w.iterdir()) == before
        default = run(exe, *cmd)
        if dest:
            expected = dest.read_bytes()
            dest.unlink()
        out, row = trial(w, exe, cmd)
        assert json.loads(out) == json.loads(default)
        assert row["managed"]["runsStarted"] == 1 and not row["managed"]["split"]
        if dest:
            assert dest.read_bytes() == expected
            dest.unlink()
        out, row = trial(w, exe, ["--build-memory", "2MiB", "--run-memory", "128KiB", *cmd])
        info = row["managed"]
        assert info["split"] and info["runsStarted"] == 1
        assert info["buildPeakBytes"] > 0 and info["runPeakBytes"] > 0
        assert json.loads(out) == json.loads(default)
        if dest:
            assert dest.read_bytes() == expected
        assert set(w.iterdir()) == (before | {dest} if dest else before)
        return json.loads(out)

    data, empty, table = w/"audio.raw", w/"empty", w/"prices.csv"
    raw = bytes(range(256))*60
    data.write_bytes(raw)
    empty.write_bytes(b"")
    table.write_bytes("가격,이름\nA,x\n".encode())
    single = build("one", SIMPLE)
    expect(["fold-file", single, *GENERIC, "--read-file", data])
    many = build("many", SIMPLE.replace("2-4 return", "2-6 return").replace(
        "2-3 output", "2-3 input which type:integer\n2-4 input last0 type:boolean\n2-5 output"))
    dst = w/"fold.txt"
    multi = expect(["fold-files", many, *GENERIC, "--read-file", data,
                    "--read-file", empty, "--write-text", dst], dest=dst)
    assert multi["files"] == 2 and multi["chunks"] == 31 and dst.read_bytes() == b"done"
    expect(["fold-rows", build("table", PROGRAM), *CALLS, "--read-file", table, "--arg", "2"])

    def transform(image, entries, source, saved, wanted, args=(), extra=()):
        originals = {p: p.read_bytes() for p in (source, *extra)}
        params = [image, *entries, *(arg for p in (source, *extra) for arg in ("--read-file", p))]
        plan = expect(["plan-stream", *params, *args])
        tail = ["--out", saved, "--expect", plan["ticket"], *args]
        for action in ("save", "verify"):
            result = expect([action+"-stream", *params, *tail], dest=saved if action == "save" else None)
            assert result["ticket"] == plan["ticket"] and result["plan"] == plan["plan"]
            assert all(p.read_bytes() == raw for p, raw in originals.items()) and saved.read_bytes() == wanted

    transform(build("swap", SWAP.read_text(encoding="utf8")), ENTRIES, data, w/"saved.raw",
              swap(raw, 3), ["--arg", "3"])
    lines = w/"lines.bin"
    lines.write_bytes(b"x"*511+b"\r\n\r")
    text = build("lines", (ROOT/"src/stream/줄표시.omni").read_text(encoding="utf8"))
    transform(text, ["준비", "줄표시", "완료"], lines, w/"tags.txt", b"CRLF\nCR\n")
    height = w/"terrain.obc"
    run(exe, "build", APPS/"높이내보내기.omni", height, "--source", APPS/"지형.omni",
        "--lock", LOCK, "--library", LIB)
    pgm = w/"test.pgm"
    pgm.write_bytes(b"P5\n3 1\n65535\n\x01\x02\x80\x00\xff\xff")
    transform(height, ["내보내기준비", "높이내보내기", "내보내기완료"], pgm, w/"height.raw",
              b"\x02\x01\x00\x80\xff\xff")

    other = w/"other.raw"
    other.write_bytes(raw[::-1])
    callbacks = ["begin", "transform", "finish"]
    aligned = build("aligned", program("file.chunk", "chunk2", sources=2))
    transform(aligned, callbacks, data, w/"aligned.raw", raw[::-1], extra=[other])

    # Both layouts have emitted 30 chunks when the summary needs more
    # memory. Neither may publish a partial copy even with a valid ticket.
    for n, value, wanted in [(1, "chunk", raw), (2, "chunk2", raw[::-1])]:
        text = program("file.chunk", value, sources=n).replace('"done"', '"'+4096*"a"+'"')
        late = build(f"late{n}", text)
        inputs = [late, *callbacks, "--read-file", data]
        if n == 2:
            inputs.extend(["--read-file", other])
        ticket = json.loads(run(exe, "plan-stream", *inputs))["ticket"]
        target = w/f"late{n}.bin"
        save = ["save-stream", *inputs, "--out", target, "--expect", ticket]
        before = set(w.iterdir())
        code, out, err, _ = measure(w, exe, ["--run-memory", "4KiB", *save])
        assert code == 3 and not out and b"[4-3] E_RESOURCE" in err and b"--run-memory" in err, err
        assert set(w.iterdir()) == before and data.read_bytes() == raw and other.read_bytes() == raw[::-1]
        run(exe, "--run-memory", "32KiB", *save)
        assert target.read_bytes() == wanted
    run(exe, "--memory-stats", "plan-stream-extra", *inputs, error="E_ARGUMENT")
    run(exe, "--run-memory", "1MiB", "check-driver", late, "plan-stream",
        "begin", "transform", "finish", error="E_ARGUMENT")


def compare_files(w, baseline, exe):
    """Paired runs include process launch. Only default, uninstrumented commands."""
    from statistics import median
    from check_stream_bytes import ENTRIES, SWAP
    from test_fold_file import GENERIC, SIMPLE

    rows = {}
    data = w/"samples.raw"
    data.write_bytes(bytes(range(256))*384)
    small = w/"small.omni"
    small.write_text(SIMPLE, encoding="utf8")
    programs = [("stereo", SWAP, ENTRIES, ["--arg", "3"]),
                ("endings", ROOT/"src/stream/줄표시.omni", ["준비", "줄표시", "완료"], []),
                ("bytes", small, GENERIC, [])]
    for name, src, calls, tail in programs:
        image, prior = w/(name+".obc"), w/(name+"-old.obc")
        run(exe, "build", src, image)
        run(baseline, "build", src, prior)
        assert image.read_bytes() == prior.read_bytes()
        command = "fold-file" if name == "bytes" else "plan-stream"
        cmd = [command, image, *calls, "--read-file", data, *tail]
        expected = run(baseline, *cmd)
        assert run(exe, *cmd) == expected
        samples = {"before": [], "after": []}
        for i in range(8):
            pair = [("before", baseline), ("after", exe)]
            for key, path in (reversed(pair) if i % 2 else pair):
                out, row = trial(w, path, cmd, observe=False)
                assert json.loads(out) == json.loads(expected)
                samples[key].append(row["process"])
        rows[name] = {key: {k: median(x[k] for x in runs) for k in runs[0]} for key, runs in samples.items()}
    return rows


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--baseline", type=Path)
    parser.add_argument("--file-baseline", type=Path, help="Compare default file jobs with a byte-stream runner")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="옴니스 예산 ") as folder:
        w = Path(folder)
        exe = args.exe.resolve(strict=True)
        jobs = w/"drivers"
        jobs.mkdir()
        file_drivers(jobs, exe)
        boundaries(w, exe)
        arithmetic(w, exe)
        controls(w, exe)
        results = large_cases(w, exe, args.baseline.resolve(strict=True) if args.baseline else None)
        if args.file_baseline:
            results["fileDrivers"] = compare_files(jobs, args.file_baseline.resolve(strict=True), exe)
        if args.json:
            print(json.dumps(results, indent=2))
        else:
            if args.file_baseline:
                print(json.dumps(results["fileDrivers"], indent=2))
            print("파일 실행 예산 · 누적 3종과 변환 3종, 준비·실행 거절, 원본 1·2개에서 30조각 후 요약 실패와 사본 정리 확인")
            print("빌드·실행 예산 통과 · 130·150개 함수, 144MiB 보관과 분할, 고갈 후 재실행, 원본 보존")
