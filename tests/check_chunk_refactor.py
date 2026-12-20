"""Exercise file chunk pressure without turning execution cost into program identity."""
import argparse
from contextlib import ExitStack
from copy import deepcopy
import json
from pathlib import Path
import struct
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from check_binary_stream import APPS, LIB, LOCK, fmt, pcm, riff
from check_common_semantics import DISK, FILE, ICOUNT, TARGET, TRACE, device, guest, ok, options, pack, pack_disk
from check_fold_refactor import reject
from check_refactor import Refusal, Suite, digest, refactor, run
from check_task_file_refactor import BUDGET, QUANTA
from check_virt_file import ERROR, match, some, with_reader
from check_workspace import tree
from refactor_fold import Pinned
import refactor_tasks
from source_fixture import pin
from test_chunk_budget import cancel_parked_reader, counting_stream, retained
from test_file_chunks import EXAMPLE, checksum, inputs
from test_file_sites import forms


SINGLE = 4144  # One full 4096-byte chunk plus the Windows x64 allocation header.


def execute(exe, image, data, limits, entry="main"):
    with ExitStack() as stack:
        file = Pinned.open(data, stack)
        opts = SimpleNamespace(task_files={"src": file}, channel_bytes=BUDGET,
                               task_quantum=QUANTA, usage=True, chunk_bytes=limits)

        def invoke(*args):
            return run(exe, *args).encode()

        result, cost = refactor_tasks.execute(invoke, image, [(entry, ["file:src"])], opts, False)
        assert [(r["chunkBytes"], r["quantum"]) for r in result] == [(n, q) for n in limits for q in QUANTA]
        for row, sample in zip(result, cost["samples"], strict=True):
            assert sample["chunkPeakBytes"] <= row["chunkBytes"]
            assert row["tasks"]["files"]["chunks"]["limitBytes"] == row["chunkBytes"]
        return result


def pressure(suite, previous):
    home, exe = suite.home, suite.exe
    data = home / "pressure.bin"
    payload = inputs(8193)
    data.write_bytes(payload)
    stream = EXAMPLE.read_text(encoding="utf8")
    expected = f"성공(성공({checksum(payload)}))"
    cases = [
        ("hold", retained(4096, True), SINGLE, "성공(실패(실행실패(조각예산부족)))", 1, 1, 0, 1),
        ("release", retained(4096, False), SINGLE, "성공(성공(4096))", 0, 0, 0, 0),
        ("end", retained(8193, True), SINGLE, "성공(성공(8192))", 1, 1, 0, 0),
        ("stop", cancel_parked_reader(), SINGLE, "성공(성공(4096))", 1, 0, 1, 0),
        ("one", stream, SINGLE, expected, 3, 3, 0, 0),
        ("two", stream, SINGLE * 2, expected, 0, 0, 0, 0),
    ]
    for name, source, limit, value, parks, retries, cancelled, refused in cases:
        _, doc, image = forms(exe, home, name, source)
        entry = "주함수" if source == stream else "main"
        if previous:
            prior = home / f"prior-{name}.obc"
            run(previous, "build", doc, prior)
            assert prior.read_bytes() == image.read_bytes()
        for row in execute(exe, image, data, [limit], entry):
            assert row["value"] == value
            files = row["tasks"]["files"]
            assert files["chunks"] == dict(limitBytes=limit, parks=parks, retries=retries,
                                           cancelledWhileParked=cancelled, refusals=refused)
            if cancelled:
                assert files["reads"] == 2 and row["tasks"]["outcomes"]["cancelled"] == 1
            if previous:
                flags = [image, entry, "--task-quantum", row["quantum"], "--read-file", data,
                         "--chunk-bytes", limit]
                assert run(previous, "run", *flags) == value
                assert run(previous, "trace-tasks", *flags) == run(exe, "trace-tasks", *flags)
        if previous:
            # trace-files has a fixed quantum. Check it once per program.
            args = ["trace-files", image, "--effects", entry, "--read-file", data, "--chunk-bytes", limit]
            assert run(previous, *args) == run(exe, *args)
    if previous:
        print("이전판 대조 · 명령 파일 6개, 실행 12건, 작업 이력 12건, 파일 이력 6건 일치")
    return data


