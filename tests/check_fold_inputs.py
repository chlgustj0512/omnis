"""Compare scalar argument storage on the very same verified file callback images."""
import argparse
import json
from pathlib import Path
from statistics import median
import subprocess
from tempfile import TemporaryDirectory

from check_binary_stream import ENTRIES, LIB, LINE, LINES, audio, build, call, check_case, command, maps
from check_fold_refactor import reject
from check_keep_app import GROUP, KEEP, LAND, WAVE, fixture
from check_refactor import Suite, digest, refactor, run
from check_usage import SOURCE, TYPED, WORLD
from check_workspace import tree

FLAG = "--unbox-inputs"
FORWARD = ["signature", "바이트::정수읽기", "정수읽기구현", "--order",
           "조각", "기준", "시작", "앞", "너비", "부호있음", "큰쪽먼저"]


def compare(suite, image, raw, answer, *, growth=None, rounds=1):
    data = suite.home / "sample.bin"
    expected, _ = check_case(suite.exe, image, data, raw, answer)
    args = command(suite.exe, image, ENTRIES, data)
    status = int(isinstance(answer, tuple))
    plain = call(*args, FLAG, "--require-ok", code=status)
    assert plain.stdout == expected and not plain.stderr
    samples = [[], []]
    saved = digest(image)
    for turn in range(rounds):
        for mode in ((1, 0) if turn % 2 else (0, 1)):
            flags = [FLAG] if mode else []
            if growth:
                flags += ["--gc-growth-bytes", str(growth)]
            p = call(*args, "--usage", "--require-ok", *flags, code=status)
            report = json.loads(p.stdout)
            usage = report.pop("usage")
            assert not p.stderr and not refactor.refactor_fold.difference(json.loads(expected), report)
            assert data.read_bytes() == raw and digest(image) == saved
            assert ("unboxedInputs" in usage) == bool(mode)
            assert usage["instructions"] >= usage.get("unboxedInputs", 0) >= 0
            samples[mode].append(usage)
        assert samples[0][-1]["instructions"] == samples[1][-1]["instructions"]
    for readings in samples:
        assert len({(r["instructions"], r["gcPeakBytes"], r["collections"], r.get("unboxedInputs"))
                    for r in readings}) == 1
    if rounds > 1:
        for name, readings in zip(("기본", "생략"), samples):
            elapsed = [sum(s[k] or 0 for k in ("startTicks", "readTicks", "stepTicks", "finishTicks"))
                       * 1_000_000 / s["ticksPerSecond"] for s in readings]
            print(image.name, name, "단계 시간 합계 μs · 최소 중앙 최대", min(elapsed), median(elapsed), max(elapsed))
    return samples[0][0], samples[1][0]


