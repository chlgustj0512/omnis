"""Replay multi-source edits at task, channel and file-ownership boundaries."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from check_call_inputs import channel, child
from check_binary_stream import LIB, OUTPUT_LOCK, WRITER
from check_fold_refactor import reject
from check_linked_inputs import workspace
from check_reader_handoff import DATA
from check_refactor import ROOT, Suite, digest, refactor, run
from check_stream_bytes import program as stream_program
from check_stream_refactor import output
from check_task_file_refactor import program
from check_task_states import cancel_blocked
from source_fixture import fixed_id, pin
from test_channels import fn


def split(home, text, at):
    i = text.index(at)
    worker, app = home/"작업.omni", home/"시작.omni"
    worker.write_bytes(text[:i].encode())
    app.write_bytes(text[i:].encode())
    return worker, app


def audit(suite, worker, app, path):
    image = worker.with_suffix(".obc")
    run(suite.exe, "build", worker, image, "--source", app)
    trace = run(suite.exe, "audit-tasks", image, "--review-files", "주함수", "--read-file", path)
    events = list(map(json.loads, trace.splitlines()))
    sites = {r["site"]: r for r in events if r["event"] == "site"}
    launch, = [r for r in events if r["event"] == "admit" and r["operation"] == "task.scope"
               and sites[r["target"]]["appFile"] == worker.name]
    assert sites[launch["site"]]["appFile"] == app.name
    values = [r for r in events if r["event"] == "input" and r["ticket"] == launch["ticket"]]
    assert [r["links"] for r in values] == [[["grant", 1]], [["receiver", 1]]]
    rows = [r for r in events if r["event"].startswith("file-")]
    assert [r["event"] for r in rows] == ["file-receiver", "file-open", "file-move", "file-read", "file-close"]
    receive, opened, moved, read, close = rows
    assert opened["owner"] == moved["actor"] == launch["ticket"]
    assert receive["to"] == moved["to"] == read["actor"] == close["owner"] != launch["ticket"]
    assert opened["nextReader"] == moved["reader"] != moved["nextReader"] == read["reader"] == close["reader"]
    assert events[-1]["fileClosers"] == 1 and close["state"] == "ok"
    return [r["parameter"] for r in values], [r["dataSha256"] for r in values], sites[opened["site"]]["path"]


def handoff(suite):
    text = (ROOT/"examples/files/읽기인계.omni").read_text(encoding="utf8")
    data = ROOT/"examples/files/인사.txt"
    worker, app = split(suite.home, text, "2 함수")
    before = audit(suite, worker, app, data)
    assert before[0] == [0, 1] and before[2] == "1-4"
    # Same file grant and dispatch order with an in-memory or saved image.
    image = worker.with_suffix(".obc")
    linked = [worker, "--source", app]
    first = data.read_bytes()[0]
    grants = ["--read-file", data, "--chunk-bytes", 1]
    for q in (1, 32):
        flags = [*grants, "--task-quantum", q]
        direct = run(suite.exe, "trace-tasks", worker, "--turns", "--source", app, *flags)
        assert direct == run(suite.exe, "trace-tasks", image, "--turns", *flags)
        assert json.loads(direct.splitlines()[-1])["value"] == f"성공(성공(있음({first})))"
    run(suite.exe, "run", *linked, "--arg", "1", error="E_TYPE")
    run(suite.exe, "run", *linked, "--read-file", suite.home/"없는파일", error="E_FILE_GRANT")
    for limit in (128, 8192):
        peaks = []
        for program in [linked, [image]]:
            cmd = [suite.exe, "--memory-stats", "--run-memory", limit, "run", *program, *grants]
            p = subprocess.run(list(map(str, cmd)), capture_output=True, timeout=30)
            if limit == 128:
                assert p.returncode == 3 and b"E_RESOURCE" in p.stderr and not p.stdout
            else:
                assert p.returncode == 0 and p.stdout.decode().strip() == f"성공(성공(있음({first})))"
            usage = json.loads(p.stderr.splitlines()[-1])
            assert usage["runLimitBytes"] == limit and usage["runsStarted"] == 1
            peaks.append(usage["runPeakBytes"])
        assert peaks[0] == peaks[1] <= limit
    flags = ["--source", app, "--order", "받을곳", "원본", "--task-case", "주함수", "file:자료",
             "--task-file", "자료", data]
    dest, saved = suite.edit("직접", worker, "reorder", "준비", *flags, "--no-growth",
                             "--run-memory", 65536, "--chunk-bytes", 1)
    assert audit(suite, dest/worker.name, dest/app.name, data) == ([1, 0], before[1], "1-4")
    assert digest(app) == digest(dest/app.name)
    assert {(r["quantum"], r.get("runLimitBytes")) for r in saved["results"]} == {
        (q, n) for q in (1, 32) for n in (None, 65536)}
    for r in saved["results"]:
        assert r["value"] == "성공(성공(있음(79)))" and r["tasks"]["files"]["moves"] == 1
    checks = saved["change"]["bindingChecks"][worker.name]
    assert len(checks) == 4 and all(c["arguments"] == 2 and c["accepted"] == {"$1/3-3-2-1": 1}
                                    and c["rawSha256"] != c["alignedSha256"] for c in checks)
    mixed_readers(suite, worker, flags, data)
    # The original single file also permits a direct change. Check the
    # actual read grant and receiver at both scheduling intervals.
    single = ROOT/"examples/files/읽기인계.omni"
    _, reordered = suite.edit("한 원문 직접", single, "reorder", "준비", *flags[2:],
                              "--lock", OUTPUT_LOCK, "--library", LIB, "--library", WRITER, "--no-growth")
    assert reordered["changed"] == [single.name] and not reordered["change"]["entryContract"]["protectPosition"]
    bindings = reordered["change"]["bindingChecks"][single.name]
    assert len(bindings) == 2 and all(c["accepted"] == {"$0/3-3-2-1": 1} and
                                      c["rawSha256"] != c["alignedSha256"] for c in bindings)
    assert all(r["value"] == "성공(성공(있음(79)))" and r["tasks"]["files"]["moves"] == 1
               for r in reordered["results"])
    wrapped = [worker, "signature", "준비", "실행", *flags]
    dest, report = suite.edit("전달", *wrapped, "--usage")
    assert audit(suite, dest/worker.name, dest/app.name, data) == ([0, 1], before[1], "2-4")
    assert report["change"]["taskChecks"]["functions"] == ["$0/1", "$1/3"]
    suite.edit("추가 비용", *wrapped, "--no-growth", error="E_GROWTH")
    suite.edit("기기 미지원", *wrapped, "--require-virt", error="--require-virt")
    for result in (saved, report):
        a, b = (result["usage"][k][worker.name]["samples"][0] for k in ("before", "after"))
        print("작업 인계", result["operation"], *(f'{r["instructions"]}명령 {r["gcPeakBytes"]}바이트' for r in (a, b)))

    # Moved body positions must survive both a preceding and a subsequent edit.
    app.write_bytes((app.read_text(encoding="utf8").replace("새표,0", "새표,위치()")
                     + fn(5, "위치", [], "integer", ["return 1-1"])).encode())
    dest, chain = suite.edit("세 단계", worker, "extract", "위치", "@return", "첫위치",
                             "--then", "signature", "준비", "실행",
                             "--then", "extract", "첫위치", "@return", "계산", *flags)
    assert len(chain["steps"]) == 3 and audit(suite, dest/worker.name, dest/app.name, data)[2] == "2-4"
    assert all(r["value"] == "성공(성공(있음(79)))" for r in chain["results"])


def mixed_readers(suite, worker, flags, data):
    # The same path is granted separately to the task and the stream.
    stream = suite.home/"변환.omni"
    stream.write_bytes(stream_program("file.chunk", "chunk").encode())
    flow = ["--stream-case", "begin", "transform", "finish", data]
    args = [worker, "reorder", "준비", *flags, "--source", stream, *flow]
    _, report = suite.edit("읽기 인계와 변환", *args)
    change = report["change"]
    assert [r["entry"] for r in change["readerChecks"]] == ["주함수"]
    assert [c["accepted"] for c in change["bindingChecks"][worker.name]] == [{"$1/3-3-2-1": 1}]*2
    first, second, copy = report["results"]
    assert all(r["value"] == "성공(성공(있음(79)))" and r["tasks"]["files"]["moves"] == 1
               for r in (first, second))
    output(copy, "finish", "ok", data.read_bytes())

    # A file-free entry is also compared, without acquiring the grant or
    # creating a spurious chunk-budget obligation.
    mixed = [*args, "--task-case", "begin", "--chunk-bytes", 1, "--run-memory", "4MiB"]
    _, extra = suite.edit("권한 없는 호출 추가", *mixed)
    assert extra["after"] == report["after"]
    assert extra["change"]["readerChecks"] == change["readerChecks"]
    bindings = extra["change"]["bindingChecks"][worker.name]
    assert [c["accepted"] for c in bindings] == [{"$1/3-3-2-1": 1}]*4 + [{}]*4
    rows = extra["results"]
    assert len(rows) == 10
    assert rows[8] == copy
    assert [r.get("runLimitBytes") for r in rows] == [None, 4 << 20]*5
    assert [r["quantum"] for r in rows[:8]] == [32, 32, 1, 1]*2
    for row in rows[:4]:
        assert row["value"] == first["value"]
        assert row["tasks"]["files"]["moves"] == row["tasks"]["files"]["reads"] == row["chunkBytes"] == 1
    for row in rows[4:8]:
        assert row["value"] == "성공(0)" and "files" not in row["tasks"] and "chunkBytes" not in row
    for row in rows[8:]:
        output(row, "finish", "ok", data.read_bytes())

    class MissingTransfer(refactor.Project):
        def check_image(self, directory, image, name, lock, cases):
            rows = super().check_image(directory, image, name, lock, cases)
            evidence = self.task_sites[directory][name][1, 1, "4MiB"]
            evidence.actions.remove((0, "$0/1-5", "file.move_read", False))
            return rows

    reject(suite, MissingTransfer, mixed, "E_COVERAGE", "file.move_read")

    class LostGrant(refactor.Project):
        def check_image(self, directory, *params):
            rows = super().check_image(directory, *params)
            if directory == self.after:
                rows[0]["tasks"]["files"]["moves"] = 0
            return rows

    reject(suite, LostGrant, args, "E_TASK_RESULT")
    # A standalone source without IDs must agree with its anchored build.
    single = suite.home/"단독.omni"
    single.write_bytes(stream.read_bytes().replace(b"ok(0)", b"ok(1-1)"))
    _, chain = suite.edit("두 번 분리", single, "extract", "begin", "@return", "opening",
                          "--then", "extract", "opening", "@return", "startAgain", *flow, "--task-case", "begin")
    assert len(chain["steps"]) == 2
    for stage in chain["steps"]:
        first, second, copy = stage["results"]
        assert first["value"] == second["value"] == "성공(0)"
        output(copy, "finish", "ok", data.read_bytes())


def calculations(suite):
    worker, app = split(suite.home, program(), "7 function")
    flags = ["--source", app, "--task-case", "main", "file:source", "--task-file", "source", DATA]
    dest, report = suite.edit("읽기 위치", worker, "extract", "leaf", "base", "offset", *flags)
    assert report["change"]["taskChecks"]["functions"] == ["$0/1"]
    assert all(r["value"] == '성공(성공("stack"))' for r in report["results"])
    assert digest(app) == digest(dest/app.name)

    # A locked single-file image omits appFile both in the execution
    # trace and in reader diagnostics. It has exactly one possible origin.
    only = suite.home/"한작업.omni"
    only.write_bytes(program().encode())
    linked = ["--lock", OUTPUT_LOCK, "--library", LIB, "--library", WRITER]
    _, single = suite.edit("한 원문 읽기", only, "extract", "leaf", "base", "offset", *linked, *flags[2:])
    assert single["changed"] == [only.name]
    assert single["change"]["readerChecks"] == report["change"]["readerChecks"]
    assert single["change"]["taskChecks"]["functions"] == ["$0/1"]
    assert [r["value"] for r in single["results"]] == [r["value"] for r in report["results"]]

    class OtherReader(refactor.Project):
        # Bypass the structural check on purpose to test the independent
        # execution check. Both readers see identical bytes from the same file.
        def build(self, directory, image, name, lock):
            super().build(directory, image, name, lock)
            if directory == self.after:
                source = directory/worker.name
                correct = source.read_bytes()
                wrong = correct.replace(b"file.move_read(r,dst)", b"file.move_read(local,dst)")
                assert correct != wrong
                source.write_bytes(wrong)
                try:
                    other = self.work/"other.obc"
                    run(self.exe, "build", source, other, "--source", directory/app.name)
                    other.replace(image)
                    assert run(self.exe, "run", image, "main", "--read-file", DATA) == '성공(성공("stack"))'
                finally:
                    source.write_bytes(correct)

    reject(suite, OtherReader, [worker, "extract", "leaf", "base", "offset", *flags],
           "E_TASK_CHANGE", "tasks.files", "$0/1-4", "$0/1-5")
    suite.edit("읽기 이동", worker, "extract", "leaf", "@return", "transfer", *flags, error="E_EFFECT")
    suite.edit("전달 뒤 위치", worker, "signature", "leaf", "forward",
               "--order", "dst", "src", "--then", "extract", "forward", "base", "offset", *flags)
    suite.edit("간접 인계", worker, "signature", "leaf", "forward",
               "--order", "dst", "src", "--then", "extract", "leaf", "@return", "again", *flags, error="E_EFFECT")
    app.write_bytes(app.read_bytes() + fn(10, "idle", [("src", "file.source")], "integer", ["return 1"]).encode())
    suite.edit("실행하지 않음", worker, "extract", "leaf", "base", "offset",
               *["idle" if f == "main" else f for f in flags], error="E_COVERAGE")

    # Real file operations in an imported package. The other library
    # exports a function with the very same name and behavior.
    root = workspace(suite)
    source = (root/"main.omni").read_text(encoding="utf8")
    header = fn(7, "outer", [("src", "file.source"), ("unused", "integer")], "result<text,text>", [])
    body = source[source.index("7-3 "):].replace("7-3", "7-4")
    source = header + body.replace("outer(src:src)", "outer(src:src,unused:2)")
    worker, app = split(suite.home, source, "9 function")
    libraries = [root/"left.ons", root/"right.ons"]
    links = ["--lock", root/"main.lock", "--library", libraries[0], "--library", libraries[1]]
    dest, report = suite.edit("외부 읽기", worker, "signature", "outer", "execute",
                              "--drop", "unused", *flags, *links)
    assert all(r["tasks"]["files"]["moves"] == 1 for r in report["results"])
    for path in [*libraries, root/"main.lock"]:
        assert digest(path) == digest(dest/path.name)
    extract = ["base", "offset", *flags, *links, "--task-case", "noop"]
    _, selected = suite.edit("연결 원문에서 패키지 분리", worker, "extract", "A::leaf", *extract)
    assert selected["change"]["taskChecks"]["functions"] == [fixed_id("left/0/1")]
    suite.edit("다른 패키지의 동명 함수", worker, "extract", "B::leaf", *extract, error="E_COVERAGE")

    # outer opens and reads files locally but delegates its only transfer.
    # Reaching the import without executing that transfer is insufficient.
    leaf = suite.home/"left.omni"
    skipped = leaf.read_text(encoding="utf8").replace(
        "1-22 return file.move_read", "1-22 if true\n1-22-1 then\n1-22-1-1 return ok(r)\n1-22-2 else\n1-23 return file.move_read")
    leaf.write_bytes(pin(skipped, "skip", 0, False).encode())
    changed, lock = root/"skip.ons", root/"skip.lock"
    run(suite.exe, "pack", changed, leaf)
    run(suite.exe, "lock", lock, changed, "Read", "A", libraries[1], "Read", "B")
    suite.edit("외부 인계 건너뜀", worker, "signature", "outer", "execute", "--drop", "unused", *flags,
               "--lock", lock, "--library", libraries[1], "--library", changed, "--task-case", "noop",
               error="E_COVERAGE")
    print("여러 원문 작업 · 파일 읽기 위치만 분리, 작업 없는 예시와 인계 이동 거절, 연결 패키지 보존")


def workers(suite):
    # The same root path and line number in both files. The file is
    # necessary even for the application entry, not just launch sites.
    worker, app = split(suite.home, channel(), "2 function")
    app.write_bytes(re.sub(rb"(?m)^2(?=[- ])", b"1", app.read_bytes()))
    order = ["tx", *(f"p{i}" for i in range(15))]
    flags = ["--source", app, "--order", *order, "--task-case", "main", "--task-quantum", 1]
    args = [worker, "reorder", "deliver", *flags]
    _, saved = suite.edit("송수신", *args, "--no-growth")
    assert saved["change"]["taskChecks"]["functions"] == ["$0/1", "$1/1"]
    assert all(r["tasks"]["entryId"] == "$1/1" and r["tasks"]["delivered"] == 1 and r["value"] == "성공(참)"
               for r in saved["results"])
    suite.edit("닫은 주체", worker, "signature", "deliver", "sendValue", *flags, error="닫은 작업이 달라졌습니다")

    class WrongSite(refactor.Project):
        def run(self, *cmd):
            raw = super().run(*cmd)
            if cmd[0] != "audit-tasks" or cmd[2] != "--review" or cmd[1].name != "after.obc":
                return raw
            with raw as stream:
                rows = [json.loads(line) for line in stream]
            head = rows[0]
            assert head["entryPath"] == "1" and head["entryFile"] == app.name
            target, = [r for r in rows if r["event"] == "site" and r["path"] == "1" and r["appFile"] == worker.name]
            if field == "entryFile":
                head[field] = worker.name
            elif field == "missing":
                del target["appFile"]
            elif field == "id":
                target["id"] = fixed_id("wrong")
            elif field == "parameter":
                a, b = [r for r in rows if r["event"] == "input"][:2]
                a[field], b[field] = b[field], a[field]
            else:
                target[field] = app.name if field == "appFile" else 2
            return b"\n".join(json.dumps(r).encode() for r in rows)

    for field in ("missing", "line", "id", "entryFile", "appFile", "parameter"):
        reject(suite, WrongSite, args, "E_TASK_ID" if field in ("missing", "line", "id") else "E_TASK_CHANGE")
    app.write_bytes(pin(app.read_text(encoding="utf8"), "channel", 1, False).encode())
    dest, report = suite.edit("고정 입구", *args)
    assert report["results"][0]["tasks"]["entryId"] == fixed_id("channel/1/1")
    assert digest(app) == digest(dest/app.name)
    print("여러 원문 작업 · 같은 위치의 두 함수, 고정 입구, 송수신과 닫기, 다른 파일·입력·위치 거절")


def interruptions(suite):
    source = child("some(0)", False)
    worker, app = split(suite.home, source, "4 function")
    order = ["h", "w", "n", *(f"p{i}" for i in range(13))]
    flags = [worker, "reorder", "take0", "--source", app, "--order", *order, "--task-case", "main"]
    _, saved = suite.edit("묶음", *flags, "--no-growth")
    assert all(r["value"] == "성공(성공(423))" for r in saved["results"])
    assert all(c["arguments"] == 16 for c in saved["change"]["bindingChecks"][worker.name])
    worker.write_bytes(pin(worker.read_text(encoding="utf8"), "limits", 0, False).encode())
    app.write_bytes(app.read_bytes().replace(b"10000", b"1"))
    _, saved = suite.edit("자원중단", *flags)
    assert all(r["tasks"]["outcomes"]["resource"] == 1 for r in saved["results"])
    assert saved["change"]["functionId"] == fixed_id("limits/0/3")
    split(suite.home, source.replace("10000", "-1"), "4 function")
    suite.edit("시작 거절", *flags, error="E_COVERAGE")

    reader = fn(1, "reader", [("rx", "channel.receive_end<unsigned<8>>"), ("v", "integer")],
                "result<option<unsigned<8>>,channel.error>", [
                    "const x value:propagate(channel.receive(rx))", "return ok(some(x))"])
    caller = cancel_blocked().split("2 function", 1)[1].replace("rx:rx", "rx:rx,v:5")
    split(suite.home, reader+"2 function"+caller, "2 function")
    _, saved = suite.edit("취소", worker, "reorder", "reader", "--source", app, "--order", "v", "rx",
                          "--task-case", "main", "--no-growth")
    assert all(r["tasks"]["outcomes"]["cancelled"] == 1 for r in saved["results"])
    print("여러 원문 작업 · 묶음과 작업표를 포함한 16입력, 자원 중단, 접수 거절과 취소")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="om-app-tasks-") as tmp:
        suite = Suite(Path(tmp), args.exe.absolute())
        handoff(suite)
        calculations(suite)
        workers(suite)
        interruptions(suite)