def bounded(suite, data):
    """A parked read must retry with the same limit, even at EOF."""
    home, exe = suite.home, suite.exe
    source = retained("8193,1", True).replace("file.read_chunk(r,0)", "file.read_chunk(r,0,3)")
    source = source.replace("1-7 return ok(len0(v:first)+len0(v:alias)+",
                            "1-7 const total value:(len0(v:first)+len0(v:alias))\n1-8 return ok(total+")
    src, _, image = forms(exe, home, "small-bound", source)
    for row in execute(exe, image, data, [51, 100]):
        assert row["value"] == "성공(성공(6))"
        state = row["tasks"]["files"]["chunks"]
        assert state["parks"] == state["retries"] == (row["chunkBytes"] == 51)
    raw = run(exe, "audit-tasks", image, "--review-files", "main", "--read-file", data, "--chunk-bytes", 51)
    rows = list(map(json.loads, raw.splitlines()))
    first, park, again = [i for i, r in enumerate(rows) if r["event"] == "file-read"]
    assert [rows[i]["maximum"] for i in (first, park, again)] == ["3", "1", "1"]
    assert [rows[i]["state"] for i in (first, park, again)] == ["data", "park", "end"]
    with ExitStack() as stack:
        pin0 = Pinned.open(data, stack)
        for index, value in [(first, "2"), (first, "0"), (park, "2"), (again, "-0"), (again, 1),
                             (again, "3"), (again, "01"), (again, None)]:
            amended = deepcopy(rows)
            if value is None:
                del amended[index]["maximum"]
            else:
                amended[index]["maximum"] = value
            try:
                refactor_tasks.review(b"\n".join(json.dumps(r).encode() for r in amended), digest(image),
                                      "main", ["file:src"], 32, BUDGET, False, pins={1: pin0}, chunk_bytes=51)
            except Refusal as err:
                assert "E_TASK_RESULT" in str(err)
            else:
                raise AssertionError((index, value))
    for j, n in enumerate([0, -1, 2**80]):
        _, _, test = forms(exe, home, f"review-limit{j}", retained(f"8193,{n}", True))
        for row in execute(exe, test, data, [SINGLE]):
            assert row["value"] == ("성공(실패(실행실패(조각길이범위밖)))" if n <= 0 else "성공(성공(8192))")

    # Changing a physical bound at EOF preserves the answer, bytes, failure,
    # site and lifetime. Review must still detect the change of intent.
    original = src.read_bytes()
    args = [src, "extract", "body", "total", "sumBound", "--task-case", "main", "file:abc",
            "--task-file", "abc", data, "--chunk-bytes", 51]

    class ChangedBound(refactor.Project):
        def build(self, directory, image, app, lock):
            if directory == self.after:
                path = directory / app
                candidate = path.read_bytes()
                changed = candidate.replace(b"8193,1", b"8193,2")
                assert changed != candidate
                path.write_bytes(changed)
            super().build(directory, image, app, lock)

    suite.edit("bounded-extract", *args)
    reject(suite, ChangedBound, args, "E_TASK_CHANGE", "요청한 최대 길이")
    assert src.read_bytes() == original
    print("최대 길이 · 재시도·고갈·큰 수, 변조 8건과 같은 파일 끝에서 요청량만 달라진 편집 거절")


def repeat_trace(suite, data, rounds):
    """Keep the command, budget and input fixed across fresh processes."""
    exe = suite.exe
    _, _, image = forms(exe, suite.home, "repeat", EXAMPLE.read_text(encoding="utf8"))
    expected = f"성공(성공({checksum(data.read_bytes())}))"
    for mode in ("--review-files", "--usage-files"):
        mismatch = 0
        for _ in range(rounds):
            for q in QUANTA:
                args = ["주함수", "--task-quantum", q, "--channel-bytes", BUDGET, "--chunk-bytes", SINGLE,
                        "--read-file", data]
                output = run(exe, "audit-tasks", image, mode, *args)
                mismatch += json.loads(output.splitlines()[-1])["value"] != expected
        print(f"{mode} · {rounds * len(QUANTA)}건 중 최종값 불일치 {mismatch}건")
        assert not mismatch, mode


