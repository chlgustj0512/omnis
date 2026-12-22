"""Check file ownership and task behavior together on real, pinned inputs."""
import argparse
from contextlib import ExitStack
from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

from check_fold_refactor import reject
from check_reader_handoff import DATA, examples
from check_refactor import Refusal, Suite, digest, read, refactor, run
from check_workspace import tree
from refactor_fold import Pinned
import refactor_tasks
from refactor_trace import capture
from source_fixture import fixed_id, pin
from test_file_handoff import DEMO, SRC, branches, fn, programs, result
from test_file_sites import forms


QUANTA = [32, 1]
BUDGET = 134217728


def measure(suite, previous=None):
    # Exercise cancellation on both sides of the handoff, exhaustion,
    # expired aliases, slot reuse, and file inputs crossing task boundaries.
    home, exe = suite.home, suite.exe
    with ExitStack() as stack:
        source = Pinned.open(DATA, stack)
        options = SimpleNamespace(task_files={"data": source}, channel_bytes=BUDGET,
                                  task_quantum=QUANTA, usage=True)

        def invoke(*args):
            return run(exe, *args).encode()

        def streamed(*args):
            if args[0] == "audit-tasks" and args[2] == "--review-files":
                return capture([exe, *args[:3], "--stream", *args[3:]])
            return invoke(*args)

        count = 0
        channel = DATA.with_name("조각전달.omni").read_text(encoding="utf8")
        for name, src, expected in [*examples(), ("chunks", channel, "성공(성공(42040))")]:
            image = forms(exe, home, "sample-" + name, src)[2]
            entry = "주함수" if name in ("example", "chunks") or name.startswith(("list", "budget")) else "main"
            if previous:
                old = home / f"prior-{name}.obc"
                run(previous, "build", image.with_suffix(".ons"), old)
                assert old.read_bytes() == image.read_bytes(), name
                tail = ["trace-files", image, "--effects", entry, "--read-file", DATA]
                assert subprocess.check_output([previous, *tail], timeout=90) == subprocess.check_output(
                    [exe, *tail], timeout=90), name
            results, use = refactor_tasks.execute(invoke, image, [(entry, ["file:data"])], options, False)
            assert len(use["samples"]) == 2 and [r["quantum"] for r in results] == QUANTA
            plain = SimpleNamespace(**{**vars(options), "usage": False})
            checked, _ = refactor_tasks.execute(streamed, image, [(entry, ["file:data"])], plain, False)
            assert checked == results, name
            for r in results:
                # The unsynchronised early cancellation races the move.
                want = '성공(성공("expired"))' if name == "cancel-early" and r["quantum"] == 1 else expected
                assert r["value"] == want, (name, r["quantum"], r["value"])
                if previous:
                    assert r["value"] == run(previous, "run", image, entry, "--read-file", DATA,
                                             "--task-quantum", r["quantum"]), name
                history = r["tasks"]["files"]
                assert history["inputs"] == [[1, source.size, source.fingerprint]]
                if name in ("before", "after"):
                    assert history["moves"] == history["failures"] == int(name == "after")
                if name == "chunks":
                    assert history["reads"] == 2 and r["tasks"]["delivered"] > 0
            count += 1
        assert count == 36
        source.check(contents=True)


def program():
    _, src, _ = next(t for t in programs() if t[0] == "close-order")
    return src.replace("1-6 return file.move_read", "1-6 const base value:(1 + 2)\n"
                       "1-7 const sample value:propagate(file.byte_at(r,base))\n1-8 return file.move_read")