def media(suite, work, probes, rounds):
    assert any(b" fold-file " in line and FLAG.encode() in line
               for line in call(suite.exe, "--help").stdout.splitlines())
    original = tree(work)
    dest = suite.home / "묶음"
    args = [work / LAND, *GROUP, "--workspace", work, *probes, FLAG]
    preview = json.loads(run(*suite.tool, *args))
    # The adapter keeps the public interface but hands off seven separate
    # arguments, with the last two slots exchanged in the private function.
    forward = json.loads(run(*suite.tool, work / LAND, *FORWARD, "--workspace", work, *probes))
    standard = json.loads(run(*suite.tool, *args[:-1]))
    assert standard["results"] == forward["results"] == preview["results"]
    print("미리보기 · 실행기 호출", standard["compilerCalls"], "→", preview["compilerCalls"])
    suite.edit("옵션 누락", *args[:-1], "--expect", preview["basis"], error="E_STALE")
    suite.edit("명령 증가", *args, "--no-growth", error="E_GROWTH")
    report = json.loads(run(*suite.tool, *args, "--expect", preview["basis"], "--out", dest))
    assert tree(work) == original and tree(dest) == report["after"]
    assert report["compilerCalls"] == preview["compilerCalls"]
    keep = json.loads(run(*suite.tool, *args, *KEEP))
    assert keep["usage"]["after"][WAVE]["samples"][0]["unboxedInputs"] == 0
    assert keep["usage"]["after"][LAND]["samples"][0]["unboxedInputs"] > 0
    for app, cases in ((LAND, maps), (WAVE, audio)):
        image = suite.home / (Path(app).stem + ".obc")
        build(suite.exe, dest / app, image, dest / LIB.name, (dest / app).with_suffix(".lock"))
        old, new = (report["usage"][phase][app] for phase in ("before", "after"))
        adapter = forward["usage"]["after"][app]
        for title, reading in (("원본", old["standard"]), ("개별 전달", adapter), ("묶음", new["standard"])):
            sample = reading["samples"][0]
            print(app, title, "· 파일 크기·명령·관리 메모리", reading["imageBytes"], sample["instructions"],
                  sample["gcPeakBytes"])
        assert old["samples"][0]["unboxedInputs"] == 0
        assert new["imageSha256"] == new["standard"]["imageSha256"] == digest(image)
        raw, answer = max(((r, v) for r, v in cases() if isinstance(v, dict)), key=lambda item: len(item[0]))
        normal, trial = compare(suite, image, raw, answer, rounds=rounds)
        # Include option parsing and the function eligibility table. These
        # counters are separate from the managed heap used by the callbacks.
        memory = []
        for flags in ([], [FLAG]):
            p = call(*command(suite.exe, image, ENTRIES, suite.home / "sample.bin", "--memory-stats"), *flags)
            memory.append(json.loads(p.stderr))
        print(app, "· 준비·실행 예산별 최고치 차이", *(memory[1][k] - memory[0][k]
                                                 for k in ("buildPeakBytes", "runPeakBytes")))
        for result, entry in ((normal, new["standard"]), (trial, new)):
            for k in ("instructions", "gcPeakBytes", "collections", "unboxedInputs"):
                assert result.get(k) == entry["samples"][0].get(k)
        assert trial["gcPeakBytes"] < normal["gcPeakBytes"]
        # A 1023-byte header and 1028 two-byte samples: one value straddles
        # each boundary at offsets 1024, 1536, 2048, 2560 and 3072.
        if app == LAND:
            assert len(raw) == 3079 and trial["unboxedInputs"] == 1028 + 5
        print(app, "· 명령", normal["instructions"], "· 생략", trial["unboxedInputs"],
              "· 관리 메모리", normal["gcPeakBytes"], "→", trial["gcPeakBytes"])
        first, second = compare(suite, image, raw, answer, growth=4096)
        assert first["collections"] and second["collections"]
        assert second["unboxedInputs"] == trial["unboxedInputs"]
        total = bad = 0
        phases = set()
        for data, expected in cases():
            base, opt = compare(suite, image, data, expected)
            if not opt["unboxedInputs"]:
                assert base["gcPeakBytes"] == opt["gcPeakBytes"]
            if isinstance(expected, tuple) and expected[2] not in phases:
                # An invalid file can fail before the last callback runs.
                sample = suite.home / "sample.bin"
                reply = json.loads(run(*command(suite.exe, image, ENTRIES, sample)))
                assert reply["phase"] == expected[2] and reply["root"]["tag"] == "err"
                assert limited(suite.exe, image, sample, 16384, reply)
                phases.add(expected[2])
            total += 1
            bad += isinstance(expected, tuple)
        assert phases == {"step", "finish"}
        print(app, "· 파일", total, "건 중 실패", bad, "· 강제 회수", first["collections"], second["collections"])
        target = command(suite.exe, image, ENTRIES, suite.home / "sample.bin")[1:]
        run(suite.exe, "--run-memory", "1", *target, FLAG, error="E_RESOURCE")
        run(suite.exe, *target, FLAG, FLAG, error="E_ARGUMENT")
    assert tree(work) == original and tree(dest) == report["after"]
    run(*command(suite.exe, LINES, LINE, suite.home / "sample.bin"), FLAG, error="E_ARGUMENT")


def faults(suite, work, probes):
    bad = suite.home / "빈파일.bin"
    bad.write_bytes(b"")
    args = [work / LAND, *GROUP, "--workspace", work, *probes, FLAG, "--fold-case", *ENTRIES, bad]
    before = tree(work)
    for field in ("error", "position", "count", "instructions"):
        class Changed(refactor.Project):
            def run(self, *args):
                raw = super().run(*args)
                if args[0] != "fold-file" or FLAG not in args or Path(args[1]).name != "after.obc":
                    return raw
                reply = json.loads(raw)
                if field in ("error", "position"):
                    if reply["root"]["tag"] != "err":
                        return raw
                    fields = reply["root"]["payload"]["fields"]
                    if field == "error":
                        fields["코드"]["value"] = "E_OTHER"
                    else:
                        fields["위치"]["value"] = str(int(fields["위치"]["value"]) + 1)
                elif field == "count":
                    reply["usage"]["unboxedInputs"] = reply["usage"]["instructions"] + 1
                else:
                    reply["usage"]["instructions"] += 1
                return json.dumps(reply).encode()
        reject(suite, Changed, args, "E_UNBOX")
        assert tree(work) == before


