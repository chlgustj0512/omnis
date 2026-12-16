"""Differential check for one-shot package adoption, including executable budgets."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from check_refactor import digest, read, run
from check_target import inspect
from source_fixture import pin
from test_channels import choose, fn, match, prog
from test_modules import fn as simple_function, record
from test_package import canonical, revision

PUBLIC = " module:M visibility:public"
FULL = ["--recheck-libraries"]


def helper(v):
    # The two packages deliberately share module, record, field and function
    # names. Calls, type handles, parameter slots and recursion must relocate.
    return (record(1, "M", "visibility:public") +
            fn(2, "make" + PUBLIC, [("a", "integer")], "R", [f"return R(v:a+{v})"]) +
            fn(3, "read" + PUBLIC, [("r", "R")], "integer", [
                "const items value:[r, make(a:r.v)]",
                "var x type:integer value:0",
                "loop mode:each name:item items:items\n@-1 set target:x value:x+item.v",
                "return x"]) +
            fn(4, "fact" + PUBLIC, [("n", "integer")], "integer", [
                choose("n=0", "return 1", "return n*fact(n:n-1)")]) +
            fn(5, "skipped module:Back", [], "text", ['return "UNREACHABLE"']))


def main(body, kind="integer", setup=()):
    return fn(1, "main", [], kind, [*setup, "return " + body])


def mixed():
    a = "A::read(r:A::make(a:2))"
    b = "B::read(r:B::make(a:2))"
    yield "records", [helper(1), helper(5)], main(
        f"{a}*100+{b}+B::fact(n:4)", setup=["const padding value:[true,false]"]), "743"

    pick = fn(1, "pick module:M", [("x", "integer")], "result<integer,text>", [
        choose("x=0", 'return err("empty")', "return ok(x+3)")])
    total = fn(2, "sum" + PUBLIC, [], "integer", [
        match("pick(x:4)", ["return -1"], ["return v*3"])])
    yield "result", [pick + total], main("A::sum()", setup=['const xs value:["a"]']), "21"

    take = fn(1, "takevalue" + PUBLIC, [("rx", "channel.receive_end<boolean>")],
              "result<boolean,channel.error>", ["return channel.receive(rx)"])
    yield "channel", [take], prog(["const permission value:propagate(channel.arm(rx))",
                                   "const ack value:propagate(channel.send(tx,true))",
                                   "return A::takevalue(rx:rx)"]), "성공(참)"

    byte = fn(1, "bytevalue" + PUBLIC, [], "unsigned<8>", ["return unsigned<8>.of(7)"])
    yield "fixed", [byte], main("integer.widen(A::bytevalue())", setup=["const s value:signed<12>.of(1)"]), "7"

    at = fn(1, "atIndex" + PUBLIC, [], "integer", [
        "const xs value:array<integer,3>.of(3,4,5)", "return array.get(xs,2)"])
    yield "array", [at], main("A::atIndex()", setup=["const more value:[true]"]), "5"

    # Decimal parsing and loop result analysis both contribute to the step
    # count in the OBC header. A matching return value alone misses changes.
    eighth = fn(1, "eighth" + PUBLIC, [], "rational", ["return 0.125"])
    yield "rational", [eighth], main("A::eighth()", "rational"), "1/8"
    huge = "123456789012345678901234567890"
    big = fn(1, "huge" + PUBLIC, [], "integer", ["return " + huge])
    yield "big", [big], main("A::huge()"), huge

    child = fn(1, "child module:M", [], "result<integer,text>", ["return ok(9)"])
    job = fn(2, "job" + PUBLIC, [], "result<integer,text>", [
        match("task.start(child())", ['return err("start")'], [
            match("task.wait(h)", ['return err("wait")'], ["return ok(v)"], "v", "err2")], "h", "err1")])
    yield "tasks", [child + job], main("A::job()", "result<integer,text>", ["const opts value:[false]"]), "성공(9)"


def libraries(exe, work, texts):
    args, libs = [], []
    lock = work / "libs.lock"
    for i, text in enumerate(texts):
        source = work / f"{i}.omni"
        library = source.with_suffix(".ons")
        source.write_bytes(pin(text, f"u-{i}", 0, True).encode())
        run(exe, "pack", library, source)
        args.extend([library, "M", chr(65 + i)])
        libs.append(library)
    run(exe, "lock", lock, *args)
    return ["--lock", lock, *[x for lib in reversed(libs) for x in ("--library", lib)]]


def compare(exe, work, source, flags, expected, previous=None):
    outputs = []
    for mode, tool, opts in [("reuse", exe, []), ("full", exe, FULL), ("prior", previous, [])]:
        if tool is None:
            continue
        image = work / (mode + ".obc")
        stats = json.loads(run(tool, "build", source, image, *flags, *opts, "--stats"))
        outputs.append(image.read_bytes())
        assert outputs[-1] == outputs[0], (work, mode)
        assert run(tool, "run", image) == expected
        if mode == "prior":
            continue
        report = inspect(tool, source, *flags, *opts)
        assert report["sha256"] == digest(image)
        assert stats["bodyChecks"] + stats["reusedBodies"] == stats["functionChecks"]
        if mode == "reuse":
            assert stats["reusedUnits"] == flags.count("--library")
            assert stats["reusedBodies"] > 0 and stats["reusedRows"] > 0
            fast = stats
        else:
            assert stats["reusedUnits"] == stats["reusedBodies"] == stats["reusedRows"] == 0
            assert stats["bodyChecks"] > fast["bodyChecks"]
            assert stats["statementChecks"] == fast["statementChecks"]
            assert stats["checkPasses"] == fast["checkPasses"]
    return outputs[0]


def refuse(exe, work, source, flags, code, previous=None):
    output = work / "reject.obc"
    diagnostics = []
    for tool, opts in [(exe, []), (exe, FULL), (previous, [])]:
        if tool is None:
            continue
        report = inspect(tool, source, *flags, *opts, error=code)
        diagnostics.append(report["error"])
        assert diagnostics[-1] == diagnostics[0], diagnostics
        run(tool, "build", source, output, *flags, *opts, error=code)
        assert not output.exists()


def contracts(exe, root, previous):
    work = root / "access"
    work.mkdir()
    text = record(1, "T", "visibility:public") + fn(2, "get" + PUBLIC, [], "T::R", ["return T::R(v:3)"])
    flags = libraries(exe, work, [text])
    source = work / "source.omni"
    source.write_bytes(main("A::get().v").encode())
    refuse(exe, work, source, flags, "E_IMPORT", previous)
    library = flags[-1]
    lock = work / "all.lock"
    run(exe, "lock", lock, library, "T", "Types", library, "M", "A")
    flags[1] = lock
    image = compare(exe, work, source, flags, "3", previous)
    explained = work / "explained.obc"
    stats = json.loads(run(exe, "build", source, explained, *flags, "--stats", "--explain-results"))
    assert not stats["reusedUnits"] and explained.read_bytes() == image

    work = root / "refuse"
    work.mkdir()
    flags = libraries(exe, work, [helper(1), helper(5)])
    source = work / "source.omni"
    target = read(flags[-1])
    private, = [n["id"] for n in target["nodes"] if n["attributes"].get("name") == "skipped"]
    for body, code in [("A::read(r:B::make(a:0))", "E_TYPE"),
                       ('A::skipped@"' + private + '"()', "E_VISIBILITY")]:
        source.write_bytes(simple_function(1, "main", body).encode())
        refuse(exe, work, source, flags, code, previous)
    source.write_bytes(simple_function(1, "main", "A::fact(n:4)", f'@id:"{private}"').encode())
    refuse(exe, work, source, flags, "E_ID", previous)
    source.write_bytes(main("A::fact(n:4)").encode())
    refuse(exe, work, source, [*flags[:-1], flags[3]], "E_IMPORT", previous)
    # Same package and node UUIDs, different body. A new lock is required.
    changed = work / "changed"
    changed.mkdir()
    updated = libraries(exe, changed, [helper(7), helper(5)])
    refuse(exe, work, source, [*flags[:2], *updated[2:]], "E_REVISION", previous)
    source.write_bytes(main("A::make(a:2).v").encode())
    compare(exe, changed, source, updated, "9", previous)
    # A newly computed SHA alone does not make non-canonical data valid.
    lib = flags[-1]
    raw = read(lib)
    raw["roots"].reverse()
    raw["revision"] = revision(raw)
    lib.write_bytes(canonical(raw))
    refuse(exe, work, source, flags, "E_PACKAGE", previous)


def signature(exe, root, previous):
    original, changed = root / "integer", root / "text"
    original.mkdir()
    changed.mkdir()
    source = original / "source.omni"
    source.write_bytes(main("A::get(x:9)").encode())

    def make(folder, kind):
        return libraries(exe, folder, [fn(1, "get" + PUBLIC, [("x", kind)], "integer", ["return 7"])])

    first = make(original, "integer")
    second = make(changed, "text")
    assert read(first[-1])["packageId"] == read(second[-1])["packageId"]
    assert [n["id"] for n in read(first[-1])["nodes"]] == [n["id"] for n in read(second[-1])["nodes"]]
    compare(exe, original, source, first, "7", previous)
    refuse(exe, changed, source, [*first[:2], *second[2:]], "E_REVISION", previous)
    refuse(exe, changed, source, second, "E_TYPE", previous)
    source.write_bytes(main('A::get(x:"nine")').encode())
    compare(exe, changed, source, second, "7", previous)


def runtime_error(exe, work, previous):
    work.mkdir()
    flags = libraries(exe, work, [fn(1, "fail" + PUBLIC, [("a", "integer")], "rational", ["return 1 / a"])])
    source = work / "app.omni"
    source.write_bytes(main("A::fail(a:0)", "rational").encode())
    doc = read(flags[-1])
    node, = [n["id"] for n in doc["nodes"] if n["kind"] == "return"]
    results = []
    for mode, tool, opts in [("reuse", exe, []), ("full", exe, FULL), ("prior", previous, [])]:
        if tool is None:
            continue
        image = work / (mode + ".obc")
        stats = json.loads(run(tool, "build", source, image, *flags, *opts, "--stats"))
        if mode == "reuse":
            assert stats["reusedBodies"] == 1
        failure = subprocess.run([tool, "run", image], capture_output=True, timeout=120)
        assert failure.returncode == 2 and not failure.stdout
        message = failure.stderr.decode()
        assert f'{doc["packageId"]}.ons:5 [1-3] E_ZERO_DIVIDE' in message and f"[id={node}]" in message
        results.append((digest(image), message))
        assert results[-1] == results[0]


def replace_locked(flags, data):
    lib, lock = flags[-1], flags[1]
    data["revision"] = revision(data)
    lib.write_bytes(canonical(data))
    pins = read(lock)
    for row in pins["imports"]:
        if row["packageId"] == data["packageId"]:
            row["revision"] = data["revision"]
    lock.write_bytes(canonical(pins))


def unused_body(exe, work, previous):
    work.mkdir()
    flags = libraries(exe, work, [helper(1)])
    source = work / "app.omni"
    source.write_bytes(main("A::fact(n:4)").encode())
    data = read(flags[-1])
    output, = [n for n in data["nodes"] if n["kind"] == "output" and n["attributes"]["type"] == "text"]
    output["attributes"]["type"] = "integer"
    # A valid digest and matching lock cannot excuse the unused function
    # returning text where it now promises an integer.
    replace_locked(flags, data)
    refuse(exe, work, source, flags, "E_TYPE", previous)


def pressure_inputs(exe, work):
    flags = libraries(exe, work, [fn(1, "add" + PUBLIC, [], "integer", ["return 3"]), helper(3)])
    data = read(flags[-1])
    data["extensions"] = {"test": "x" * 64000}
    replace_locked(flags, data)
    source = work / "main.omni"
    source.write_bytes(main("A::add()+B::fact(n:3)").encode())
    return source, flags


def pressure(exe, work):
    work.mkdir()
    source, flags = pressure_inputs(exe, work)
    before = {p: digest(p) for p in work.iterdir()}

    def build(name, options, limits):
        image = work / name
        r = subprocess.run([exe, "--memory-stats", *limits, "build", source, image,
                            *flags, *options, "--stats"], capture_output=True, timeout=120)
        assert r.returncode == 0, r.stderr.decode()
        assert run(exe, "run", image) == "9"
        return digest(image), json.loads(r.stdout), json.loads(r.stderr)

    expected, full_stats, peak = build("full.obc", FULL, [])
    uncapped, fast, normal = build("uncapped.obc", [], [])
    assert uncapped == expected and fast["reusedUnits"] == 2
    observed, stats, capped = build("reuse.obc", [], ["--build-memory", str(peak["buildPeakBytes"])])
    assert capped["buildPeakBytes"] <= capped["buildLimitBytes"] == peak["buildPeakBytes"]
    assert observed == expected and stats["discardedUnits"] >= 1
    assert stats["bodyChecks"] + stats["reusedBodies"] == stats["functionChecks"]
    assert all(digest(p) == original for p, original in before.items())

    def counters(checks, mem):
        return {k: checks[k] for k in ("bodyChecks", "reusedBodies", "reusedUnits", "discardedUnits",
                                       "unitPeakBytes")} | {k: mem[k] for k in ("buildPeakBytes", "buildLimitBytes")}

    return dict(sha256=expected, result="9", full=counters(full_stats, peak),
                reuse=counters(fast, normal), capped=counters(stats, capped))


def suite(exe, root, previous=None):
    for label, texts, app, expected in mixed():
        work = root / label
        work.mkdir()
        flags = libraries(exe, work, texts)
        source = work / "app.omni"
        source.write_bytes(app.encode())
        original = {p: digest(p) for p in work.iterdir()}
        image = compare(exe, work, source, flags, expected, previous)
        if label == "tasks":
            # Reviewing asynchronous work consumes the linked program even
            # when its output value would be unchanged by a metadata error.
            for option in ("--review-tasks", "--reject-dropped"):
                reports = []
                for index, opts in enumerate(([], FULL)):
                    dest = work / f"review-{option}-{index}.obc"
                    reports.append(run(exe, "build", source, dest, *flags, *opts, option))
                    assert dest.read_bytes() == image
                assert reports[0] == reports[1]
        if label == "records":
            assert b"UNREACHABLE" not in image
            other = work / "reversed.obc"
            run(exe, "build", source, other, *flags[:2], *flags[4:], *flags[2:4])
            assert other.read_bytes() == image
        assert all(digest(p) == old for p, old in original.items())
    contracts(exe, root, previous)
    signature(exe, root, previous)
    runtime_error(exe, root / "fault", previous)
    unused_body(exe, root / "unused", previous)
    pressure(exe, root / "pressure")
    print("패키지 재사용 · 본문·형식·작업·계산 예산 대조, 공개 형식과 판본 거절, 메모리 회수 후 재검사 통과")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--previous", type=Path)
    args = cli.parse_args()
    with TemporaryDirectory() as tmp:
        suite(args.exe.resolve(strict=True), Path(tmp), args.previous.resolve(strict=True) if args.previous else None)
