"""Scope cleanup through the public source, package, and bytecode interfaces."""
import json
import tempfile
from pathlib import Path

from source_fixture import pin
from test_task_scopes import EXE, ISSUES, ROOT, START, WORK, cli, digest, func, handle_wait


SAMPLE = ROOT / "examples/tasks/정리순서.omni"
WAIT = "result<integer,task_reason<task.start_error>>"
TERMINAL = {"done", "failed", "resource", "child-failed", "cancelled"}
CLOSE = '1 function close\n1-1 input marker type:text\n1-2 output result<boolean,text>\n1-3 return err(marker)\n'
REGISTER = 'const accepted value:propagate(task.cleanup(close(marker:"A")))'
SLOW = [f"const step{k} value:{k}" for k in range(48)]


def check_trace(events):
    owner, pending, running, ended = {}, {}, set(), set()
    scopes, closing, protected = set(), set(), set()
    for event in events[:-1]:
        op, actor, target = (event[k] for k in ("event", "actor", "ticket"))
        if op in ("start", "cleanup-register"):
            assert target not in owner and actor not in ended
            parent = actor if actor in scopes else owner.get(actor, 0)
            owner[target] = parent
            if op == "cleanup-register":
                assert parent in scopes
                protected.add(target)
                pending.setdefault(parent, []).append(target)
            else:
                running.add(target)
        elif op == "scope-open":
            assert owner[target] == actor
            scopes.add(target)
        elif op == "cleanup-run":
            assert actor in closing and target == pending[actor].pop()
            assert not any(owner[k] == actor for k in running)
            scopes.add(target)
            running.add(target)
        elif op == "scope-close":
            assert target in scopes and target not in closing
            closing.add(target)
        elif op == "cancel":
            assert target in running and target not in protected
        elif op in TERMINAL:
            assert target in running and target not in ended
            assert not pending.get(target) and not any(owner[k] == target for k in running)
            if target in scopes:
                assert target in closing
            running.remove(target)
            ended.add(target)
        elif op in ("read", "park"):
            assert (target in ended) == (op == "read")
        else:
            raise AssertionError(event)
    assert ended == set(owner) and not running and not any(pending.values())
    assert events[-1]["started"] == len(owner)


def group(lines):
    return func(3, "body", "result<integer,task.start_error>", lines)


def main_program(result=WAIT, extra=(), fuel="", final="return ok(task.wait(g))"):
    return func(4, "main", f"result<{result},{START}>", [
        f"const g value:propagate(task.scope(body(){fuel}))", *extra, final])