def trace_strings(suite, data):
    # Channel review prints the type before and after collecting old chunks.
    # The final result must survive both inline and grown JSON output buffers.
    exe, home = suite.exe, suite.home
    stream = EXAMPLE.read_text(encoding="utf8")
    for length in (1, 140):
        word = "기" * length
        source = stream[:stream.index("5-2 출력")] + f"""5-2 출력 결과<글자,작업.시작실패>
5-3 상수 작업표 값:전파(작업.구역(전달(원본:원본)))
5-4 대조 값:작업.기다림(작업표)
5-4-1 경우 패턴:실패(사유)
5-4-1-1 반환 성공("실행 실패")
5-4-2 경우 패턴:성공(검사값)
5-4-2-1 반환 성공("{word}")
"""
        _, _, image = forms(exe, home, f"text-{length}", source)
        for q in QUANTA:
            args = ["주함수", "--task-quantum", q, "--channel-bytes", BUDGET, "--chunk-bytes", SINGLE,
                    "--read-file", data]
            expected = run(exe, "run", image, *args)
            summary = json.loads(run(exe, "audit-tasks", image, "--usage-files", *args))
            assert summary["usage"]["collections"] > 0 and summary["value"] == expected
            assert word in expected
            for _ in range(3):
                rows = list(map(json.loads, run(exe, "audit-tasks", image, "--review-files", *args).splitlines()))
                assert rows[-1]["value"] == expected
                for tag in ("sent", "received"):
                    assert [r[tag]["type"] for r in rows if tag in r] == ["파일봉투"] * 4


def tamper(suite, data):
    # Change one fact at a time, including a forged retry in another
    # worker and a claimed allocation in a full pool.
    image = suite.home / "hold.obc"
    raw = run(suite.exe, "audit-tasks", image, "--review-files", "main", "--read-file", data,
              "--chunk-bytes", SINGLE)
    rows = list(map(json.loads, raw.splitlines()))
    attempts = [i for i, r in enumerate(rows) if r["event"] == "file-read"]
    first, park, retry = attempts
    assert [rows[i]["state"] for i in attempts] == ["data", "park", "error"]
    changes = [(0, "chunkLimitBytes", SINGLE + 1), (0, "chunkHeaderBytes", 47),
               (0, "chunkMaxBytes", 8192), (0, "review", "omnis-task-files/1"),
               (first, "heldBytes", 1), (first, "reservedBytes", SINGLE - 1), (first, "retry", True),
               (park, "reservedBytes", 1), (park, "heldBytes", 0), (park, "state", "end"),
               (retry, "offset", 5000), (retry, "retry", False), (retry, "actor", 0),
               (retry, "code", "offset_range"), (-1, "chunkParks", True), (-1, "chunkPeakBytes", 0),
               (-1, "chunkRefusals", 0), (-1, "chunkLimitBytes", 0)]
    with ExitStack() as stack:
        pin0 = Pinned.open(data, stack)

        def verify(events, budget):
            body = b"\n".join(json.dumps(r).encode() for r in events)
            refactor_tasks.review(body, digest(image), "main", ["file:src"], 32, BUDGET,
                                  False, pins={1: pin0}, chunk_bytes=budget)

        verify(rows, SINGLE)
        for i, name, value in changes:
            amended = deepcopy(rows)
            amended[i][name] = value
            try:
                verify(amended, SINGLE)
            except Refusal as err:
                assert "E_TASK_RESULT" in str(err)
            else:
                raise AssertionError((i, name, value))
    return len(changes)


