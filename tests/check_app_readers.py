"""Match source, package and linked reader diagnostics to the same actual uses."""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

from check_fold_refactor import reject
from check_reader_arguments import DATA, binds, locked, observe, program, review, two_choices, verdict
from check_reader_carry import loop
from check_reader_choices import dynamic
from check_reader_scopes import REPLY, SRC
from check_refactor import ROOT, Suite, digest, refactor, run
from check_target import inspect
from check_workspace import tree
from source_fixture import append_driver, fixed_id, pin
from test_file_handoff import fn

sys.path.insert(0, str(ROOT/"experiments/ai_view"))
from reader_view import ReaderView


def save(path, text):
    path.write_bytes(text.encode("utf8"))
    return path


def split(folder, text):
    # The entry, the move and the later read can be in different files.
    i = text.index("7 function")
    return save(folder/"인계.omni", text[:i]), save(folder/"호출.omni", text[i:])


def checked(exe, primary, flags, selection, *files):
    target = inspect(exe, primary, *flags)
    key = target["inputKey"]
    assert key.startswith("v2.") and target["sources"] == [
        dict(file=p.name, sourceTextSha256=digest(p)) for p in (primary, *files)]
    args = ["review-readers", primary, *selection, *flags]
    report = review(exe, *args)
    assert report["format"] == "omnis-app-readers/1" and report["inputKey"] == key
    assert report["sources"] == target["sources"]
    assert report == review(exe, *args, "--expect-inputs", key)
    return report


def locations(value):
    if isinstance(value, dict):
        if "unit" in value and "path" in value:
            yield value
        for v in value.values():
            yield from locations(v)
    elif isinstance(value, list):
        for v in value:
            yield from locations(v)


def compare(report, single, origins):
    # Compare every nested site, including paths through calls and fields.
    for key in ("selected", "findings", "conditional", "limits"):
        value = deepcopy(report.get(key))
        for loc in locations(value):
            if loc["unit"]:
                assert "appFile" not in loc
            else:
                assert loc.pop("appFile") == origins[loc["id"]]
        assert value == single.get(key), (value, single.get(key))
    for key in ("unexpandedCalls", "unexpandedLoops", "unresolvedOrders"):
        assert report.get(key) == single.get(key)


def linked(suite):
    exe, home = suite.exe, suite.home
    plans = [(f"{mode}-{n}", program(mode, n), n == 2)
             for mode in ("read", "return", "both", "task") for n in (1, 2)]
    plans.extend(row for row in binds() if row[0].startswith("branch-"))
    for name, (helper, body), stale in plans:
        folder = home/name
        folder.mkdir()
        label = "review/" + name
        client, lock, lib = locked(exe, folder, label, helper, body)
        focus = fixed_id(label + "/1/4")
        old = review(exe, "review-readers-linked", focus, lock, client, lib)
        first, last = split(folder, client.read_text(encoding="utf8"))
        origins = {i: p.name for p in (first, last) for i in re.findall(r'@id:"([^"]+)"', p.read_text(encoding="utf8"))}
        flags = ["--source", last, "--lock", lock, "--library", lib]
        report = checked(exe, first, flags, [focus], last)
        compare(report, old, origins)
        assert report["lockSha256"] == old["lockSha256"] == digest(lock)
        assert report["units"][1:] == old["units"][1:]
        assert report["selected"]["appFile"] == first.name
        assert report == review(exe, "review-readers", first, "4", "--app-file", first.name, *flags,
                                "--recheck-libraries")
        expected = "conditional" if name.startswith("branch-") else "definite" if stale else "clear"
        assert verdict(report) == expected
        hits = report["findings"] + report["conditional"]
        hit = hits[0] if hits else None
        if name == "read-2":
            # Linked offsets count from the retained newline. Check the
            # actual token independently of either analysis implementation.
            restored = folder/"restored.omni"
            run(exe, "unpack", lib, restored)
            raw = restored.read_bytes()
            offset = raw.index(b"\n")
            assert hit["use"]["unit"] == 1
            assert raw[offset+hit["startByte"]:offset+hit["endByte"]] == b"first"
            assert hit["transfers"][0]["site"]["appFile"] == first.name
            pick = review(exe, "review-readers", first, hit["function"]["id"], *flags)["selected"]
            assert pick == hit["function"]
            # Change only the extension metadata. This moves the body of
            # the decoded library and changes its revision, not the logic.
            source = folder/"helpers.omni"
            source.write_bytes(source.read_bytes().replace(b"{}", '{"editor":"한글"}'.encode(), 1))
            changed, updated = folder/"changed.ons", folder/"changed.lock"
            run(exe, "pack", changed, source)
            run(exe, "lock", updated, changed, "M", "L")
            later = ["--source", last, "--lock", updated, "--library", changed]
            command = ["review-readers", first, focus]
            pinned = ["--expect-inputs", report["inputKey"]]
            run(exe, *command, *later, *pinned, error="E_INPUT_LOCK")
            run(exe, *command, *flags[:-1], changed, *pinned, error="E_REVISION")
            run(exe, *command, "--source", last, *pinned, error="E_ARGUMENT")
            fresh = review(exe, *command, *later)
            assert fresh == review(exe, *command, *later, "--recheck-libraries")
            assert fresh["findings"] == hits and fresh["inputKey"] != report["inputKey"]
            print("연결된 읽기표 · 사용 위치", hit["startByte"], hit["endByte"], "복원한 본문 first와 일치")
        for recheck in (False, True):
            image = folder/f"{int(recheck)}.obc"
            options = ["--recheck-libraries"] if recheck else []
            stats = json.loads(run(exe, "build", first, image, *flags, "--expect-inputs", report["inputKey"],
                                   *options, "--stats"))
            assert stats["reusedUnits"] == int(not recheck)
            answer = '성공(성공("expired"))' if stale else '성공(성공("read"))'
            assert run(exe, "run", image, "--read-file", DATA) == answer
            observe(exe, image, name, stale, hit, answer)
        assert digest(folder/"0.obc") == digest(folder/"1.obc")
    print("여러 원문과 잠금 ·", len(plans), "사례, 패키지 재사용·재검사와 실제 인계·읽기·닫기 대조")