def suite(tmp):
    cases = {}

    def verify(name, source, want):
        work = tmp / name
        work.mkdir()
        source_file, package, binary = (work / n for n in ("source.omni", "package.ons", "image.obc"))
        source_file.write_bytes(pin(source, "cleanup/" + name, 0, True).encode())
        cli("pack", package, source_file)
        cli("build", package, binary)
        cli("check", binary)
        assert binary.read_bytes()[8] == 10
        outputs = [cli(cmd, src) for cmd, src in (("run", source_file), ("run-ir", source_file),
                                                   ("run", package), ("run", binary))]
        assert outputs == [want] * 4, (name, outputs, want)
        traces = [[json.loads(s) for s in cli("trace-tasks", path).splitlines()]
                  for path in (source_file, package, binary)]
        assert traces[0] == traces[1] == traces[2]
        check_trace(traces[0])
        cases[name] = {"value": want, "trace": traces[0], "source_sha256": digest(source_file.read_bytes()),
                       "bytecode_sha256": digest(binary.read_bytes())}
        return [(e["event"], e["ticket"]) for e in traces[0][:-1]]

    def report(extra=()):
        return main_program(ISSUES, extra, final=handle_wait("g", "ok(task.issues(g))"))

    sample_report = '성공(있음([정리문제(3, 실행실패("나중에 받은 자원")), 정리문제(2, 실행실패("먼저 받은 자원"))]))'
    verify("example", SAMPLE.read_text(encoding="utf8"), sample_report)
    both = group([REGISTER, "const refuse value:propagate(task.start(close(marker:\"unused\"),-1))",
                  "return ok(99)"])
    verify("primary-error", CLOSE + both + main_program(), "성공(실패(실행실패(잘못된예산)))")
    first_issue = '성공(있음([정리문제(2, 실행실패("A"))]))'
    verify("secondary-error", CLOSE + both + report(), first_issue)
    ok = CLOSE.replace("return err(marker)", "return ok(true)")
    verify("normal", ok + group([REGISTER, "return ok(99)"]) + main_program(), "성공(성공(99))")
    verify("outside-scope", CLOSE + func(4, "main", "result<boolean,task.start_error>",
           ['return task.cleanup(close(marker:"unused"))']), "실패(정리구역없음)")
    verify("invalid-budget", CLOSE + group([REGISTER.replace('"))', '"),-1)'), "return ok(99)"])
           + main_program(), "성공(실패(실행실패(잘못된예산)))")
    verify("zero-cleanup-fuel", CLOSE + group([REGISTER.replace('"))', '"),0)'), "return ok(99)"])
           + report(), "성공(있음([정리문제(2, 작업중단(자원중단))]))")
    verify("owner-exhausted", CLOSE + group([REGISTER, *SLOW, "return ok(99)"]) + report().replace("scope(body())","scope(body(),32)"), first_issue)
    cancel = [*SLOW, "const changed value:task.cancel(g)"]
    worker = WORK.replace("1-", "7-").replace("1 function", "7 function")
    child = 'const w value:propagate(task.start(work(n:500)))'
    events = verify("cancel-before-cleanup", CLOSE + worker + group([REGISTER, child, *SLOW, *[
        f"const extra{k} value:{k}" for k in range(96)], "return ok(5)"]) + report(cancel),
        '성공(있음([작업문제(3, 작업중단(취소)), 정리문제(2, 실행실패("A"))]))')
    assert events.index(("cancelled", 3)) < events.index(("cleanup-run", 2)) < events.index(("cancelled", 1))

    long_close = group(["const accepted value:propagate(task.cleanup(work(n:350)))", "return ok(4)"])
    events = verify("cancel-during-cleanup", worker + long_close + main_program(extra=cancel), "성공(실패(작업중단(취소)))")
    assert events.index(("cleanup-run", 2)) < events.index(("cancel", 1)) < events.index(("done", 2))
    # A cleanup may itself own children and registrations. The next older
    # callback starts only after this entire subtree has finished.
    nested = func(5, "nested", "result<integer,task.start_error>", [
        'const w value:propagate(task.start(work(n:20)))', REGISTER, 'return ok(6)'])
    events = verify("nested", CLOSE + worker + nested + group([
        REGISTER, 'const later value:propagate(task.cleanup(nested()))', 'return ok(5)']) + report(),
        '성공(있음([정리문제(3, 작업중단(하위작업실패)), 정리문제(2, 실행실패("A"))]))')
    assert events.index(("done", 4)) < events.index(("cleanup-run", 5)) < events.index(("child-failed", 3)) < events.index(("cleanup-run", 2))
    # A plain child can register in its nearest scope even after the scope body returned.
    child_body = func(5, "helper", "result<integer,task.start_error>", [*SLOW, REGISTER, "return ok(12)"])
    events = verify("inherited", CLOSE + child_body + group(["const x value:propagate(task.start(helper()))", "return ok(11)"]) + report(),
                    '성공(있음([정리문제(3, 실행실패("A"))]))')
    assert events.index(("scope-close", 1)) < events.index(("cleanup-register", 3)) < events.index(("done", 2)) < events.index(("cleanup-run", 3))
    capture = group(['var marker type:text value:"old"', REGISTER.replace('"A"', "marker"),
                     'set target:marker value:"new"', "return ok(5)"])
    verify("capture", CLOSE + capture + report(), first_issue.replace('"A"', '"old"'))
    store_list = ("1 function preserve\n1-1 input xs type:list<integer>\n"
                  "1-2 output result<boolean,list<integer>>\n1-3 return err(xs)\n")
    captured = group(["var xs type:list<integer> value:list<integer>.of(4)",
                      "set target:xs value:list.append(xs,8)",
                      "const stored value:propagate(task.cleanup(preserve(xs:xs)))",
                      "set target:xs value:list<integer>.of(77)", *SLOW, "return ok(0)"])
    verify("heap-capture", store_list + captured + report(), "성공(있음([정리문제(2, 실행실패([4, 8]))]))")
    # Each ordinary call shares this machine. Entering depth 64 is legal,
    # entering 65 reports resource interruption and still releases the scope.
    recursive = ("1 function recurse\n1-1 input n type:integer\n1-2 output result<boolean,text>\n"
                 "1-3 if value:(n > 0)\n1-3-1 then\n1-3-1-1 return recurse(n:n-1)\n"
                 "1-3-2 else\n1-3-2-1 return ok(true)\n")
    for n, expected in ((63,"성공(있음([]))"), (64,"성공(있음([정리문제(2, 작업중단(자원중단))]))")):
        verify("depth-" + str(n+1), recursive + group([
            f"const reserved value:propagate(task.cleanup(recurse(n:{n})))", "return ok(0)"]) + report(), expected)
    ordered = group(["loop mode:times count:80\n@-1 " + REGISTER, "return ok(6)"])
    events = verify("full", ok + ordered + main_program(), "성공(실패(실행실패(시작공간부족)))")
    assert [k for op, k in events if op == "cleanup-run"] == list(range(64, 1, -1))

    classify = (
        "8 function classify\n8-1 input faults type:" + ISSUES + "\n8-2 output boolean\n"
        "8-3 대조 값:faults\n8-3-1 경우 패턴:없음\n8-3-1-1 return false\n"
        "8-3-2 경우 패턴:있음(items)\n8-3-2-1 대조 값:list.at(items,1)\n"
        "8-3-2-1-1 경우 패턴:없음\n8-3-2-1-1-1 return false\n"
        "8-3-2-1-2 경우 패턴:있음(problem)\n8-3-2-1-2-1 return task.is_cleanup(problem)\n")
    query = main_program("boolean", final=handle_wait("g", "ok(classify(faults:task.issues(g)))"))
    verify("classify-cleanup", CLOSE + group([REGISTER, "return ok(5)"]) + classify + query, "성공(참)")
    verify("classify-child", CLOSE + group(['const child value:propagate(task.start(close(marker:"x")))', "return ok(5)"])
           + classify + query, "성공(거짓)")
    for typ, answer in (("text", '있음(실행실패("A"))'), ("integer", "없음")):
        out = f"option<task_reason<{typ}>>"
        lookup = classify.replace("output boolean", "output " + out).replace("return false", "return " + out + ".none()")
        lookup = lookup.replace("task.is_cleanup(problem)", f"task.reason<{typ}>(problem)")
        entry = main_program(out, final=handle_wait("g", "ok(classify(faults:task.issues(g)))"))
        verify("reason-" + typ, CLOSE + group([REGISTER, "return ok(5)"]) + lookup + entry, f"성공({answer})")
    lookup = classify.replace("output boolean", "output " + ISSUES).replace("return false", "return " + ISSUES + ".none()")
    lookup = lookup.replace("task.is_cleanup(problem)", "task.issues(problem)")
    entry = main_program(ISSUES, final=handle_wait("g", "ok(classify(faults:task.issues(g)))"))
    verify("nested-reason", CLOSE + worker + nested + group([
        'const later value:propagate(task.cleanup(nested()))', 'return ok(5)']) + lookup + entry,
        '성공(있음([정리문제(4, 실행실패("A"))]))')
    revised = [json.loads(line) for line in cli("run-revisions", "main",
               tmp / "classify-cleanup/source.omni", tmp / "classify-cleanup/source.omni").splitlines()]
    assert [row["value"] for row in revised] == ["성공(참)"] * 2 and revised[-1]["reused"] > 0

    views = {}
    package = tmp / "classify-cleanup/package.ons"
    for lang in ("ko", "en", "both"):
        for style in ("compact", "explicit"):
            view = tmp / f"{lang}-{style}.omni"
            again = view.with_suffix(".ons")
            cli("unpack", package, view, "--lang", lang, "--" + style)
            cli("pack", again, view)
            assert again.read_bytes() == package.read_bytes() and cli("run", view) == "성공(참)"
            views[lang + "-" + style] = digest(view.read_bytes())
    image = tmp / "classify-cleanup/image.obc"
    old = ROOT / "output/seed-0.22-2026-12-08/화면닫기.obc"
    for src, profile in ((image, 9), (old, 10)):
        data = bytearray(src.read_bytes()[:-64])
        data[8] = profile
        target = tmp / "wrong-profile.obc"
        target.write_bytes(data + digest(data).encode())
        cli("check", target, error="E_OBC")
    assert cli("run", old) == '성공(실패(실행실패("화면 닫힘")))'
    # The callback is private and reachable only through its registration.
    # An unused declaration before it changes function indices during linking.
    lib = tmp / "library.omni"
    lib.write_text(func(1,"unused","integer",["return 0"]).replace("function unused","function unused module:M")
                   + CLOSE.replace("1 function close","2 function close module:M").replace("1-","2-")
                   + group([REGISTER, "return ok(4)"]).replace("function body","function body module:M visibility:public"), encoding="utf8")
    library, lock, linked = (tmp / n for n in ("library.ons","library.lock","linked.obc"))
    cli("pack", library, lib)
    cli("lock", lock, library, "M", "A")
    entry = tmp / "entry.omni"
    entry.write_text(report().replace("scope(body())", "scope(A::body())"), encoding="utf8")
    cli("link", linked, lock, entry, library)
    cli("verify-link", linked, lock, entry, library)
    assert cli("run", linked) == first_issue and linked.read_bytes()[8] == 10
    legacy = tmp / "legacy.omni"
    legacy.write_text('1 function cleanup\n1-1 input 정리등록 type:integer\n1-2 output integer\n1-3 return 정리등록+1\n'
                      '2 function 정리등록\n2-1 output integer\n2-2 return cleanup(정리등록:8)\n'
                      '3 function main\n3-1 output integer\n3-2 return 정리등록()\n', encoding="utf8")
    legacy_pkg = legacy.with_suffix(".ons")
    cli("pack", legacy_pkg, legacy)
    for lang in ("en", "ko", "both"):
        shown = tmp / ("legacy-" + lang + ".omni")
        cli("unpack", legacy_pkg, shown, "--lang", lang, "--compact")
        assert cli("run", shown) == "9"
    bad = tmp / "bad.omni"
    for fragment, error in [
        (CLOSE.replace("result<boolean,text>", "result<result<boolean,text>,text>") + group([REGISTER,"return ok(0)"]), "E_UNHANDLED"),
        (func(1,"test","boolean",["return task.is_cleanup(true)"]), "E_TASK_TYPE"),
        (func(1,"test","boolean",["return task.cleanup(1)"]), "E_TASK_TYPE")]:
        bad.write_text(fragment, encoding="utf8")
        cli("check", bad, error=error)
    return {"passed": True, "executable_sha256": digest(EXE.read_bytes()), "cases": cases, "views": views,
            "linked_private_callback": first_issue, "legacy_name_views": 3}


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as folder:
        results = suite(Path(folder))
    EXE.with_name(EXE.stem + "-cleanups.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf8")
    print(len(results["cases"]), "cleanup programs and", len(results["views"]), "views")