def edit_cases(suite, data):
    home, exe = suite.home, suite.exe
    src = home / "kept.omni"
    source = retained(8193, True).replace("1-7 return ok(len0(v:first)+len0(v:alias)+",
                                         "1-7 const total value:(len0(v:first)+len0(v:alias))\n1-8 return ok(total+")
    raw = pin(source, "hold", 0, True).encode()
    src.write_bytes(raw)
    base = [src, "extract", "body", "total", "summed", "--task-case", "main", "file:abc"]
    case = [*base, "--task-file", "abc", data]
    args = [*case, "--chunk-bytes", SINGLE, "--usage"]
    _, report = suite.edit("retained-copy", *args)
    assert all(r["tasks"]["files"]["chunks"]["retries"] == 1 for r in report["results"])
    _, limited = suite.edit("retained-limited", *args, "--run-memory", "32KiB")
    assert len(limited["results"]) == 4
    for result, sample in zip(limited["results"], limited["usage"]["after"][src.name]["samples"], strict=True):
        assert result["tasks"]["files"]["chunks"]["retries"] == 1
        assert sample["chunkPeakBytes"] == result["chunkBytes"] == SINGLE
        if "runLimitBytes" in result:
            assert SINGLE < sample["runPeakBytes"] <= result["runLimitBytes"] == 32768
    # A change to the chunk peak alone must trigger --no-growth. Use
    # equal instruction / heap / collection counts to isolate this check.
    tested = deepcopy(report)
    usage = tested["usage"]
    usage["before"] = deepcopy(usage["after"])
    measure = usage["before"][src.name]["samples"][0]
    assert measure["chunkPeakBytes"] == SINGLE
    measure["chunkPeakBytes"] -= 1
    try:
        refactor.compare_usage(tested, strict=True)
    except Refusal as err:
        assert "E_GROWTH" in str(err) and "조각 보관" in str(err)
    else:
        raise AssertionError("chunk peak growth accepted")
    suite.edit("stale", *case, "--chunk-bytes", SINGLE * 2, "--usage", "--expect", report["basis"],
               error="E_STALE")
    suite.edit("missing-file", *base, "--chunk-bytes", 0, error="E_CASE")
    for n in (-1, 134217729):
        suite.edit("invalid-" + str(n), *case, "--chunk-bytes", n, error="E_CASE")
    # Both versions read exactly the same bytes and eventually encounter
    # EOF at 8193. Only one keeps the first chunk alive across the request.
    wrong = raw.replace(b"(len0(v:first)+len0(v:alias))", b"8192")
    other = home / "discarded.omni"
    other.write_bytes(wrong)
    for path in (src, other):
        for q in QUANTA:
            assert run(exe, "run", path, "main", "--read-file", data, "--chunk-bytes", SINGLE,
                       "--task-quantum", q) == "성공(성공(8192))"

    class ChangedWait(refactor.Project):
        def build(self, directory, image, app, lock):
            if directory == self.after:
                (directory / app).write_bytes(wrong)
            super().build(directory, image, app, lock)

    reject(suite, ChangedWait, args, "E_TASK_CHANGE", "4144", "처리 상태")

    class ChangedOutput(refactor.Project):
        def run(self, *command):
            result = super().run(*command)
            if command[0] == "audit-tasks" and "--review-files" in command:
                with result as stream:
                    rows = [line.rstrip(b"\r\n") for line in stream]
                final = json.loads(rows[-1])
                final["value"] += "!"
                rows[-1] = json.dumps(final).encode()
                return b"\n".join(rows) + b"\n"
            return result

    reject(suite, ChangedOutput, args, "E_TASK_RESULT")
    assert src.read_bytes() == raw


# Reuse the real parsers. Drive them with the actual number of bytes
# consumed instead of assuming every chunk fills a fixed block.
DRIVER = """10 함수 파일처리
10-1 입력 원본 종류:파일.읽기권한
10-2 출력 결과<{name},바이트::문제>
10-3 변수 현재 종류:진행 값:시작()
10-4 대조 값:파일.읽기열기(원본)
10-4-1 경우 패턴:실패(사유)
10-4-1-1 반환 실패(바이트::문제(코드:파일.오류코드(사유),위치:0,사유:"열기"))
10-4-2 경우 패턴:성공(읽기표)
10-4-2-1 변수 계속읽기 종류:판정 값:참
10-4-2-2 반복 방식:동안 조건값:계속읽기
10-4-2-2-1 대조 값:파일.조각읽기(읽기표,현재.바이트수)
10-4-2-2-1-1 경우 패턴:실패(원인)
10-4-2-2-1-1-1 반환 실패(바이트::문제(코드:파일.오류코드(원인),위치:현재.바이트수,사유:"읽기"))
10-4-2-2-1-2 경우 패턴:성공(다음)
10-4-2-2-1-2-1 대조 값:다음
10-4-2-2-1-2-1-1 경우 패턴:없음
10-4-2-2-1-2-1-1-1 바꾸기 대상:계속읽기 값:거짓
10-4-2-2-1-2-1-2 경우 패턴:있음(조각)
10-4-2-2-1-2-1-2-1 바꾸기 대상:현재 값:전파(누적(이전:현재,조각:조각))
10-5 반환 완료(최종:현재)

11 함수 주함수
11-1 입력 원본 종류:파일.읽기권한
11-2 출력 결과<결과<{name},작업사유<바이트::문제>>,작업.시작실패>
11-3 상수 작업표 값:전파(작업.구역(파일처리(원본:원본)))
11-4 반환 성공(작업.기다림(작업표))
"""