def view(report):
    return ReaderView(json.dumps(report, ensure_ascii=False).encode())


def expired_scope(suite):
    exe, home = suite.exe, suite.home
    sample = ROOT/"examples/files/구역만료.omni"
    text = sample.read_text(encoding="utf8")
    middle = text.index("2 함수")
    first = save(home/"발급.omni", text[:middle])
    last = save(home/"사용.omni", text[middle:])
    flags = ["--source", last]
    report = checked(exe, first, flags, ["2", "--app-file", last.name], last)
    hit, = report["findings"]
    scope, = hit["scopeExits"]
    assert scope["body"]["appFile"] == scope["acquire"]["appFile"] == first.name
    assert scope["acquire"]["path"] == "1-3"
    assert scope["site"]["appFile"] == hit["use"]["appFile"] == last.name
    assert last.read_bytes()[hit["startByte"]:hit["endByte"]].decode() == "옛표"
    image = home/"구역.obc"
    run(exe, "build", first, image, *flags, "--expect-inputs", report["inputKey"])
    trace = run(exe, "trace-files", image, "--effects", "주함수", "--read-file", DATA)
    events = list(map(json.loads, trace.splitlines()))
    sites = {r["site"]: r for r in events if r["event"] == "site"}
    opened, closed, read = [r for r in events if r["event"] in ("file-open", "file-close", "file-read")]
    assert opened["nextReader"] == closed["reader"] == read["reader"] and read["code"] == "expired"
    for op, location in ((opened, scope["acquire"]), (read, hit["use"])):
        assert all(sites[op["site"]][k] == location[k] for k in ("unit", "path", "appFile"))
    print("구역 만료 · 다른 원문의 발급과 사용 위치, 닫힌 표와 옛표의 실제 읽기 대조")