def limited(exe, image, data, size, expected, unbox=False):
    cmd = command(exe, image, ENTRIES, data)
    flags = [FLAG] if unbox else []
    result = subprocess.run([exe, "--run-memory", str(size), "--memory-stats", *cmd[1:], "--usage", *flags],
                            capture_output=True, timeout=90)
    if result.returncode:
        assert result.returncode == 3 and b"E_RESOURCE" in result.stderr and not result.stdout
        return False
    memory = json.loads(result.stderr)
    assert memory["split"] and memory["runLimitBytes"] == size >= memory["runPeakBytes"]
    body = json.loads(result.stdout)
    usage = body.pop("usage")
    finish = usage["finishTicks"]
    assert (finish is not None) == (body["phase"] == "finish")
    assert usage["collectionTicks"] <= usage["startTicks"] + usage["stepTicks"] + (finish or 0), usage
    if usage["collections"] == 1:
        # The only collection releases the returned frames. It belongs to
        # the last phase even if a malformed input prevented finish.
        assert usage["collectionTicks"] <= usage[body["phase"] + "Ticks"], usage
    if body["chunks"] == 1:
        assert usage["maxChunkTicks"] == usage["readTicks"] + usage["stepTicks"], usage
    assert not refactor.refactor_fold.difference(expected, body)
    return True


def sweep(suite, prior):
    # Same two already checked programs. These points probe regressions
    # around callback boundaries, not a distribution of user workloads.
    limits = (8192, 9216, 9728, 9984, 10240, 10496, 10672, 11008, 11128, 11264, 11600, 12040,
              12288, 12416, 12672, 12800, 13184, 13440, 13568, 13824, 13952, 14080, 14336, 16384)
    for app, bound in (("지형", 9216), ("녹음", 11600)):
        image, data = suite.home / f"{app}.obc", suite.home / f"{app}.bin"
        expected = json.loads(run(*command(suite.exe, image, ENTRIES, data)))
        for title, exe, opt in (("이전", prior, False), ("기본", suite.exe, False), ("생략", suite.exe, True)):
            if not exe:
                continue
            passed = [k for k in limits if limited(exe, image, data, k, expected, opt)]
            if title != "이전":
                assert all(k in passed for k in limits if k >= bound), (app, title, passed)
            print(app, title, "· 한도", len(limits), "건 중 완료", len(passed), passed)


def compare_files(suite, work, probes, prior):
    """Count regressions separately. More completions cannot cancel a lost one."""
    separate = suite.home / "개별"
    args = [work / LAND, *FORWARD, "--workspace", work, *probes]
    basis = json.loads(run(*suite.tool, *args))["basis"]
    run(*suite.tool, *args, "--expect", basis, "--out", separate)
    data = suite.home / "비교.bin"
    losses = []
    for app, cases in ((LAND, maps), (WAVE, audio)):
        for folder in (work, separate, suite.home / "묶음"):
            target = suite.home / f"비교-{Path(app).stem}-{folder.name}.obc"
            image = build(suite.exe, folder / app, target, folder / LIB.name,
                          (folder / app).with_suffix(".lock"))
            kept = gained = lost = neither = 0
            for index, (raw, answer) in enumerate(cases()):
                # Check both the normal result and structured file errors
                # against the independent file-format oracle before limiting.
                expected = json.loads(check_case(prior, image, data, raw, answer)[0])
                for kib in (8, 10, 12, 16):
                    old = limited(prior, image, data, kib * 1024, expected)
                    new = limited(suite.exe, image, data, kib * 1024, expected)
                    if old and not new:
                        losses.append((app, folder.name, index, kib))
                        lost += 1
                    elif old:
                        kept += 1
                    elif new:
                        gained += 1
                    else:
                        neither += 1
            print(app, folder.name, "· 유지·추가·퇴행·둘 다 한도 초과", kept, gained, lost, neither)
    assert not losses, losses


