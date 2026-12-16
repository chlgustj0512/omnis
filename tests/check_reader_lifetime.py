"""Check reader evidence against real move/read/close events with stable IDs."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from check_refactor import digest, read, run
from check_virt import TARGET
from review_record_reader_evidence import finish
from source_fixture import fixed_id, pin
from test_file_handoff import DATA, branches, programs
from test_files import fn

MOVE = "const fresh value:propagate(file.move_read(original,받을곳))"
SELECT = "var selected type:file.reader value:spare"
SET = "set target:selected value:chosen"
KEEP = "const ignored value:1"
BRANCH = "if isA(propagate(file.byte_at(spare,0)))"
ARRAY = "array<file.reader,2>"
MAKE = ARRAY + ".of(original,spare)"


def pick(expr):
    return branches(expr, ("없음", [KEEP]), ("있음(chosen)", [SET]))


def nested(expr):
    return (branches(expr, ("실패(e)", [KEEP]), ("성공(있음(chosen))", [SET]))
            + "\n@-3 경우 패턴:성공(없음)\n@-3-1 " + KEEP)


def scenarios():
    # Both rights read the same host file. Only one generation expires.
    for name, src, flags in [("original", "original", "x"), ("spare", "spare", "r")]:
        for shape, action in [
            ("option", pick(f"some({src})")),
            ("observation", branches(f"확인({src})", ("미확인(e)", [KEEP]), ("확인(chosen)", [SET]))),
            ("error", branches(f"result<text,file.reader>.err({src})", ("실패(chosen)", [SET]), ("성공(v)", [KEEP]))),
            ("nested", nested(f"result<option<file.reader>,text>.ok(some({src}))")),
            ("nested-bind", pick(f"array.get(array<option<file.reader>,1>.of(some({src})),0)")),
        ]:
            yield f"{shape}-{name}", finish([SELECT, action, MOVE], "selected"), flags

    for pos in (0, 1):
        flags = "rx"[pos]
        for name, value in [
            ("list", f"[original,spare][{pos+1}]"),
            ("append", f"list.at(list.append([original],spare),{pos+1})"),
            ("to-list", f"array.to_list({MAKE})[{pos+1}]"),
            ("array-at", f"array.at({MAKE},{pos})"),
        ]:
            yield f"{name}-{pos}", finish([SELECT, pick(value), MOVE], "selected"), "xr"[pos]
        yield f"array-get-{pos}", finish(["const cells value:" + MAKE, MOVE], f"array.get(cells,{pos})"), "xr"[pos]
        replaced = branches("list.replace(xs,1,spare)", ("없음", [KEEP]),
                            ("있음(edited)", [pick(f"edited[{pos+1}]")]))
        yield f"replace-{pos}", finish(["const xs value:[original,original]", SELECT, replaced, MOVE], "selected"), flags
        converted = branches(ARRAY + ".from_list([original,spare])", ("없음", [KEEP]),
                             ("있음(a)", [f"set target:selected value:array.get(a,{pos})"]))
        yield f"from-list-{pos}", finish([SELECT, converted, MOVE], "selected"), "xr"[pos]

    # Do not make invalid lookups aliases of an arbitrary valid position.
    for name, expr in [("list-zero", "[original][0]"), ("past-end", "[original][2]"),
                       ("array-end", f"array.at({MAKE},2)"),
                       ("huge", "[original][123456789012345678901234567890]")]:
        yield name, finish([SELECT, pick(expr), MOVE], "selected"), "r"
    yield "old-copy", finish(["const xs value:[original]", SELECT,
                              branches("list.replace(xs,1,spare)", ("없음", [KEEP]), ("있음(ys)", [pick("xs[1]")])),
                              MOVE], "selected"), "x"
    yield "new-generation", finish([MOVE, SELECT, pick("some(fresh)")], "selected"), "r"
    yield "alias-index", finish(["const index value:1", "const key value:index",
                                 SELECT, pick("[original,spare][key]"), MOVE], "selected"), "x"
    saved = ["const xs value:[original,spare]", SELECT, pick("xs[1]")]
    yield "saved-move", finish(saved + ["const outcome value:file.move_read(selected,받을곳)",
                                        "const newer value:propagate(outcome)"], "original"), "x"
    yield "byte-chunk", finish(saved + [MOVE], "selected").replace("file.byte_at(selected", "file.read_chunk(selected"), "x"
    failed = branches("file.move_read(original,here)", ("실패(why)", [KEEP]), ("성공(v)", ['return ok("unexpected")']))
    yield "refused", finish(saved + ["const here value:propagate(file.receive_here())", failed], "selected"), "r"
    yield "chunk-slot", finish(["const xs value:[Pair(primary:original,spare:spare)]", SELECT,
                                branches("xs[1]", ("없음", [KEEP]), ("있음(p)", ["set target:selected value:p.primary"])),
                                MOVE], "selected"), "x"
    for name, yes, no, flags in [("both", "original", "original", "xx"), ("first", "original", "spare", "xr"),
                                  ("second", "spare", "original", "rx"), ("neither", "spare", "spare", "rr")]:
        for kind, typ, yes_expr, no_expr, action in [
            ("list", "list<file.reader>", f"[{yes}]", f"[{no}]", pick("cells[1]")),
            ("option", "option<file.reader>", f"some({yes})", f"some({no})", pick("cells")),
            ("array", ARRAY, f"{ARRAY}.of({yes},spare)", f"{ARRAY}.of({no},spare)",
             "set target:selected value:array.get(cells,0)"),
        ]:
            choose = BRANCH + "\n@-1 then\n@-1-1 set target:cells value:" + yes_expr
            choose += "\n@-2 else\n@-2-1 set target:cells value:" + no_expr
            yield f"{kind}-branch-{name}", finish([f"var cells type:{typ} value:{yes_expr}", SELECT,
                                                   choose, action, MOVE], "selected"), flags
    # A shared branch chooses both the old owner and the element being read.
    # Only a matching projection should be diagnosed in both branches.
    choose = (BRANCH + "\n@-1 then\n@-1-1 const noop value:1"
              + "\n@-2 else\n@-2-1 set target:cells value:" + ARRAY + ".of(spare,original)")
    for pos in (0, 1):
        body = [f"var cells type:{ARRAY} value:{MAKE}", choose,
                "const moved value:propagate(file.move_read(array.get(cells,0),받을곳))"]
        yield f"correlated-{pos}", finish(body, f"array.get(cells,{pos})"), ("xx" if pos == 0 else "rr")
    # An outer success containing a refused handoff is not proof of transfer.
    attempted = "file.move_read(original,here)"
    saved = "const outcome value:result<result<file.reader,file.error>,text>.ok(" + attempted + ")"
    nested_failure = (branches("outcome", ("실패(e)", ['return ok("outer error")']),
                               ("성공(실패(reason))", [KEEP])) +
                      '\n@-3 경우 패턴:성공(성공(v))\n@-3-1 return ok("unexpected")')
    yield "wrapped-refusal", finish(["const here value:propagate(file.receive_here())", saved, nested_failure], "original"), "r"
    forwarded = saved.replace("original,here", "original,받을곳")
    accepted = nested_failure.replace(KEEP, 'return ok("inner error")').replace('return ok("unexpected")', KEEP)
    yield "wrapped-success", finish([forwarded, accepted], "original"), "x"
    body = ["const xs value:[original]", MOVE, "loop mode:each name:old items:xs\n@-1 " +
            branches("file.byte_at(old,0)", ("실패(why)", ["return ok(file.error_code(why))"]),
                     ("성공(v)", ['return ok("읽음")'])).replace("@", "@-1")]
    yield "single-loop", finish(body, "spare"), "x"
    # Removing a false positive matters as much as discovering a real one.
    risky = branches("file.byte_at(original,0)", ("실패(why)", ["return ok(file.error_code(why))"]),
                     ("성공(v)", ['return ok("unexpected")']))
    for name, empty in [
        ("empty-list", "const empty type:list<file.reader> value:[]"),
        ("empty-array", "const empty value:array<file.reader,0>.of()"),
        ("empty-integers", "const empty type:list<integer> value:[]"),
    ]:
        skipped = "loop mode:each name:old items:empty\n@-1 " + risky.replace("@", "@-1")
        yield name, finish([empty, MOVE, skipped], "spare"), "r"
    nested_empty = (branches("result<option<integer>,text>.ok(none())",
                             ("실패(e)", [KEEP]), ("성공(있음(vv))", [risky]))
                    + "\n@-3 경우 패턴:성공(없음)\n@-3-1 " + KEEP)
    yield "nested-empty", finish([MOVE, nested_empty], "spare"), "r"
    yield "nested-present", finish([MOVE, nested_empty.replace("none()", "some(1)")], "spare"), "x"
    # The index is a computed value. Even a dynamic index
    # cannot pick an element of an array whose declared length is zero.
    empty_at = branches("array.at(empty,integer.widen(unsigned<8>.of(0)))",
                        ("없음", [KEEP]), ("있음(vv)", [risky]))
    yield "dynamic-empty", finish(["const empty value:array<file.reader,0>.of()", MOVE, empty_at], "spare"), "r"


def review(exe, *args):
    r = subprocess.run([exe, *args], capture_output=True, timeout=60)
    assert r.returncode in (0, 1) and not r.stderr, (args, r.stderr.decode())
    obj = json.loads(r.stdout)
    assert obj["analysis"] == "reader-after-handoff" and r.returncode == int(bool(obj["findings"]))
    return obj


def trace(exe, image, data, expected, diagnostic, refusal):
    events = [json.loads(row) for row in run(exe, "trace-files", image, "--effects", "--read-file", data).splitlines()]
    assert events[0]["format"] == "omnis-file-effects/1" and events[0]["artifactSha256"] == digest(image)
    sites = {row["site"]: row for row in events if row["event"] == "site"}
    opened = [row for row in events if row["event"] == "file-open"]
    closed = [row for row in events if row["event"] == "file-close"]
    move, = [row for row in events if row["event"] == "file-move"]
    use = [row for row in events if row["event"] == "file-read"][-1]
    assert len(opened) == len(closed) == 2
    assert all(row["state"] == "ok" and row["grant"] == 1 for row in opened + closed)
    live = {row["ticket"]: row["nextReader"] for row in opened}
    assert len(live) == len(set(live.values())) == 2 and move["reader"] in live.values()
    if refusal:
        assert move["state"] == "error" and move["code"] == "receiver_unavailable"
        assert "nextReader" not in move and use["reader"] == move["reader"]
    else:
        assert move["state"] == "ok" and move["nextReader"] not in live.values()
        assert live[move["ticket"]] == move["reader"]
        live[move["ticket"]] = move["nextReader"]
    # Even when the old generation was copied, each actual lease closes once.
    assert sorted((row["ticket"], row["reader"]) for row in closed) == sorted(live.items())
    assert events[-1]["event"] == "result"
    assert events[-1]["root"]["payload"]["payload"]["value"] == expected
    if expected == "expired":
        assert use["state"] == "error" and use["code"] == "expired" and "ticket" not in use
        assert use["reader"] == move["reader"] and use["reader"] not in live.values()
        assert sites[use["site"]]["id"] == diagnostic["use"]["id"]
        assert sites[move["site"]]["id"] in {w["site"]["id"] for w in diagnostic["transfers"]}
        assert diagnostic["operation"] == ("file.read_chunk" if use["operation"] == "chunk" else "file.byte_at")
    else:
        assert use["state"] == "data" and live[use["ticket"]] == use["reader"]
    return [move["reader"], move.get("nextReader"), use["reader"], expected]


def verify_case(work, exe, name, code, flags, previous, route):
    work.mkdir()
    src = work / "input.omni"
    src.write_bytes(pin(code, "lifetime/" + name, 1, True).encode())
    source_hash = digest(src)
    obj = review(exe, "review-readers", src)
    assert obj["sourceTextSha256"] == source_hash
    definite, possible = set(flags) == {"x"}, len(set(flags)) > 1
    assert (len(obj["findings"]), len(obj["conditional"])) == (int(definite), int(possible)), (name, obj)
    findings = obj["findings"] + obj["conditional"]
    hit = findings[0] if findings else None
    if hit:
        assert hit["code"] == ("expired-reader" if definite else "conditional-reader")
        if "startByte" in hit:
            fragment = src.read_bytes()[hit["startByte"]:hit["endByte"]].decode()
            assert fragment.startswith(hit["binding"]["name"]), (name, fragment)
    if name == "correlated-0":
        assert hit["operandPath"] == hit["transfers"][0]["operandPath"] == [{"arrayOffset": 0}]
    image = work / "output.obc"
    run(exe, "build", src, image)
    if previous:
        old = work / "old.obc"
        run(previous, "build", src, old)
        assert image.read_bytes() == old.read_bytes(), name
    outcome = {}
    for value, mark in zip("AB", flags):
        sample = work / value
        sample.write_bytes(value.encode())
        expected = "expired" if mark == "x" else "읽음"
        result = '성공(성공("' + expected + '"))'
        assert run(exe, "run", image, "--read-file", sample) == result, name
        if previous:
            assert run(previous, "run", old, "--read-file", sample) == result, name
        outcome[value] = trace(exe, image, sample, expected, hit, name in ("refused", "wrapped-refusal"))
        assert sample.read_bytes() == value.encode()
    item = dict(name=name, source=source_hash, obc=digest(image), observations=outcome,
                diagnosis="definite" if definite else "conditional" if possible else "clear")
    if hit:
        item["use"] = hit["use"]["id"]
        item["moves"] = [site["site"]["id"] for site in hit["transfers"]]
    if route:
        baseline = review(route, "review-readers", src)
        item["routeOnly"] = ("definite" if baseline["findings"] else
                             "conditional" if baseline["conditional"] else "clear")
    assert digest(src) == source_hash
    return item


def reopen():
    # Return a reader from a scope that closes, then open a different grant
    # in a new scope before attempting to reuse the old right.
    pick = fn(1, "pick", [("src", "file.source")], "result<file.reader,file.error>",
              ["return file.open_read(src)"])
    use = fn(2, "use", [("src", "file.source"), ("old", "file.reader")],
             "result<option<integer>,file.error>", [
                 "const newer value:propagate(file.open_read(src))",
                 "const first value:propagate(file.byte_at(newer,0))",
                 "return file.byte_at(old,0)"])
    second = ["const t value:propagate(task.scope(use(src:b,old:old)))", "return ok(task.wait(t))"]
    return pick + use + fn(9, "main", [("a", "file.source"), ("b", "file.source")],
                           "result<result<option<integer>,task_reason<file.error>>,task.start_error>", [
                               "const g value:propagate(task.scope(pick(src:a)))",
                               branches("task.wait(g)", ("실패(e)", ["return ok(err(e))"]), ("성공(old)", second))])


def lifetimes(exe, work, previous):
    # Independently reconstruct the only live owner for each ticket from
    # the compiled program's public events. Never infer equality from a path.
    work.mkdir()
    other = work / "other.bin"
    other.write_bytes(b"z")
    cases = list(programs()) + [("reopen", reopen(), "성공(실패(실행실패(읽기표만료)))")]
    results = {}
    for name, code, expected in cases:
        src = work / (name + ".omni")
        src.write_bytes(pin(code, "life/" + name, 1, True).encode())
        image = src.with_suffix(".obc")
        args = [] if name == "no-scope" else ["--read-file", DATA]
        if name == "reopen":
            args.extend(["--read-file", other])
        run(exe, "build", src, image)
        if previous:
            old = src.with_suffix(".previous.obc")
            run(previous, "build", src, old)
            assert image.read_bytes() == old.read_bytes() and run(previous, "run", old, *args) == expected
        assert run(exe, "run", image, *args) == expected, name
        rows = [json.loads(line) for line in run(exe, "trace-files", image, "--effects", *args).splitlines()]
        assert rows[0]["artifactSha256"] == digest(image) and rows[-1]["event"] == "result"
        live, issued, closes, moves, reads = {}, set(), [], [], []
        for row in rows:
            event = row["event"]
            if event in ("file-open", "file-move") and row["state"] == "ok":
                ticket, generation = row["ticket"], row["nextReader"]
                assert generation not in issued
                issued.add(generation)
                if event == "file-open":
                    assert ticket not in live
                    live[ticket] = (generation, row["owner"], row["grant"])
                else:
                    old, owner, grant = live[ticket]
                    assert (old, owner) == (row["reader"], row["owner"]) and owner != row["to"]
                    live[ticket] = (generation, row["to"], grant)
                    moves.append((owner, row["to"], ticket))
            if event == "file-read":
                reads.append(row)
                if row.get("code") == "expired":
                    assert row["reader"] in issued and all(v[0] != row["reader"] for v in live.values())
                    assert "grant" not in row and "ticket" not in row
                else:
                    generation, _, grant = live[row["ticket"]]
                    assert generation == row["reader"] and grant == row["grant"]
            if event == "file-close":
                assert row["state"] == "ok"
                assert live.pop(row["ticket"]) == (row["reader"], row["owner"], row["grant"])
                closes.append(row["ticket"])
        assert not live and len(closes) == len(set(closes))
        if name == "reopen":
            assert [r["state"] for r in reads] == ["data", "error"]
            assert reads[0]["grant"] == 2 and reads[1]["code"] == "expired"
            assert [r["reader"] for r in reads] == [2, 1] and len(closes) == 2
        elif name in ("same-owner", "no-scope", "expired-receiver", "borrower", "closing-receiver"):
            assert not moves
        elif name == "two-hops":
            assert moves == [(3, 2, 4), (2, 1, 4)] and len(closes) == 1
        elif name == "close-order":
            assert moves == [(3, 1, 4)] and closes == [5, 6, 4, 2]
        else:
            assert len(moves) == len(closes) == 1
        results[name] = dict(moves=[list(m) for m in moves], closes=closes, result=expected)
        if name == "reopen":
            # The successful first read belongs to the new grant. Only
            # the second read uses a generation from the completed scope.
            report = review(exe, "review-readers", src)
            hit, = report["findings"]
            origin, = hit["scopeExits"]
            sites = {row["site"]: row["id"] for row in rows if row["event"] == "site" and "id" in row}
            assert not report["conditional"] and not hit["transfers"]
            assert hit["use"]["id"] == sites[reads[-1]["site"]] == fixed_id("life/reopen/1/2-6")
            assert [s["path"] for s in hit["via"]] == ["9-5-2-1"]
            assert (origin["site"]["path"], origin["acquire"]["path"]) == ("9-4", "1-3")
            results[name]["scopeReview"] = {k: len(report[k]) for k in ("findings", "conditional")}
    assert len(results) == 18
    return results


def example(exe, work):
    work.mkdir()
    sample = DATA.with_name("목록인계.omni")
    original = sample.read_bytes()
    report = review(exe, "review-readers", sample, "1")
    problem, = report["findings"]
    assert problem["use"]["path"] == "1-8-2-1" and problem["transfers"][0]["site"]["path"] == "1-7"
    assert original[problem["startByte"]:problem["endByte"]].decode() == "꺼낸표"
    run(exe, "trace-files", sample, "--effects", "--read-file", DATA, error="E_ARGUMENT")
    for index, expected in [(1, "expired"), (2, "읽음"), (0, "빈 칸")]:
        src = work / f"example-{index}.omni"
        src.write_bytes(original.replace(b"[1]", f"[{index}]".encode()))
        review_ko = review(exe, "review-readers", src)
        assert len(review_ko["findings"]) == int(index == 1) and not review_ko["conditional"]
        assert run(exe, "run", src, "--read-file", DATA) == f'성공(성공("{expected}"))'
    bytecode = work / "demo.obc"
    run(exe, "build", sample, bytecode)
    rows = [json.loads(row) for row in run(exe, "trace-files", bytecode, "--read-file", DATA).splitlines()]
    assert rows[0]["format"] == "omnis-file-reads/1" and rows[0]["artifactSha256"] == digest(bytecode)
    assert rows[-1]["fileObservations"] == 1 and rows[-1]["value"] == '성공(성공("expired"))'
    assert [row["event"] for row in rows if row["event"].startswith("file-")] == ["file-read"]
    # General file access exists on the guest. The handoff receiver
    # in this program is a separate target capability.
    flags = [TARGET, "--file-in", "주함수"]
    preview = subprocess.run([exe, "check-target", sample, *flags, "--json"], capture_output=True, timeout=60)
    assert preview.returncode in (0, 2) and not preview.stderr
    image = work / "guest.elf"
    if preview.returncode:
        fault = json.loads(preview.stdout)["error"]
        assert fault["declaredType"] == "file.receiver" and fault["path"] == "1-2"
        run(exe, "build", sample, image, *flags, error=fault["code"])
        assert not image.exists()
    else:
        run(exe, "build", sample, image, *flags)
        assert digest(image) == json.loads(preview.stdout)["sha256"]
    assert sample.read_bytes() == original


def linked(exe, work):
    work.mkdir()
    public = " module:M visibility:public"
    moved = "result<file.reader,file.error>"
    byte = "result<option<integer>,file.error>"
    text = fn(1, "give" + public, [("xs", ARRAY), ("to", "file.receiver")], moved,
              ["return file.move_read(array.get(xs,0),to)"])
    for k, name in enumerate(("peek", "other")):
        text += fn(k + 2, name + public, [("xs", ARRAY)], byte, [f"return file.byte_at(array.get(xs,{k}),0)"])
    text += fn(4, "passCells" + public, [("xs", ARRAY)], ARRAY, ["return xs"])
    raw, lib, lock = work / "readers.omni", work / "readers.ons", work / "readers.lock"
    raw.write_bytes(pin(text, "array-module", 1, True).encode())
    run(exe, "pack", lib, raw)
    run(exe, "lock", lock, lib, "M", "L")
    source = work / "consumer.omni"
    original = {p: digest(p) for p in (lib, lock)}
    for target in ("peek", "other"):
        body = ["const moved value:propagate(L::give(to:to,xs:L::passCells(xs:xs)))",
                f"return L::{target}(xs:xs)"]
        code = fn(1, "probe", [("xs", ARRAY), ("to", "file.receiver")], byte, body)
        source.write_bytes(pin(code, "consumer", 1, True).encode())
        report = review(exe, "review-readers-linked", "1", lock, source, lib)
        assert report["units"][1]["revision"] == read(lib)["revision"]
        assert not report["conditional"] and len(report["findings"]) == int(target == "peek")
        if target == "peek":
            hit, = report["findings"]
            witness, = hit["transfers"]
            assert witness["calleePath"] == hit["calleePath"] == [{"arrayOffset": 0}]
            assert witness["route"][0]["id"] == fixed_id("array-module/1/1-4")
            assert hit["useRoute"][0]["id"] == fixed_id("array-module/1/2-3")
            assert hit["use"]["id"] == fixed_id("consumer/1/1-5")
    run(exe, "review-readers-linked", "1", lock, source, lib, lib, error="E_IMPORT")
    assert all(digest(p) == old for p, old in original.items())
    # Repacking the same declarations with a changed selector must not
    # silently reinterpret a call under a stale lock.
    changed = work / "changed.ons"
    raw.write_bytes(pin(text.replace("array.get(xs,0)", "array.get(xs,1)"), "array-module", 1, True).encode())
    run(exe, "pack", changed, raw)
    run(exe, "review-readers-linked", "1", lock, source, changed, error="E_REVISION")


def main():
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--route-only", type=Path)
    cli.add_argument("--report", type=Path)
    args = cli.parse_args()
    exe = args.exe.resolve(strict=True)
    previous = args.previous.resolve(strict=True) if args.previous else None
    route = args.route_only.resolve(strict=True) if args.route_only else None
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        example(exe, root / "example")
        linked(exe, root / "linked")
        scopes = lifetimes(exe, root / "scopes", previous)
        cases = [verify_case(root / name, exe, name, code, flags, previous, route)
                 for name, code, flags in scenarios()]
    totals = {k: sum(c["diagnosis"] == k for c in cases) for k in ("definite", "conditional", "clear")}
    observations = sum(len(c["observations"]) for c in cases)
    assert observations == 72 and totals == dict(definite=24, conditional=6, clear=28), (observations, totals)
    if args.report:
        header = dict(format="omnis-reader-lifetime/1", exe=digest(exe), totals=totals, scopes=scopes,
                      observations=observations, columns=["oldReader", "nextReader", "readReader", "result"])
        if previous:
            header["previous"] = digest(previous)
        if route:
            header["routeOnly"] = digest(route)
        lines = ",\n".join("    " + json.dumps(c, ensure_ascii=False) for c in cases)
        text = json.dumps(header, ensure_ascii=False, indent=2)[:-2] + ',\n  "cases": [\n' + lines + '\n  ]\n}\n'
        assert json.loads(text) == dict(header, cases=cases)
        with args.report.open("xb") as out:
            out.write(text.encode())
    print(f"읽기표 수명 · {len(cases)}개 프로그램, {observations}회 인계·사용·정리 대조, "
          f"확정 {totals['definite']}개, 조건부 {totals['conditional']}개, 정상 {totals['clear']}개, 작업 구역 {len(scopes)}개와 연결된 배열 확인")


if __name__ == "__main__":
    main()