def listed_scope(suite):
    # Extract a calculation used on the expired-reader path, once in the
    # entry source and once in a module assigned by the app input list.
    text = (ROOT/"examples/files/구역만료.omni").read_text(encoding="utf8")
    helper = "3 함수 설명\n3-1 입력 사유 종류:글자\n3-2 출력 글자\n3-3 반환 사유\n"
    home, exe = suite.home, suite.exe
    run(exe, "review-readers", "--inputs", error="E_ARGUMENT")
    save(home/"문구.omni", helper)
    for title, module, flags in (("원문 단독", "", ["--app-file", "동작.omni"]),
                                 ("목록 단독", "", []), ("목록 모듈", "표시::", [])):
        call = module + "설명"
        entry = text.replace("실패(파일.오류코드(오류값))", f"실패({call}(사유:파일.오류코드(오류값)))")
        save(home/"동작.omni", entry if module else entry + "\n" + helper)
        listed = save(home/"만료.omapp", "omnis-inputs/1\nsource 동작.omni\n" +
                      ("module 표시 문구.omni\n" if module else ""))
        _, report = suite.edit(title, home/"동작.omni" if flags else listed, "extract", call, "@return", "알림", *flags,
                               "--task-case", "주함수", "file:자료", "--task-file", "자료", DATA)
        check, = report["change"]["readerChecks"]
        assert check["entry"] == "주함수" and check["findings"] == 1
        assert [r["value"] for r in report["results"]] == ['실패("expired")'] * 2
    print("입력 목록 읽기표 · 단독 원문과 목록 모듈에서 함수 분리 후 구역 만료 위치와 실패 보존")


def choices(suite):
    home, exe = suite.home, suite.exe
    first, second, last = [home/(key+".omni") for key in ("계산", "시작", "도움")]
    # Two different roots at path 4, both in source unit zero.
    whole = dynamic("swap", "numbers", (1, 2))
    at, start = whole.index("5 function"), whole.index("4 function")
    worker = re.sub(r"(?m)^1(?=[- ])", "4", whole[:at])
    save(first, worker.replace("\n", "\r\n"))
    save(second, whole[start:])
    save(last, whole[at:start])
    flags = ["--source", second, "--source", last]
    select = ["4", "--app-file", second.name]
    report = checked(exe, first, flags, select, second, last)
    args = ["review-readers", first]
    assert report["selected"]["name"] == "middle" and verdict(report) == "conditional"
    hit, = report["conditional"]
    assert hit["use"]["appFile"] == hit["binding"]["appFile"] == first.name
    assert hit["transfers"][0]["site"]["appFile"] == second.name
    assert first.read_bytes()[hit["startByte"]:hit["endByte"]] == b"first"
    alt = review(exe, *args, "4", "--app-file", first.name, *flags)
    assert alt["selected"]["name"] == "pick" and alt["selected"]["appFile"] == first.name
    assert alt["inputKey"] == report["inputKey"]
    summary = view(report).overview()
    assert summary["inputKey"] == report["inputKey"] and summary["selected"]["appFile"] == second.name
    assert summary["conditional"][0]["use"]["appFile"] == first.name
    assert view(report).detail(summary["report"], "conditional", 0) == hit
    try:
        view(alt).detail(summary["report"], "conditional", 0)
    except ValueError as exc:
        assert "changed" in str(exc)
    else:
        raise AssertionError("a row from a different selection was reused")
    whole_report = review(exe, *args, *flags)
    assert whole_report["selected"] is None and hit in whole_report["conditional"]
    assert view(whole_report).overview()["selected"] is None

    key = ["--expect-inputs", report["inputKey"]]
    image = home/"choices.obc"
    run(exe, "build", first, image, *flags, *key)
    data = home/"choice.bin"
    answers = set()
    for payload in (b"AA", b"AB", b"BA", b"BB"):
        data.write_bytes(payload)
        result = run(exe, "run", image, "--read-file", data)
        answers.add(result)
        events = list(map(json.loads, run(exe, "trace-files", image, "--effects", "--read-file", data).splitlines()))
        sites = {r["site"]: r for r in events if r["event"] == "site"}
        for op, place in [("file-move", hit["transfers"][0]["site"]), ("file-read", hit["use"])]:
            event = [e for e in events if e["event"] == op][-1]
            assert all(sites[event["site"]][k] == place[k] for k in ("appFile", "unit", "path"))
        assert (event.get("code") == "expired") == ("expired" in result)
    assert answers == {'성공(성공("expired"))', '성공(성공("read"))'}

    run(exe, *args, "4", *flags, error="E_ID")
    run(exe, *args, "4", "--app-file", last.name, *flags, error="E_ID")
    run(exe, *args, "4-1", "--app-file", second.name, *flags, error="E_VIEW")
    run(exe, *args, "--app-file", second.name, *flags, error="E_ARGUMENT")
    run(exe, *args, *select, *flags, "--app-file", first.name, error="E_ARGUMENT")
    run(exe, *args, *select, *flags, "--source", first, error="E_SOURCE")
    run(exe, *args, *select, *flags, "--source", error="E_ARGUMENT")
    run(exe, *args, *select, *flags, "--recheck-libraries", error="E_ARGUMENT")
    run(exe, *args, *select, *flags, *key, *key, error="E_ARGUMENT")
    run(exe, *args, *select, *flags, *key, "--lock", "unexpected", error="E_INPUT_LOCK")
    run(exe, *args, *select, *flags[2:], *flags[:2], *key, error="E_INPUT_SOURCE")
    renamed = save(home/"renamed.omni", whole[at:start])
    run(exe, *args, *select, *flags[:-1], renamed, *key, error="E_INPUT_SOURCE")
    save(last, whole[at:start]+"\n")
    run(exe, *args, *select, *flags, *key, error="E_INPUT_SOURCE")
    assert review(exe, *args, *select, *flags)["inputKey"] != key[1]
    print("같은 4번 함수 · 파일로 두 선언 구별, 하나의 실행 파일에서 정상·만료 관찰, 순서·이름·내용 변경 거절")