def budgets(suite, work, probes):
    # Compare with actual executions at the chosen limit, never with a peak
    # from an unconstrained run. A different limit may change GC timing.
    data = suite.home / "지형.bin"
    source = work / LAND
    args = [source, *GROUP, "--lock", source.with_suffix(".lock"), "--library", work / LIB.name,
            "--fold-case", *ENTRIES, data, "--usage"]
    original = build(suite.exe, source, suite.home / "원본.obc", work / LIB.name, source.with_suffix(".lock"))
    candidate = suite.home / "지형.obc"
    before = tree(work)
    raw, answer = max(((r, v) for r, v in maps() if isinstance(v, dict)), key=lambda item: len(item[0]))
    assert data.read_bytes() == raw
    expected = json.loads(check_case(suite.exe, original, data, raw, answer)[0])
    for kib in (7, 8, 10, 12, 16):
        size = f"{kib}KiB"
        results = [[limited(suite.exe, image, data, kib*1024, expected, opt) for opt in (False, True)]
                   for image in (original, candidate)]
        print("지형 실행 한도", size, "· 원본·변경본 각각 기본·생략 성공", *results)
        for count in (1, 2):
            check = [*args, "--run-memory", size, *([FLAG] if count == 2 else [])]
            failed = next((name for name, values in zip(("변경 전", "변경 후"), results)
                           if not all(values[:count])), None)
            if failed:
                reject(suite, refactor.Project, check, "E_RESOURCE", "지형.omni", failed, size)
            else:
                report = json.loads(run(*suite.tool, *check))
                assert report["runMemory"] == size
        # 8 KiB now fits the original. An unboxed candidate alone must
        # never authorize a change that fails with ordinary input storage.
        if kib == 7:
            assert not any(map(any, results))
        elif kib == 8:
            assert results == [[True, True], [False, True]]
        else:
            assert all(map(all, results))
        assert data.read_bytes() == raw and tree(work) == before
    suite.edit("예산 변경", *args, FLAG, "--run-memory", "32KiB", "--expect", report["basis"], error="E_STALE")
    suite.edit("예산 중복", *args, "--run-memory", "1", "--run-memory", "16KiB", error="E_CASE")
    suite.edit("예산 범위", *args, "--run-memory", "2GiB", error="E_ARGUMENT")
    linked = [source, *GROUP, "--workspace", work, *probes, *KEEP, FLAG, "--run-memory"]
    reject(suite, refactor.Project, [*linked, "9KiB"], "E_CONSUMER", WAVE, "변경 전", "E_RESOURCE")
    for size in ("10KiB", "12KiB"):
        together = json.loads(run(*suite.tool, *linked, size))
        assert together["runMemory"] == size and WAVE in together["keptImages"]
    assert tree(work) == before
    edit = [SOURCE, *TYPED, "--case", *WORLD, FLAG]
    suite.edit("일반 실행 예산", *edit, "--run-memory", "1", error="E_RESOURCE")
    _, saved = suite.edit("두 단계 실행 예산", *edit, "--run-memory", "2MiB")
    assert saved["runMemory"] == "2MiB" and len(saved["steps"]) == 2


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--prior-exe", type=Path, help="이전 실행기의 같은 파일·한도 결과도 함께 측정")
    parser.add_argument("--compare-files", action="store_true", help="두 실행기로 전체 파일과 세 전달 방식을 네 한도에서 대조")
    parser.add_argument("--rounds", type=int, default=1)
    options = parser.parse_args()
    if options.rounds < 1:
        parser.error("--rounds must be positive")
    if options.compare_files and not options.prior_exe:
        parser.error("--compare-files requires --prior-exe")
    with TemporaryDirectory(prefix="옴니스 입력 비교 ") as tmp:
        checks = Suite(Path(tmp), options.exe.resolve())
        folder, cases = fixture(checks.home)
        media(checks, folder, cases, options.rounds)
        sweep(checks, options.prior_exe)
        if options.compare_files:
            compare_files(checks, folder, cases, options.prior_exe.resolve())
        faults(checks, folder, cases)
        budgets(checks, folder, cases)
        print("파일 입력 묶음 · 기본·생략 대조, 보존 판본, 오류·위치·명령 수·생략 횟수 변조 거절")