def media(suite):
    home = suite.home
    apps = home / "clients"
    apps.mkdir()
    (apps / LIB.name).write_bytes(LIB.read_bytes())
    samples = [
        ("녹음", riff(fmt(16, 1), pcm(struct.pack("<hhh", 1, -2, 32767))),
         "녹음(통로: 1, 초당: 48000, 비트: 16, 프레임수: 3, 시간초: 1/16000, 최대진폭: 있음(32767/32768))",
         "E_WAV_SHORT"),
        ("지형", b"P5 3 1 65535 " + struct.pack(">HHH", 1, 0, 65535),
         "지형(가로: 3, 세로: 1, 상한: 65535, 최저: 0, 최고: 65535, 평균: 65536/3)", "E_MAP_SHORT"),
    ]
    flags = ["--workspace", apps, "--usage"]
    limits = [0, 48, 49, 50, 51, SINGLE]
    for limit in [*limits, 49]:
        flags.extend(["--chunk-bytes", limit])
    for name, payload, _, _ in samples:
        src = apps / (name + ".omni")
        code = (APPS / src.name).read_text(encoding="utf8") + "\n" + DRIVER.format(name=name)
        src.write_bytes(pin(code, name, 0, True).encode())
        src.with_suffix(".lock").write_bytes(LOCK.read_bytes())
        for label, raw in [(name, payload), (name + "끝", payload[:-1])]:
            path = home / label
            path.write_bytes(raw)
            flags.extend(["--task-file", label, path])
            flags.extend(["--task-case"] if name == "녹음" else ["--app-task-case", src.name])
            flags.extend(["주함수", "file:" + label])
    before = tree(apps)
    _, report = suite.edit("reworked", apps / "녹음.omni", "extract", "바이트::정수읽기",
                           "앞길이", "이전길이", *flags)
    assert set(report["changed"]) == {"녹음.lock", "지형.lock", LIB.name}
    assert tree(apps) == before
    checked = 0
    for name, payload, full, error in samples:
        app = name + ".omni"
        results = report["results"] if name == "녹음" else report["consumers"][app]
        usage = report["usage"]["after"][app]["samples"]
        assert len(results) == len(limits) * 2 * len(QUANTA)
        for row, sample in zip(results, usage, strict=True):
            limit = row["chunkBytes"]
            size = len(payload) - int(row["args"][0].endswith("끝"))
            trace = row["tasks"]["files"]
            pressure = trace["chunks"]
            assert pressure == dict(limitBytes=limit, parks=0, retries=0, cancelledWhileParked=0,
                                    refusals=int(limit <= 48))
            if limit <= 48:
                assert '코드: "chunk_budget", 위치: 0' in row["value"]
                assert trace["reads"] == 1 and sample["chunkPeakBytes"] == 0
            else:
                capacity = limit - 48
                assert trace["reads"] == (size + capacity - 1) // capacity + 1
                assert sample["chunkPeakBytes"] == limit
                if size == len(payload):
                    assert row["value"] == f"성공(성공({full}))"
                else:
                    assert f'코드: "{error}", 위치: {size},' in row["value"]
            checked += 1
    return checked


def targets(suite, qemu, fault):
    # The virtual device reads an immutable window. Compare the common
    # 4096-byte contract only. A Windows-specific pool is a separate test.
    exe, home = suite.exe, suite.home
    length = some("v", "return ok(file.chunk_length(c))", "c")
    source = with_reader([match("file.read_chunk(r,0)", ERROR, [length])])
    _, doc, obc = forms(exe, home, "extent", source)
    images = {}
    if qemu:
        for target in (FILE, DISK):
            image = home / (target + ".elf")
            run(exe, "build", doc, image, TARGET, target, "main", TRACE)
            images[target] = image
    data = home / "bytes"
    boots = 0
    for n in (0, 1, 4095, 4096, 4097):
        data.write_bytes(inputs(n))
        full = min(n, 4096) if n else -10
        assert run(exe, "run", obc, "--read-file", data) == f"성공(성공({full}))"
        for row in execute(exe, obc, data, [0, 48, 49, SINGLE]):
            limit = row["chunkBytes"]
            if n and limit <= 48:
                assert row["value"] == '성공(실패(실행실패("chunk_budget")))'
            else:
                value = min(n, limit - 48) if n else -10
                assert row["value"] == f"성공(성공({value}))"
        if qemu:
            memory, disk = home / f"in-{n}.bin", home / f"disk-{n}.raw"
            assert pack(data, memory) == pack_disk(data, disk) == n
            for target, image in images.items():
                flags = options(memory) if target == FILE else (*ICOUNT, *device(disk.name))
                observed, _ = guest(qemu, image, flags)
                assert observed == ok(8, full), (target, n, observed)
                boots += 1
    if fault:
        data.write_bytes(b"ab")
        for row in execute(fault, obc, data, [0, SINGLE]):
            assert row["value"] == '성공(실패(실행실패("read_failed")))'
            assert row["tasks"]["files"]["chunks"]["refusals"] == 0
    return boots