def adversarial(suite):
    home, exe = suite.home, suite.exe
    raw = pin(program(), "ownership", 0, True).encode()
    src = home / "ownership.omni"
    src.write_bytes(raw)
    op = [src, "extract", "leaf", "base", "calc",
          "--task-case", "main", "file:data", "--task-file", "data", DATA]

    # Use exactly the same ids. Both versions return the same value at both
    # quanta; one of them transfers the other live lease of the same file.
    wrong = raw.replace(b"file.move_read(r,dst)", b"file.move_read(local,dst)")
    other = home / "wrong.omni"
    other.write_bytes(wrong)
    for path in (src, other):
        for quantum in QUANTA:
            assert run(exe, "run", path, "main", "--read-file", DATA,
                       "--task-quantum", quantum) == '성공(성공("stack"))'

    class Wrong(refactor.Project):
        def build(self, directory, image, app, lock):
            if directory == self.after:
                (directory / app).write_bytes(wrong)
            super().build(directory, image, app, lock)

    reject(suite, Wrong, op, "E_TASK_CHANGE", "tasks.files", fixed_id("ownership/0/1-4"),
           fixed_id("ownership/0/1-5"))
    # All bytes equal: changing the read position must still be visible.
    repeated = home / "repeated.bin"
    repeated.write_bytes(b"iiii")
    offset = raw.replace(b"file.byte_at(answer,0)", b"file.byte_at(answer,1)")
    assert offset != raw

    class WrongOffset(refactor.Project):
        def build(self, directory, image, app, lock):
            if directory == self.after:
                (directory / app).write_bytes(offset)
            super().build(directory, image, app, lock)

    reject(suite, WrongOffset, [*op[:-1], repeated], "E_TASK_CHANGE", "읽기 위치")
    # Both workers can stop before the read under a tight budget. The
    # default execution must still catch a changed offset in identical data.
    reject(suite, WrongOffset, [*op[:-1], repeated, "--run-memory", "3KiB"], "E_TASK_CHANGE", "읽기 위치")
    assert src.read_bytes() == raw
    _, report = suite.edit("normal", *op)
    for r in report["results"]:
        h = r["tasks"]["files"]
        assert (h["opens"], h["moves"], h["reads"], h["failures"]) == (4, 1, 2, 0)
    image = src.with_suffix(".obc")
    run(exe, "build", src, image)
    opts = ["main", "--read-file", DATA]
    for mode in ("--review", "--usage"):
        run(exe, "audit-tasks", image, mode, *opts, error="E_ARGUMENT")
    for mode in ("--review-files", "--usage-files"):
        run(exe, "audit-tasks", image, mode, "main", error="E_ARGUMENT")
        run(exe, "audit-tasks", image, mode, *opts, "--chunk-bytes", "8", "--chunk-bytes", "9",
            error="E_ARGUMENT")
    data = run(exe, "audit-tasks", image, "--review-files", *opts)
    assert DATA.name not in data
    events = [json.loads(s) for s in data.splitlines() if s]
    check_history(events, image, "main", 32, [
        ("capture", {"filePositions": [2]}),
        ("file-open", {"grant": 2}),
        ("file-receiver", {"to": 999}),
        ("file-move", {"reader": 3}),
        ("file-move", {"nextReader": 1}),
        ("file-close", {"owner": 0}),
        ("file-read", {"offset": 1}),
        ("file-read", {"readSha256": "0" * 64}),
        ("result", {"fileEffects": 0}),
        ("file-read", None), ("file-move", None), ("file-close", None)
    ])


def check_history(events, image, entry, quantum, mutations):
    with ExitStack() as stack:
        file = Pinned.open(DATA, stack)

        def parse(rows):
            body = b"\n".join(json.dumps(r).encode() for r in rows)
            refactor_tasks.review(body, digest(image), entry, ["file:data"], quantum, BUDGET, False, pins={1: file})

        parse(events)
        for kind, update in mutations:
            copy = deepcopy(events)
            item = next(r for r in copy if r["event"] == kind)
            if update:
                for key, value in update.items():
                    if value is None:
                        del item[key]
                    else:
                        item[key] = value
            else:
                copy.remove(item)
            try:
                parse(copy)
            except Refusal as e:
                assert "E_TASK_RESULT" in str(e)
            else:
                raise AssertionError((kind, update))