def pinned(suite):
    home, exe = suite.home, suite.exe
    for n in (1, 2, 4294967298):
        helper, app = program("read", n)
        key = "app-reader"
        focus = fixed_id(key+"/1/4")
        src = save(home/"whole.omni", pin(helper+app, key, 1, True))
        single = review(exe, "review-readers", src, "4")
        package = home/f"saved{n}.ons"
        run(exe, "pack", package, src)
        stored = review(exe, "review-readers", package, focus)
        first = save(home/"helper.omni", pin(helper, key, 1, True))
        caller, entry = split(home, pin(app, key, 1, False))
        origins = {i: p.name for p in (first, caller, entry)
                   for i in re.findall(r'@id:"([^"]+)"', p.read_text(encoding="utf8"))}
        flags = ["--source", caller, "--source", entry]
        report = checked(exe, first, flags, [focus], caller, entry)
        compare(report, single, origins)
        assert report["selected"]["id"] == stored["selected"]["id"] == focus
        assert report["selected"]["appFile"] == caller.name
        assert verdict(report) == verdict(stored)
        run(exe, "review-readers", first, focus, "--app-file", first.name, *flags, error="E_ID")
        if n == 4294967298:
            assert view(report).overview()["unexpandedLoops"] == stored["unexpandedLoops"] == 1
            continue
        assert not report.get("unexpandedLoops") and verdict(report) == ("definite" if n == 2 else "clear")
        hit = report["findings"][0] if n == 2 else None
        if hit:
            other, = stored["findings"]
            assert other["use"]["id"] == hit["use"]["id"]
            assert other["transfers"][0]["site"]["id"] == hit["transfers"][0]["site"]["id"]
        image = home/f"raw{n}.obc"
        run(exe, "build", first, image, *flags, "--expect-inputs", report["inputKey"])
        answer = '성공(성공("expired"))' if n == 2 else '성공(성공("read"))'
        observe(exe, image, "pinned", n == 2, hit, answer)
    recursive = save(home/"recursive.omni", fn(1, "recur", SRC, REPLY, ["return recur(src:src)"]))
    report = review(exe, "review-readers", recursive, "1", "--app-file", recursive.name, "--source", first)
    assert view(report).overview()["unexpandedCalls"] == 1
    print("읽기표 판정 · 단일 원문·세 원문·저장본의 고정 ID 대조, 미분석 호출·반복 표시")


