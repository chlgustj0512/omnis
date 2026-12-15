"""Compare measured and ordinary executions, including failures and multi-step edits."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import DATA, ROOT, Suite, digest, run
from refactor import COUNTERS, Refusal, compare_usage


SOURCE = DATA/"09-주기계산.omni"
INLINE = ["inline", "증폭", "소리블록", "--then", "inline", "이동후", "위치합"]
TYPED = ["value", "증폭", "배율=이득", "--then", "value", "이동후", "속도=빠르기"]
WAVE = [0, -32768, 32767, 512, 0, 1, -1, -8] * 8
AUDIO = ["소리블록", json.dumps(WAVE, separators=(",", ":")), "2"]
WORLD = ["위치합", "1000", "2"]


def command(cases):
    return [word for fn, *args in cases for word in
            ("--case", fn, *(part for v in args for part in ("--arg", v)))]


def expected(results):
    assert json.loads(results[0]["value"]) == [x*2 for x in WAVE]
    assert int(results[1]["value"]) == sum(i+(i-5)*2 for i in range(1000))


def native(t):
    path = t.home/"원본.obc"
    run(t.exe, "build", SOURCE, path)
    base = [t.exe, "run-many", path, "--expect", digest(path)]
    args = command([AUDIO, WORLD, AUDIO])
    plain = json.loads(run(*base, *args))
    measured = json.loads(run(*base, "--usage", *args))
    usage = measured.pop("usage")
    assert plain == measured and usage["ticksPerSecond"] > 0
    expected(plain["results"])
    first, world, last = usage["samples"]
    assert 0 < first["instructions"] < world["instructions"]
    assert all(first[k] == last[k] for k in COUNTERS)
    assert all(row["ticks"] >= 0 for row in usage["samples"])
    # No partial output if a later case fails. The old digest check still applies.
    run(*base, "--usage", *args, "--case", "증폭", error="E_ENTRY")
    run(*base[:-1], "0"*64, "--usage", *args, error="E_EXPECT")
    run(*base, "--usage", "--usage", *args, error="E_ARGUMENT")
    run(*base, "--usage", error="E_ARGUMENT")
    many = command([WORLD]*128)
    samples = json.loads(run(*base, "--usage", *many))["usage"]["samples"]
    assert len(samples) == 128 and all(s["instructions"] == world["instructions"] for s in samples)
    run(*base, "--usage", *many, "--case", "주함수", error="E_COUNT")
    # The aggregate dispatch limit must not be reset to count each row.
    run(*base, "--usage", *command([["위치합", "32000", "2"]]*10), error="E_RESOURCE")


def edits(t):
    cases = ["--case", *AUDIO, "--case", *WORLD]
    plain = json.loads(run(*t.tool, SOURCE, *INLINE, *cases))
    assert "usage" not in plain
    checked = [SOURCE, *INLINE, *cases, "--no-growth"]
    preview = json.loads(run(*t.tool, *checked))
    _, report = t.edit("두 계산", *checked, "--expect", preview["basis"])
    assert report["results"] == plain["results"]
    expected(report["results"])
    assert report["steps"][0]["usage"]["after"] == report["steps"][1]["usage"]["before"]
    assert report["usage"]["before"] == report["steps"][0]["usage"]["before"]
    assert report["usage"]["after"] == report["steps"][1]["usage"]["after"]
    before, after = [report["usage"][side][SOURCE.name]["samples"] for side in ("before", "after")]
    assert all(x["instructions"] > y["instructions"] for x, y in zip(before, after))
    t.edit("기준 누락", SOURCE, *INLINE, *cases, "--expect", preview["basis"], error="E_STALE")
    t.edit("명령 증가", SOURCE, *TYPED, *cases, "--no-growth", error="E_GROWTH")
    # The first case is unchanged, the second uses fewer instructions but more memory.
    t.edit("메모리 증가", DATA/"07-합치기.omni", "inline", "할인액", "주문", "합계",
           "--case", "할인액", 2, 3, "--case", "주함수", "--no-growth", error="관리 메모리")
    stress = [SOURCE, "value", "이동후", "속도=빠르기", "--case", "위치합", 32000, 2,
              "--case", "위치합", 1, 2, "--usage"]
    report = json.loads(run(*t.tool, *stress))
    big, small = report["usage"]["after"][SOURCE.name]["samples"]
    assert big["collections"] > small["collections"] == 0
    assert big["gcPeakBytes"] > small["gcPeakBytes"] > 0
    assert int(report["results"][0]["value"]) == sum(i+(i-5)*2 for i in range(32000))
    # Independent of scheduler noise, and never hide growth in a different app.
    mock = deepcopy(report)
    mock["usage"]["after"] = deepcopy(mock["usage"]["before"])
    mock["consumers"]["연결"] = mock["results"]
    for side in mock["usage"].values():
        side["연결"] = deepcopy(side[SOURCE.name])
    row = mock["usage"]["after"]["연결"]["samples"][1]
    row["ticks"] += 10**9
    compare_usage(mock, strict=True)
    row["collections"] += 1
    try:
        compare_usage(mock, strict=True)
    except Refusal as exc:
        assert "E_GROWTH 연결 예시 2" in str(exc) and "회수 횟수" in str(exc)
    else:
        raise AssertionError("growth in another app was ignored")


if __name__ == "__main__":
    if not __debug__:
        raise ValueError("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, default=ROOT/"build/first/omnis.exe")
    with TemporaryDirectory(prefix="사용량 ") as folder:
        suite = Suite(Path(folder), parser.parse_args().exe.absolute())
        native(suite)
        edits(suite)
        print("실행 비용 비교 통과 · 128개 예시, 명령 예산, 회수 전후, 두 단계 변경과 연결 앱 증가 차단")