def close_failure(suite, probe):
    home, exe = suite.home, suite.exe
    source = DEMO.read_text(encoding="utf8")
    src = home/"인계.omni"
    raw = pin(source, "close-review", 0, True).encode()
    src.write_bytes(raw)
    image = src.with_suffix(".obc")
    run(exe, "build", src, image)
    args = ["주함수", "--read-file", DATA]
    failed = "성공(실패(작업중단(하위작업실패)))"
    assert run(exe, "run", image, *args) == f"성공(성공(있음({DATA.read_bytes()[0]})))"
    for q in QUANTA:
        rows = [json.loads(line) for line in run(probe, "audit-tasks", image, "--review-files",
                                                *args, "--task-quantum", q).splitlines()]
        # From the source: receiver starts sender, which opens one reader.
        # Only the receiver still owns its cleanup when the host refuses it.
        assert [(r["ticket"], r["outcome"]) for r in rows if r["event"] == "finish"] == [
            (2, "done"), (3, "failed"), (1, "child-failed")]
        close, = [r for r in rows if r["event"] == "file-close"]
        assert close == dict(event="file-close", ticket=3, owner=1, grant=1, reader=2,
                             state="error", code="close_failed", osCode=31)
        assert rows[-1]["value"] == failed and rows[-1]["cleanupFailures"] == 1
        assert rows[-1]["unreadFailures"] == rows[-1]["unsettledMemberFailures"] == 0
        check_history(rows, image, "주함수", q, [
            ("file-close", {"owner": 2}), ("file-close", {"reader": 1}),
            ("file-close", {"osCode": None}), ("read", {"first": False}),
            ("read", {"settled": True}), ("result", {"cleanupFailures": 42}),
            ("result", {"cleanupFailures": True}), ("result", {"unreadFailures": 1}),
            ("result", {"tasks": 1, "scopes": 1}), ("result", {"distinctRead": 1, "unread": 1}),
            ("result", {"outcomes": dict(rows[-1]["outcomes"], done=2, failed=0)}),
            ("result", {"refusals": dict(rows[-1]["refusals"], budget=True)}),
        ])

    # Ask the receiver for its actual issue list independently of the audit.
    main = fn(9, "main", SRC, result("option<list<task.issue>>", "task.start_error"), [
        "const g value:propagate(task.scope(호출자(원본:src)))",
        branches("task.wait(g)", ("실패(e)", ["return ok(task.issues(g))"]), ("성공(v)", ["return ok(none)"]))])
    issues = home/"issues.omni"
    issues.write_bytes((source.split("\n4 함수 주함수")[0] + "\n" + main).encode())
    assert run(probe, "run", issues, "main", "--read-file", DATA) == (
        "성공(있음([정리문제(3, 실행실패(파일닫기실패(Win32 31)))]))")

    _, report = Suite(home, probe).edit("인계사본", src, "reorder", "준비", "--order", "받을곳", "원본",
                                       "--task-case", "주함수", "file:data", "--task-file", "data", DATA, "--usage")
    assert src.read_bytes() == raw and {r["quantum"] for r in report["results"]} == set(QUANTA)
    for r in report["results"]:
        history = r["tasks"]["files"]
        assert (r["value"], history["moves"], history["reads"], history["failures"]) == (failed, 1, 1, 1)

    for name, text, _ in programs():
        if name not in ("revoked-alias", "close-order", "receiver-cancel"):
            continue
        path = home/(name + ".omni")
        path.write_bytes(pin(text, name, 0, True).encode())
        obc = path.with_suffix(".obc")
        run(exe, "build", path, obc)
        rows = [json.loads(line) for line in run(probe, "audit-tasks", obc, "--review-files",
                                                "main", "--read-file", DATA).splitlines()]
        check_history(rows, obc, "main", 32, [])
        closed = [(r["ticket"], r["state"]) for r in rows if r["event"] == "file-close"]
        assert closed == ([(5, "error"), (4, "ok"), (2, "ok")] if name == "close-order" else [(3, "error")])
        if name == "revoked-alias":
            assert [(r["event"], r.get("code")) for r in rows if r.get("reader") == 1 and r["state"] == "error"] == [
                ("file-read", "expired"), ("file-move", "expired")]
        if name == "receiver-cancel":
            assert rows[-1]["value"] == "성공(실패(작업중단(취소)))" and rows[-1]["cleanupFailures"] == 1