def coverage_limits(suite):
    exe, home = suite.exe, suite.home

    def inspect_limits(program):
        src = save(home/"분석한계.omni", program)
        report = review(exe, "review-readers", src, "1")
        return report

    rec = "recur(src:src)"
    events = inspect_limits(fn(1, "recur", SRC, "integer", [f"return {rec}+{rec}"]))
    assert events["unexpandedCalls"] == 2
    assert [(x["reason"], x["path"][-1]["index"]) for x in events["limits"]] == [
        ("recursion", 0), ("recursion", 1)]
    repeated = inspect_limits(fn(1, "recur", SRC, "integer", [
        loop("times count:4", f"const v value:{rec}"), "return 0"]))
    row, = repeated["limits"]
    assert row["count"] == repeated["unexpandedCalls"] == 4
    # Even if the final call is the same, its two callers must be distinguishable.
    via = fn(1, "outer", SRC, "integer", [f"return {rec}+{rec}"])
    via += fn(2, "recur", SRC, "integer", [f"return {rec}"])
    rows = inspect_limits(via)["limits"]
    assert rows[0]["path"][-1] == rows[1]["path"][-1]
    assert [hit["path"][0]["index"] for hit in rows] == [0, 1]

    # Exhaust the two work budgets independently with shallow, bounded trees.
    body = [f"const x{i} value:{i}" for i in range(12)] + ["return 0"]
    driver = loop("times count:64", loop("times count:64", "const val value:step(src:src)"))
    sample = fn(1, "driver", SRC, "integer", [driver, "return 0"]) + fn(2, "step", SRC, "integer", body)
    calls = inspect_limits(sample)
    cut, = calls["limits"]
    assert cut["reason"] == "call-budget" and 1 < cut["count"] == calls["unexpandedCalls"]
    assert "unexpandedLoops" not in calls
    nested = "const value2 value:1"
    for _ in range(3):
        nested = loop("times count:64", nested)
    flag = fn(2, "flag", [], "boolean", ["return true"])
    for reason, controls in [
        ("loop-budget", [nested]),
        ("loop-control", [loop("times count:5", "break")]),
        ("loop-bound", [loop("times count:num", "const v value:1")]),
        ("loop-visits", [loop("times count:65", "const v value:1")]),
        ("loop-choice", ["var count type:integer value:1", two_choices(2, 3),
                         loop("times count:count", "const v value:1")]),
    ]:
        code = fn(1, "driver", [*SRC, ("num", "integer")], "integer", [*controls, "return 0"])
        report = inspect_limits(code + flag)
        assert "unexpandedCalls" not in report and {r["reason"] for r in report["limits"]} == {reason}
        assert sum(r["count"] for r in report["limits"]) == report["unexpandedLoops"]
        assert all(r["path"][-1]["site"]["kind"] == "loop" for r in report["limits"])
    # This diagnostic-only input never runs. A truncated list must say so.
    many = [f"const a{i} value:{rec}" for i in range(513)]
    many = inspect_limits(fn(1, "recur", SRC, "integer", many + ["return 0"]))
    assert len(many["limits"]) == 512 and many["unexpandedCalls"] == 513
    assert view(many).overview()["omittedLimits"] == 1
    print("분석 한계 · 호출·반복의 원인 8종, 문장 안의 순서, 같은 대상의 두 경로와 상세 기록 한도 확인")


def moved_limits(suite):
    # Moving the loop into a new implementation changes file-local numbers
    # and inserts a forwarding call. The loop and reader grant are the same.
    home, exe = suite.home, suite.exe
    sample = (ROOT/"examples/files/구역만료.omni").read_text(encoding="utf8")
    source = sample[sample.index("2 함수"):].replace("파일준비(원본:원본)", "fetch(src:원본,unused:0)")
    app = save(home/"호출부.omni", source)
    worker = save(home/"전달부.omni", fn(1, "fetch", [*SRC, ("unused", "integer")], REPLY, [
        loop("times count:65", "const v value:1"), "return file.open_read(src)"]))
    edit = [app, "signature", "fetch", "forward", "--source", worker, "--drop", "unused",
            "--task-case", "주함수", "file:자료", "--task-file", "자료", DATA]
    dest, report = suite.edit("반복 이동", *edit)
    check, = report["change"]["readerChecks"]
    assert check["unexpandedLoops"] == check["findings"] == 1
    assert all(row["value"] == '실패("expired")' for row in report["results"])
    for folder, address in [(home, "1-4"), (dest, "2-3")]:
        data = review(exe, "review-readers", folder/app.name, "2", "--app-file", app.name,
                      "--source", folder/worker.name)
        last = data["limits"][0]["path"][-1]
        assert last["site"]["path"] == address and last["site"]["appFile"] == worker.name

    class ChangedRoute(refactor.Project):
        def run(self, *cmd, **kwargs):
            data = super().run(*cmd, **kwargs)
            if cmd[0] == "review-readers" and cmd[1].parent == self.after:
                data["limits"][0]["path"][0]["index"] += 1
            return data

    class PartialReport(refactor.Project):
        def run(self, *cmd, **kwargs):
            data = super().run(*cmd, **kwargs)
            if cmd[0] == "review-readers" and cmd[1].parent == self.after:
                data.pop("limits")
                data["omittedLimits"] = 1
            return data

    reject(suite, ChangedRoute, edit, "E_READER_SCOPE", "loop-visits", "전달부.omni 2-3")
    reject(suite, PartialReport, edit, "E_READER_SCOPE", "상세 기록")
    print("미분석 경로 이동 · 전달 함수를 거친 동일 반복 허용, 다른 호출과 부분 기록 거절")


