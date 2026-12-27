"""Compare the same task at default and user budgets, including the observation cost."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_fold_refactor import reject
from check_linked_inputs import package
from check_output_budget import STOP, X, task_source
from check_refactor import Suite, digest, refactor, run
from check_seek_share import prepare, host_value
from check_task_file_refactor import DATA
from check_task_states import cancel_blocked
from check_workspace import tree
from test_channels import fn


def measure(exe, limit, *args):
    p = subprocess.run([exe, "--run-memory", str(limit), "--memory-stats", *map(str, args)],
                       capture_output=True, timeout=30)
    assert not p.returncode, (args, p.stderr.decode())
    memory = json.loads(p.stderr)
    assert memory["split"] and memory["runsStarted"] == 1
    assert memory["runPeakBytes"] <= memory["runLimitBytes"] == limit
    return p.stdout.decode().strip(), memory


def observation(suite):
    exe = suite.exe
    src, image = suite.home/"task.omni", suite.home/"task.obc"
    src.write_bytes(task_source().encode())
    run(exe, "build", src, image)
    for entry, arg, limit, expected in (
            ("wrap", 7, 1024, "실패(시작공간부족)"),
            ("wrap", 7, 1951, f"성공({STOP})"),
            ("wrap", 7, 1952, "성공(성공([7, 8, 9]))"),
            ("wrap", 0, 1792, '성공(실패(실행실패("보류")))'),
            ("save0", X, 5677, f"성공(Saved(answer: 성공([{X}, {X+1}, {X+2}]), label: 2))")):
        tail = [entry, "--arg", arg]
        value, stats = measure(exe, limit, "run", image, *tail)
        assert value == expected
        for flags in (["--review"], ["--review", "--stream"], ["--usage"]):
            rows, audit = measure(exe, limit, "audit-tasks", image, *flags, *tail)
            end = json.loads(rows.splitlines()[-1])
            assert end["event"] == "result" and end["value"] == value
            assert end["runLimitBytes"] == limit
            assert end["runPeakBytes"] == stats["runPeakBytes"] == audit["runPeakBytes"]

    # Restrict only the preparation space while serializing a large input.
    # A failed observation must never become a child stop or an accepted run.
    tail = ["save0", "--arg", 2**8192+11]
    _, stats = measure(exe, 65536, "run", image, *tail)
    _, audit = measure(exe, 65536, "audit-tasks", image, "--review", *tail)
    assert stats["runPeakBytes"] == audit["runPeakBytes"]
    assert stats["buildPeakBytes"] < audit["buildPeakBytes"]
    restricted = [exe, "--build-memory", audit["buildPeakBytes"]-1, "--run-memory", 65536]
    run(*restricted, "run", image, *tail)
    p = subprocess.run([*map(str, restricted), "audit-tasks", image, "--review", *map(str, tail)],
                       capture_output=True, timeout=30)
    assert p.returncode == 3 and b"--build-memory" in p.stderr and b'"event":"result"' not in p.stdout
    run(exe, "--run-memory", "1KiB", "audit-tasks", image, "wrap", "--arg", 7, error="E_ARGUMENT")


def split(suite):
    app = DATA.with_name("계산한표식위치.omni")
    command = [app, "extract", "표식읽기", "보정", "위치보정",
               "--task-case", "주함수", "file:raw", "--task-file", "raw", DATA]
    before = digest(app), digest(DATA)
    normal = "성공(성공([있음(83), 있음(73), 있음(83)]))"
    dest, report = suite.edit("ok", *command, "--run-memory", "4608", "--usage")
    assert report["runMemory"] == "4608"
    for k in ("before", "after"):
        samples = report["usage"][k][app.name]["samples"]
        assert len(samples) == 4
        for row, sample in zip(report["results"], samples, strict=True):
            assert row["value"] == normal and row["tasks"]["files"]["reads"] == 3
            if "runLimitBytes" in row:
                assert sample["gcPeakBytes"] <= sample["runPeakBytes"] <= row["runLimitBytes"] == 4608
            else:
                assert "runPeakBytes" not in sample
    for source, expected in ((app, normal), (dest/app.name, f"성공({STOP})")):
        assert run(suite.exe, "--run-memory", 4224, "run", source, "주함수", "--read-file", DATA) == expected
    suite.edit("lost", *command, "--run-memory", "4224", error="자원 중단 0 → 1건")
    suite.edit("stale", *command, "--run-memory", "4224", "--expect", report["basis"], error="E_STALE")
    suite.edit("denied", *command, "--run-memory", "1", error="변경 전 실행 한도 1")
    suite.edit("growth", *command, "--run-memory", "4608", "--no-growth", error="E_GROWTH")
    # The ordinary history still runs if the low-budget example stops early.
    shown = run(*(w for w in suite.tool if w != "--json"), *command, "--run-memory", "3KiB")
    assert "기본 실행" in shown and "실행 한도 3072바이트" in shown and "자원 중단 1건" in shown
    # Both sides can agree if the same independent call was omitted twice.
    mixed = [*command, "--task-case", "차이", 5, 2]
    _, checked = suite.edit("차이와 읽기", *mixed, "--run-memory", "3KiB")
    assert checked["changed"] == report["changed"] == [app.name]
    observations = checked["results"]
    assert len(observations) == 8 and all(observations[i]["value"] == normal for i in (0, 2))
    assert [r["tasks"]["files"]["reads"] for r in observations[:4]] == [3, 0, 3, 0]
    assert [r["tasks"]["outcomes"]["resource"] for r in observations[:4]] == [0, 1, 0, 1]
    assert all(r["value"] == "3" and "files" not in r["tasks"] for r in observations[4:])
    execute = refactor.refactor_tasks.execute

    def omitted(*args, **kwargs):
        results, usage = execute(*args, **kwargs)
        return [r for r in results if r["entry"] != "차이"], usage

    with patch.object(refactor.refactor_tasks, "execute", omitted):
        reject(suite, refactor.Project, mixed, "E_COVERAGE")

    # Every receipt is checked before comparing the two edits, even
    # when identical inputs are deliberately requested twice.
    repeated = [*command, "--task-case", "주함수", "file:raw", "--run-memory", "8KiB"]
    _, verified = suite.edit("같은 작업 두 번", *repeated)
    rows = verified["results"]
    assert len(rows) == 8 and rows[:4] == rows[4:]
    assert all("_checkedRun" not in row for row in rows)

    def altered(*args, **kwargs):
        results, usage = execute(*args, **kwargs)
        if fault == "repeat":
            results[4] = results[0].copy()
        elif fault == "args":
            results[0]["args"][0] = "file:other"
        elif fault == "channel":
            results[0]["channelBytes"] -= 1
        else:
            results[1]["runLimitBytes"] += 1
        return results, usage

    for fault in ("repeat", "args", "channel", "limit"):
        with patch.object(refactor.refactor_tasks, "execute", altered):
            reject(suite, refactor.Project, repeated, "E_COVERAGE")
    empty = suite.home/"empty.bin"
    empty.write_bytes(b"")
    _, absent = suite.edit("absent", *command[:-1], empty, "--run-memory", "8KiB", "--chunk-bytes", 0)
    assert all(r["value"] == "성공(성공([없음, 없음, 없음]))" and r["chunkBytes"] == 0
               for r in absent["results"])

    # A corrupt usage record with the correct answer must still block saving.
    class WrongPeak(refactor.Project):
        def run(self, *args, **kwargs):
            data = super().run(*args, **kwargs)
            if kwargs.get("review_limit") and args[0] == "audit-tasks" and args[2] == "--usage-files":
                row = json.loads(data)
                row["runPeakBytes"] -= 1
                return json.dumps(row).encode()
            return data

    reject(suite, WrongPeak, [*command, "--run-memory", "4608", "--usage"], "E_TASK_RESULT")

    capture = refactor.refactor_trace.capture

    def insufficient(cmd):
        if "--run-memory" in cmd:
            cmd = [cmd[0], "--build-memory", "1", *cmd[1:]]
        return capture(cmd)

    with patch.object(refactor.refactor_trace, "capture", insufficient):
        reject(suite, refactor.Project, [*command, "--run-memory", "4608"], "E_TASK_RESULT")
    assert before == (digest(app), digest(DATA))


def linked(suite):
    project, edit = prepare(suite.home)
    before = tree(project)
    _, report = suite.edit("shared", *edit, "--run-memory", "6KiB")
    for rows, value in ((report["results"], -32768), (report["consumers"]["지형.omni"], 65535)):
        assert [(r["quantum"], r.get("runLimitBytes")) for r in rows] == [
            (32, None), (32, 6144), (1, None), (1, 6144)] * 2
        assert all(row["value"] == host_value(value if row["entry"] == "조회" else "E_RANGE")
                   for row in rows), [r["value"] for r in rows]
    # A lower budget changes the file-open history in the connected app.
    suite.edit("different", *edit, "--run-memory", "3328", error="지형.omni")
    assert before == tree(project)


def cancel(suite):
    # A receiver with no sender is cancelled even at quantum 1.
    reader = fn(1, "reader", [("rx", "channel.receive_end<unsigned<8>>"), ("v", "integer")],
                "result<option<unsigned<8>>,channel.error>", [
                    "const x value:propagate(channel.receive(rx))", "return ok(some(x))"])
    code = reader + "2 function" + cancel_blocked().split("2 function", 1)[1].replace("rx:rx", "rx:rx,v:5")
    source = package(suite, code, "cancel")
    _, report = suite.edit("order", source, "reorder", "reader", "--order", "v", "rx",
                           "--task-case", "main", "--run-memory", "8KiB", "--no-growth")
    assert len(report["results"]) == len(report["change"]["bindingChecks"][source.name]) == 4
    assert all(r["value"] == "성공(실패(작업중단(취소)))" for r in report["results"])


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory() as home:
        suite = Suite(Path(home), args.exe.resolve(strict=True))
        observation(suite)
        split(suite)
        linked(suite)
        cancel(suite)
    print("작업 실행 한도 · 기본·지정 한도, 두 앱, 읽기 손실 거절, 취소·시작 거절·큰 수, 검사 공간 분리")