def coverage(suite):
    src = suite.home/"coverage.omni"
    helpers = (fn(11, "idle", [("src", "file.source")], "integer", ["return 42"])
               + fn(12, "plain", [], "integer", ["return 42"]))
    src.write_bytes((program()+helpers).encode())
    edit = [src, "extract", "leaf", "base", "calc"]
    main = ["--task-case", "main", "file:data", "--task-file", "data", DATA]
    plain = ["--task-case", "plain"]
    _, report = suite.edit("독립 호출", *edit, *plain, *main)
    for row in report["results"][:2]:
        assert row["value"] == "42" and "files" not in row["tasks"]
    for row in report["results"][2:]:
        history = row["tasks"]["files"]
        assert (row["value"], history["reads"], history["moves"]) == ('성공(성공("stack"))', 2, 1)
    suite.edit("호출 누락", *edit, *plain, error="E_EFFECT")
    idle = ["--task-case", "idle", *main[2:]]
    suite.edit("권한만 전달", *edit, *idle, error="E_COVERAGE")
    suite.edit("다른 호출에서만 전달", *edit, *plain, *idle, error="E_COVERAGE")
    suite.edit("독립 호출 제거", *edit, *main, "--expect", report["basis"], error="E_STALE")

    # The worker opens the file and transfers it. Another worker still
    # reads and the result is the same, but the edited read never runs.
    skipped = program().replace("1-7 const sample", "1-7 if false\n1-7-1 then\n1-7-1-1 const sample")
    skipped = skipped.replace("1-8 return", "1-7-2 else\n1-8 return")
    src.write_bytes((skipped+helpers).encode())
    assert run(suite.exe, "run", src, "main", "--read-file", DATA) == '성공(성공("stack"))'
    reject(suite, refactor.Project, [*edit, *main, *plain], "E_COVERAGE", "file.byte_at")
    # Moving the read behind a local call does not make the unrelated
    # caller's byte read evidence for the worker.
    helper = fn(14, "read_slot", [("rd", "file.reader"), ("pos", "integer")],
                "result<option<integer>,file.error>",
                ["if false\n@-1 then\n@-1-1 return file.byte_at(rd,pos)\n@-2 else", "return ok(none)"])
    indirect = program().replace("file.byte_at(r,base)", "read_slot(rd:r,pos:base)") + helpers + helper
    src.write_bytes(indirect.encode())
    reject(suite, refactor.Project, [*edit, *main, *plain], "E_COVERAGE", "file.byte_at")
    src.write_bytes(indirect.replace("if false", "if true").encode())
    _, report = suite.edit("간접 읽기", *edit, *main, *plain)
    assert all(r["tasks"]["files"]["reads"] == 2 for r in report["results"][:2])
    print("권한별 검사 · 독립 호출 보존, 권한만 전달하거나 다른 작업에서만 읽은 경우 거절")