def linked_limits(suite):
    exe, home = suite.exe, suite.home
    label = "limits/linked"
    client, lock, lib = locked(exe, home, label, *program("read", 4294967298))
    first, last = split(home, client.read_text(encoding="utf8"))
    focus = fixed_id(label + "/1/4")
    args = ["review-readers", first, focus, "--source", last, "--lock", lock, "--library", lib]
    raw = review(exe, *args)
    assert raw == review(exe, *args, "--recheck-libraries")
    row, = raw["limits"]
    assert row["path"][0]["site"]["appFile"] == first.name
    assert row["path"][-1]["site"]["unit"] == 1 and row["path"][-1]["site"]["id"]
    compact = view(raw)
    overview = compact.overview()
    assert overview["limits"][0]["site"]["unit"] == 1
    assert compact.detail(overview["report"], "limits", 0) == row
    print("연결된 검사 범위 · 앱에서 패키지로 이어진 경로, 재사용과 재검사 비교")


def cleanup_evidence(suite):
    from check_reader_handoff import DATA as sample, cleanup_order
    folder = suite.home/"cleanup"
    folder.mkdir()
    exe = suite.exe
    source = cleanup_order(True, True, True)
    key = "order"
    helper, app = split(folder, pin(source, key, 1, True))
    selection = [fixed_id(key + "/1/9")]
    flags = ["--source", helper]
    report = checked(exe, app, flags, selection, helper)
    row, = report["findings"]
    proof, = row["cleanupOrder"]
    assert proof["register"]["appFile"] == app.name and proof["acquire"]["appFile"] == helper.name
    compact = view(report)
    overview = compact.overview()
    assert overview["findings"][0]["cleanupOrder"][0]["path"] == proof["register"]["path"]
    assert compact.detail(overview["report"], "findings", 0) == row

    # Passing through a single-return wrapper preserves a direct argument
    # even if the signature moves that endpoint to a different position.
    for name, order in (("inspect", ["t", "src", "closed"]), ("worker", ["dst", "gate", "src"])):
        edit = [app, "signature", name, "forward", "--order", *order, *flags,
                "--task-case", "main", "file:input", "--task-file", "input", sample]
        _, info = suite.edit("cleanup-" + name, *edit)
        check, = info["change"]["readerChecks"]
        assert check["findings"] == 1 and not check.get("unresolvedOrders")

    class WrongRegistration(refactor.Project):
        def run(self, *cmd, **kwargs):
            data = super().run(*cmd, **kwargs)
            if cmd[0] == "review-readers" and cmd[1].parent == self.after:
                evidence, = data["findings"][0]["cleanupOrder"]
                evidence["register"] = evidence["launch"]
            return data

    reject(suite, WrongRegistration, edit, "E_READER_CHANGE")
    # Successful receipt does not constrain the order when the parent
    # could already send. Arming a channel never proves receipt either.
    gate = "task.cleanup(inspect(src:src,t:h,closed:true))"
    send = "channel.send(channel.sender(gate),true)"
    earlier = source.replace(gate, "PLACE").replace(send, gate).replace("PLACE", send)
    for program in (earlier, source.replace("channel.receive(gate)", "channel.arm(gate)")):
        helper, app = split(folder, pin(program, key, 1, True))
        data = checked(exe, app, flags, selection, helper)
        assert not data["findings"] and not data["conditional"]
        assert view(data).overview()["unresolvedOrders"] == data["unresolvedOrders"] == 1
        limit, = data["limits"]
        assert limit["reason"] == "cleanup-order" and limit["path"][-1]["target"]["name"] == "inspect"
    print("정리 순서 · 두 앱 원문에서 인계·읽기·정리 위치 확인, 입력 순서 변경 2건 보존, 근거 변조 거절, 순서 미확인 2건 구분")


