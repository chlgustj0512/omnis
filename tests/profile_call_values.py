"""Paired Windows process measurements, including start-up and JSON output."""
from argparse import ArgumentParser
from collections import defaultdict
import json
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory

from check_refactor import ROOT, digest
from check_virt import TARGET
from check_virt_tasks import request
from windows_memory import measure


def cases():
    yield "threeTasks", (ROOT / "examples/rv64/호출경계.omni").read_bytes(), request(["첫번째", "두번째", "주함수"])
    code = """1 함수 한칸
1-1 입력 x 종류:정수
1-2 출력 정수
1-3 반환 x + 1
2 함수 주함수
2-1 출력 정수
2-2 변수 합 종류:정수 값:0
"""
    code += "".join(f"2-{j+3} 바꾸기 대상:합 값:한칸(합)\n" for j in range(192))
    yield "repeat", (code + "2-195 반환 합\n").encode(), []


def paired(home, tools, program, flags, count, *, byte_cases=False, truth=False, fixed=False):
    path = home / "sample.omni"
    path.write_bytes(program)
    args = ["check-target", path.name, TARGET, *flags, "--json"]
    samples = {k: defaultdict(list) for k in tools}
    reports = {}
    for j in range(count+1):
        for label in (list(tools) if j % 2 else reversed(tools)):
            rc, out, err, stats = measure(home, tools[label], args)
            assert rc == 0 and not err, (rc, err, out[:500])
            report = json.loads(out)
            assert reports.setdefault(label, report) == report
            if j:
                for k in ("ms", "peakWorkingSet", "peakCommit"):
                    samples[label][k].append(stats[k])
                samples[label]["responseBytes"].append(len(out))
    before, after = reports["before"], reports["after"]
    medians = {k: {key: median(v) for key, v in group.items()} for k, group in samples.items()}
    if truth or fixed:
        old, new = before.pop("valueChecks"), after.pop("valueChecks")
        assert before == after
        if fixed:
            assert old["incompleteTasks"] == [3, 4] and new["incompleteTasks"] == []
            assert old["failures"] == new["failures"] and not new["partial"]
            assert [r["kind"] for r in new["outcomes"]] == ["fault", "value", "error", "ok"]
        else:
            assert not old["failures"]
            assert old["incompleteTasks"] == [1, 2, 3, 4] and new["incompleteTasks"] == [3, 4]
        hit, = new["failures"]
        assert hit["task"] == 1 and new["passed"] == 1
        return dict(source=digest(path), image=before["sha256"], imageBytes=before["bytes"],
                    instructions=[old["instructions"], new["instructions"]],
                    medians=medians, measurements=samples)
    if byte_cases:
        cases = after["valueChecks"].pop("byteCases")
        assert after == before and not cases["unknown"] and cases["failed"] == 64
        return dict(source=digest(path), image=before["sha256"], imageBytes=before["bytes"],
                    instructions=cases["instructions"], failed=cases["failed"], returned=cases["returned"],
                    medians=medians, measurements=samples)
    assert {k: v for k, v in after.items() if k != "valueChecks"} == before
    values = after["valueChecks"]
    assert not values["partial"] and not values["unresolved"]
    assert values["callsVisited"] == (3 if flags else 192)
    assert len(values["failures"]) == (2 if flags else 0)
    return dict(source=digest(path), image=before["sha256"], imageBytes=before["bytes"],
                calls=values["callsVisited"], instructions=values["instructions"],
                general=len(before["runtimeChecks"]), found=len(values["failures"]),
                medians=medians, measurements=samples)


if __name__ == "__main__":
    cli = ArgumentParser()
    cli.add_argument("--previous", required=True, type=Path)
    cli.add_argument("--exe", required=True, type=Path)
    cli.add_argument("--record", type=Path)
    cli.add_argument("--pairs", type=int, default=20)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--byte-cases", action="store_true")
    mode.add_argument("--truth", action="store_true")
    mode.add_argument("--fixed", action="store_true")
    args = cli.parse_args()
    assert args.pairs > 0 and not args.pairs % 2
    tools = dict(before=args.previous.resolve(strict=True), after=args.exe.resolve(strict=True))
    output = dict(format="omnis-call-values/1", pairs=args.pairs,
                  binaries={k: dict(sha256=digest(v), bytes=v.stat().st_size) for k, v in tools.items()})
    subjects = cases()
    if args.truth or args.fixed:
        label = "fixed" if args.fixed else "truth"
        output["format"] = "omnis-" + label + "-cost/1"
        sample = (ROOT / "examples/rv64/미확인집계.omni").read_bytes()
        subjects = [(label, sample, request(["미확인", "취소됨", "한도초과", "한도안"]))]
    if args.byte_cases:
        from check_virt_file import FILE
        from check_virt_disk import DISK
        output["format"] = "omnis-byte-cost/1"
        sample = (ROOT / "examples/rv64/바이트분기.omni").read_bytes()
        subjects = [(target, sample, [target, "주함수"]) for target in (FILE, DISK)]
    with TemporaryDirectory() as tmp:
        for label, program, flags in subjects:
            output[label] = result = paired(Path(tmp), tools, program, flags, args.pairs,
                                            byte_cases=args.byte_cases, truth=args.truth, fixed=args.fixed)
            print(label, result["medians"])
    if args.record:
        with args.record.open("x", encoding="utf8", newline="\n") as handle:
            print(json.dumps(output, indent=2, ensure_ascii=False), file=handle)