def inputs(suite):
    home = suite.home
    raw = home / "입력 전용 파일.bin"
    raw.write_bytes(DATA.read_bytes())
    source = DATA.with_name("계산한표식위치.omni")
    original = digest(source)
    base = [source, "extract", "표식읽기", "보정", "위치보정"]
    case = [*base, "--task-case", "주함수", "file:원본"]
    command = [*case, "--task-file", "원본", raw]
    preview = run(*suite.tool, *command)
    assert raw.name not in preview
    expected = ["--expect", json.loads(preview)["basis"]]
    suite.edit("저장", *command, *expected)
    guide = [*suite.tool, source, "guide", "보정을 「위치보정」 함수로 분리해줘.", *command[5:]]
    choice, = json.loads(run(*guide))["choices"]
    assert choice["target"] == "표식읽기" and choice["outputs"] == ["보정"]
    guided = [*guide, "--pick", choice["pick"]]
    candidate = json.loads(run(*guided))
    assert candidate["status"] == "candidate"
    saved = json.loads(run(*guided, "--expect", candidate["report"]["basis"], "--out", home / "안내사본"))
    assert saved["status"] == "saved"
    assert all(r["tasks"]["files"]["reads"] == 3 for r in saved["report"]["results"])
    suite.edit("열기는 분리 금지", DATA.with_name("읽기인계.omni"), "extract", "준비", "읽기표", "열기",
               *command[5:], error="E_EFFECT")
    suite.edit("사용량 증가", *command, "--no-growth", error="E_GROWTH")
    suite.edit("별명 불일치", *case, "--task-file", "다른이름", raw, error="E_CASE")
    suite.edit("중복", *command, "--task-file", "원본", raw, error="E_CASE")
    suite.edit("미사용", *base, "--task-file", "원본", raw, error="E_CASE")
    suite.edit("다른 파일", *case, "--task-file", "원본", DATA, *expected, error="E_STALE")
    original_bytes = raw.read_bytes()
    raw.write_bytes(b"x" + original_bytes[1:])
    run(*guided, error="E_STALE")
    suite.edit("내용 변경", *command, *expected, error="E_STALE")
    raw.write_bytes(original_bytes)
    assert digest(source) == original

    # The file must stay locked through the final verification, including
    # when a rejected edit releases its handles.
    checks = []

    def locked():
        try:
            with raw.open("r+b"):
                raise AssertionError("input unlocked")
        except PermissionError:
            checks.append(1)

    class VerifyLock(refactor.Project):
        def edit_function(self, previous=None):
            locked()
            return super().edit_function(previous)

        def publish(self, report):
            locked()
            raise Refusal("end of lock test")

    reject(suite, VerifyLock, command, "end of lock test")
    assert len(checks) == 2
    with raw.open("r+b"):
        pass
    assert raw.read_bytes() == original_bytes

    # Data arguments and file input positions are independent.
    def example(i, arg, code, answer):
        src = home / f"mixed-{i}.omni"
        src.write_bytes(code.encode())
        _, report = suite.edit(f"mixed-copy-{i}", src, "extract", "표식읽기", "색인위치", "위치",
                               "--task-case", "주함수", "file:왼쪽", arg, "file:오른쪽",
                               "--task-file", "왼쪽", left, "--task-file", "오른쪽", right, "--usage")
        for result in report["results"]:
            assert result["value"] == answer
            assert result["tasks"]["files"]["inputs"] == [[1, 10, digest(left)], [3, 10, digest(right)]]

    left, right = home / "l.bin", home / "r.bin"
    left.write_bytes(b"0123456789")
    right.write_bytes(b"9876543210")
    code = DATA.with_name("공유표식위치.omni").read_text(encoding="utf8")
    code = code.replace("2-2 입력 색인", "2-2 입력 공통위치 종류:정수\n2-3 입력 색인").replace(
        "2-3 출력", "2-4 출력").replace("2-4 상수 공통위치 값:8\n", "")
    example(1, "8", code, "성공(성공([있음(56), 있음(49)]))")
    example(2, "10", code, "성공(성공([없음, 없음]))")
    example(3, str(2**63 - 1), code, "성공(성공([없음, 없음]))")
    for i, offset in enumerate((str(2**63), "-1"), 4):
        example(i, offset, code, "성공(실패(실행실패(파일위치범위밖)))")

    # Verify the digest of each chunk across the 4096-byte boundary.
    channel = DATA.with_name("조각전달.omni")
    image = forms(suite.exe, home, "transfer", channel.read_text(encoding="utf8"))[2]
    for size in (0, 4097):
        raw.write_bytes(bytes(i % 256 for i in range(size)))
        with ExitStack() as stack:
            file = Pinned.open(raw, stack)
            data = run(suite.exe, "audit-tasks", image, "--review-files", "주함수", "--read-file", raw)
            _, stats = refactor_tasks.review(data, digest(image), "주함수", ["file:원본"], 32, BUDGET,
                                            False, pins={1: file})
            assert stats["files"]["reads"] == (3 if size else 1)