def forwarding_limits(suite):
    source = suite.home/"limits-delegation.omni"

    def inspect(chain):
        return review(suite.exe, "review-readers", save(source, chain), "1")

    def link(i, callee, before=()):
        return fn(i, f"link{i}", SRC, "integer", [*before, f"return link{callee}(src:src)"])

    plain = "".join(link(i, i+1) for i in range(1, 20))
    cycle, = inspect(plain+link(20, 4))["limits"]
    assert cycle["reason"] == "recursion"
    assert [edge["target"]["name"] for edge in cycle["path"]] == [f"link{i}" for i in range(2, 21)]+["link4"]
    work = "".join(link(i, i+1, ["const marker value:1"]) for i in range(1, 20))
    leaf = fn(20, "link20", SRC, "integer", ["return 0"])
    deep, = inspect(work+leaf)["limits"]
    assert deep["reason"] == "call-depth" and deep["path"][-1]["target"]["name"] == "link14"
    # A long straight path still draws on the same total call budget.
    driver = loop("times count:64", loop("times count:64", "const value2 value:link2(src:src)"))
    code = fn(1, "driver", SRC, "integer", [driver, "return 0"])
    budget = inspect(code + "".join(link(i, i+1) for i in range(2, 20)) + leaf)
    assert all(row["reason"] == "call-budget" for row in budget["limits"])
    assert 1 < budget["unexpandedCalls"] == sum(row["count"] for row in budget["limits"])
    assert "unexpandedLoops" not in budget


def document_diagnostics(suite, depth, caller, functions):
    # The same reader and wrapper, as one unpinned source, a package and
    # a locked application using that package. Both task schedules end alike.
    root = suite.home/f"depth{depth}"
    root.mkdir()
    entry = ["--task-case", "주함수", "file:원본", "--task-file", "원본", DATA]
    source = save(root/"single.omni", append_driver(functions, caller))
    exported = re.sub(r"^(\d+ function fetch\d+)$", r"\1 module:Read visibility:public", functions, flags=re.M)
    library = save(root/"module.omni", append_driver(exported, caller.replace("fetch1(", "Read::fetch1(")))
    package = root/"reader.ons"
    run(suite.exe, "pack", package, library)
    app = save(root/"app.omni", caller.replace("fetch1(", "A::fetch1("))
    run(suite.exe, "lock", root/"app.lock", package, "Read", "A")
    both = ["--workspace", root, "--app-task-case", package.name, "주함수", "file:원본"]
    baseline = tree(root)
    for path, prefix, extra in [(source, "", []), (package, "Read::", []), (app, "A::", both)]:
        args = [path, "signature", prefix+"fetch1", "forward", "--drop", "unused", *entry, *extra]
        label = f"check-{depth}-{path.name}"
        if depth > 13:
            suite.edit(label, *args, error="E_READER_SCOPE")
            continue
        _, report = suite.edit(label, *args)
        expected = [dict(entry="주함수", findings=1, conditional=0, unexpandedCalls=0, unexpandedLoops=0)]
        assert report["change"]["readerChecks"] == expected
        assert [r["value"] for r in report["results"]] == ['실패("expired")'] * 2
        if extra:
            assert report["change"]["consumerChecks"][package.name]["readerChecks"] == expected

            if depth != 11:
                continue

            class WrongRevision(refactor.Project):
                def run(self, *cmd, **opts):
                    data = super().run(*cmd, **opts)
                    if cmd[0] == "review-readers-linked":
                        data["units"][1]["revision"] = "0"*64
                    return data

            reject(suite, WrongRevision, args, "E_READER")
    assert tree(root) == baseline