def scale(suite):
    """Optional large stream comparison. Distinguish observer exhaustion
    from an application that cannot finish the same input."""
    exe, home = suite.exe, suite.home
    source = counting_stream(EXAMPLE.read_text(encoding="utf8"))
    src, _, image = forms(exe, home, "large", source)
    data = home / "large.bin"
    size = 16 * 1024 * 1024 + 7
    with data.open("wb") as stream:
        block = bytes(range(256)) * 4096
        for _ in range(16):
            stream.write(block)
        stream.write(b"trailer")
    wanted = f"성공(성공({size}))"
    for row in execute(exe, image, data, [SINGLE, SINGLE * 2], "주함수"):
        assert row["value"] == wanted and row["tasks"]["files"]["reads"] == 4098
    smaller = 1072
    for q in QUANTA:
        assert run(exe, "run", image, "주함수", "--task-quantum", q, "--read-file", data,
                   "--chunk-bytes", smaller) == wanted
    before = digest(src)
    args = [src, "extract", "보내기작업", "위치", "처음위치", "--task-case", "주함수", "file:원본",
            "--task-file", "원본", data, "--chunk-bytes", smaller]
    target = home / "large-copy"
    result = subprocess.run([*suite.tool, *map(str, args), "--out", target],
                            capture_output=True, timeout=180)
    assert digest(src) == before and result.returncode == 0 and not result.stderr, result.stderr
    rows = json.loads(result.stdout)["results"]
    assert target.is_dir() and [r["quantum"] for r in rows] == QUANTA
    for r in rows:
        assert r["value"] == wanted and r["tasks"]["files"]["reads"] == 16386
        assert r["tasks"]["sent"] == r["tasks"]["delivered"] == 16386
        assert run(exe, "run", target / src.name, "주함수", "--task-quantum", r["quantum"],
                   "--read-file", data, "--chunk-bytes", smaller) == wanted
    print(f"큰 파일 {size}바이트 · 조각 예산 4144·8288바이트 검증, 1072바이트로 읽기·송수신 각 16386회, 사본 재실행 일치")


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--fault-exe", type=Path)
    cli.add_argument("--qemu", type=Path)
    cli.add_argument("--scale", action="store_true", help="16MiB를 넘는 파일에서 실행과 기록 한도를 분리해 검사")
    cli.add_argument("--repeat", type=int, default=0, help="차례 길이별로 실행기를 다시 시작해 최종 출력 대조")
    args = cli.parse_args()
    if args.repeat < 0:
        cli.error("--repeat은 0 이상이어야 합니다.")
    with TemporaryDirectory() as directory:
        suite = Suite(Path(directory), args.exe.resolve(strict=True))
        data = pressure(suite, args.previous)
        if args.repeat:
            repeat_trace(suite, data, args.repeat)
        bounded(suite, data)
        trace_strings(suite, data)
        changes = tamper(suite, data)
        edit_cases(suite, data)
        checked = media(suite)
        if args.scale:
            scale(suite)
        boots = targets(suite, args.qemu and args.qemu.resolve(strict=True), args.fault_exe)
    print(f"조각 보관 · 대기·재시도·취소·고갈 구분, 같은 결과의 대기 변경 거절, 변조 {changes}건 거절, "
          f"녹음·지형 편집 전후 {checked}쌍, "
          + ("읽기 오류 주입 확인, " if args.fault_exe else "")
          + (f"기기 부팅 {boots}건" if args.qemu else "기기 미검증"))


if __name__ == "__main__":
    main()