def linked(suite):
    # Move the file-owning worker, keeping a same-named declaration
    # in the destination. Neither caller may change its source text.
    work, exe = suite.home, suite.exe
    root = work / "clients"
    root.mkdir()
    lib, app = program().split("7 function", 1)
    lib = lib.replace("function leaf", "function leaf module:Read visibility:public")
    lib += fn(5, "extra module:Extra visibility:public", [], "integer", ["return 2"])
    other = fn(5, "leaf module:Other visibility:public", [], "integer", ["return 3"])
    left, right = root / "source.ons", root / "target.ons"
    for file, code in [(left, lib), (right, other)]:
        doc = work / (file.stem + ".omni")
        doc.write_bytes(pin(code, file.stem, 0, True).encode())
        run(exe, "pack", file, doc)
    for name in ("main", "second"):
        path = root / (name + ".omni")
        client = "7 function" + app.replace("leaf(", "Read::leaf(")
        path.write_bytes((client + fn(8, "constant", [], "integer", ["return 3"])).encode())
        run(exe, "lock", path.with_suffix(".lock"), left, "Read", "Read", right, "Other", "Other")
    before = tree(root)
    cases = ["--workspace", root, "--task-file", "src", DATA, "--task-case", "main", "file:src",
             "--app-task-case", "second.omni", "main", "file:src", "--usage"]
    dest, report = suite.edit("linked", root / "main.omni", "move", "Read", "Other", *cases)
    assert tree(root) == before
    assert set(report["changed"]) == {"main.lock", "second.lock", "source.ons", "target.ons"}
    for results in (report["results"], report["consumers"]["second.omni"]):
        assert [r["quantum"] for r in results] == QUANTA
        assert all(r["tasks"]["files"]["moves"] == 1 and r["value"] == '성공(성공("stack"))' for r in results)
    original = fixed_id("source/0/1")
    same_name = fixed_id("target/0/5")
    both = read(dest / right.name)
    assert set(both["roots"]) == {original, same_name}
    assert original not in read(dest / left.name)["roots"]
    for name in ("main", "second"):
        lock = read(dest / (name + ".lock"))
        assert all(r["revision"] == both["revision"] for r in lock["imports"])

    # An unrelated example with a successful return value cannot stand
    # in for the consumer's task history.
    suite.edit("uncovered", root / "main.omni", "extract", "Read::leaf", "base", "adjust",
               *cases[:8], "--app-case", "second.omni", "constant", error="E_EFFECT")
    suite.edit("fileless-peer", root/"main.omni", "extract", "Read::leaf", "base", "adjust",
               *cases[:8], "--app-task-case", "second.omni", "constant", error="E_EFFECT")
    # Split a calculation from the worker before moving its module.
    dest, report = suite.edit("combined", root / "main.omni", "extract", "Read::leaf", "base", "adjust",
                              "--then", "move", "Read", "Other", *cases,
                              "--app-task-case", "second.omni", "constant")
    assert tree(root) == before
    assert [s["operation"] for s in report["steps"]] == ["extract", "move"]
    assert set(report["changed"]) == {"main.lock", "second.lock", "source.ons", "target.ons"}
    for step in report["steps"]:
        peer = step["consumers"]["second.omni"]
        assert len(peer) == 4 and all(r["value"] == "3" and "files" not in r["tasks"] for r in peer[2:])
        for results in (step["results"], peer[:2]):
            assert [r["quantum"] for r in results] == QUANTA
            for r in results:
                h = r["tasks"]["files"]
                assert (h["moves"], h["reads"], r["value"]) == (1, 2, '성공(성공("stack"))')
    both = read(dest / right.name)
    helper, = [n for n in both["nodes"] if n["id"] in both["roots"] and n["attributes"]["name"] == "adjust"]
    assert helper["attributes"]["module"] == "Read"
    assert set(both["roots"]) == {original, same_name, helper["id"]}
    _, bounded = suite.edit("combined-limited", root / "main.omni", "extract", "Read::leaf", "base", "adjust",
                            "--then", "move", "Read", "Other", *cases, "--run-memory", "32KiB")
    assert len(bounded["steps"]) == 2 and tree(root) == before
    for step in bounded["steps"]:
        for rows in (step["results"], step["consumers"]["second.omni"]):
            assert [row.get("runLimitBytes") for row in rows] == [None, 32768] * 2
            assert all(row["tasks"]["files"]["moves"] == 1 and row["value"] == '성공(성공("stack"))'
                       for row in rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--fault-exe", type=Path)
    parser.add_argument("--previous", type=Path, help="이전 실행기로 제작 결과와 기존 동작도 대조")
    args = parser.parse_args()
    with TemporaryDirectory() as directory:
        suite = Suite(Path(directory), args.exe.resolve())
        if args.fault_exe:
            with patch.dict(os.environ, OMNIS_TEST_FAIL_LEASE_CLOSE="1"):
                close_failure(suite, args.fault_exe.resolve(strict=True))
            print("인계 후 닫기 실패 · 수신 구역의 정리 문제, 이전 표 만료, 취소·나머지 정리, 집계와 이력 대조")
        adversarial(suite)
        coverage(suite)
        inputs(suite)
        linked(suite)
        measure(suite, args.previous.resolve() if args.previous else None)
    if args.previous:
        print("이전판 대조 · 중간 명령 파일 36개, 실행 결과 72건, 파일 이력 36건 일치")
    print("파일과 작업 편집 · 같은 결과의 잘못된 인계와 읽기 위치 거절, 두 앱의 계산 분리와 모듈 이동, "
          "36개 프로그램 차례당 32·1명령 일괄·순차 대조, 잘못된 이력 12건 거절")


if __name__ == "__main__":
    main()