def preserve_diagnostics(suite):
    # A wrapper may cross the analyzer's call-depth boundary even when
    # both programs still return the same error with the same file events.
    exe, home = suite.exe, suite.home
    text = (ROOT/"examples/files/구역만료.omni").read_text(encoding="utf8")
    caller = text[text.index("2 함수"):].replace("파일준비(원본:원본)", "fetch1(src:원본,unused:0)")
    app = home/"만료.omni"
    worker = home/"발급단계.omni"
    edit = [app, "signature", "fetch1", "forward", "--source", worker, "--drop", "unused",
            "--task-case", "주함수", "file:원본", "--task-file", "원본", DATA]
    for depth in (11, 12, 13, 64, 65):
        inputs = [*SRC, ("unused", "integer")]
        driver, first = caller, "return fetch2(src:src)"
        if depth >= 64:
            # Keep the tested execution short at the path limit. Both arms
            # matter statically even though the example takes the short one.
            inputs.append(("deep", "boolean"))
            driver = caller.replace("unused:0", "unused:0,deep:false")
            first = ("if deep\n@-1 then\n@-1-1 return fetch2(src:src)"
                     "\n@-2 else\n@-2-1 return file.open_read(src)")
        chain = [fn(1, "fetch1", inputs, REPLY, [first])]
        chain.extend(fn(i, f"fetch{i}", SRC, REPLY, [f"return fetch{i+1}(src:src)"])
                     for i in range(2, depth))
        functions = "".join(chain)+fn(depth, f"fetch{depth}", SRC, REPLY, ["return file.open_read(src)"])
        save(app, driver)
        save(worker, functions)
        document_diagnostics(suite, depth, driver, functions)
        original = review(exe, "review-readers", app, "2", "--app-file", app.name, "--source", worker)
        if depth == 65:
            # There is already a gap. The wrapper shifts it from fetch65 to
            # fetch64, leaving both the diagnostic and the skip totals equal.
            def partial(data):
                # The short arm opens locally. The other arm goes past the
                # path limit, so expiry is possible but not established.
                assert not data["findings"] and data["unexpandedCalls"] == 1
                warning, = data["conditional"]
                assert warning["use"]["path"] == "2-3-2-1-2-1"
                exit_site, = warning["scopeExits"]
                assert exit_site["operation"] == "file.open_read"
                cut, = data["limits"]
                assert cut["reason"] == "call-depth" and len(cut["path"]) == 65
                return cut

            previous = partial(original)
            assert previous["path"][-1]["target"]["name"] == "fetch65"
            assert previous["path"][-1]["site"]["path"] == "64-3"

            class Capture(refactor.Project):
                def run(self, *cmd, **options):
                    data = super().run(*cmd, **options)
                    if cmd[0] == "review-readers" and cmd[1].parent == self.after:
                        current = partial(data)
                        assert current["path"][-1]["target"]["name"] == "fetch64"
                        assert current["path"][-1]["site"]["path"] == "63-3"
                    return data

            reject(suite, Capture, edit, "E_READER_SCOPE", "발급단계.omni 63-3", "call-depth")
            print("미분석 호출 1건 유지 · fetch65에서 fetch64로 검사 범위가 축소되면 저장 거절")
            continue
        assert verdict(original) == "definite" and not original.get("unexpandedCalls")
        if depth < 64:
            assert original["findings"][0]["scopeExits"][0]["acquire"]["path"] == f"{depth}-3"
            _, report = suite.edit(f"진단 유지{depth}", *edit)
            assert all(row["value"] == '실패("expired")' for row in report["results"])
            assert report["change"]["readerChecks"] == [
                dict(entry="주함수", findings=1, conditional=0, unexpandedCalls=0, unexpandedLoops=0)]

            if depth != 13:
                continue

            class WrongUse(refactor.Project):
                def run(self, *cmd, **opts):
                    data = super().run(*cmd, **opts)
                    if cmd[0] == "review-readers" and cmd[1].parent == self.after:
                        hit, = data["findings"]
                        hit["use"] = hit["scopeExits"][0]["site"]
                    return data

            reject(suite, WrongUse, edit, "E_READER_CHANGE")
        else:
            suite.edit("진단 누락", *edit, error="E_READER_SCOPE")
    print("읽기표 전달 · 11~13단계의 만료 위치 보존, 경로 한도에서 진단이 줄거나 미분석 위치가 바뀌면 거절")
    print("단일 원문·패키지·연결 앱 · 서로 다른 판본의 진단과 검사 범위 축소 거절")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory(prefix="om-app-reader-") as tmp:
        suite = Suite(Path(tmp), args.exe.absolute())
        expired_scope(suite)
        listed_scope(suite)
        choices(suite)
        pinned(suite)
        cleanup_evidence(suite)
        linked(suite)
        forwarding_limits(suite)
        preserve_diagnostics(suite)
        coverage_limits(suite)
        moved_limits(suite)
        linked_limits(suite)
