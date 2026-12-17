"""Cross the same call boundary in source, packed form and a locked package."""
import argparse
from collections import Counter
from itertools import chain
import json
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from check_reader_carry import (DATA, DST, FAIL, READER, TEXT, after, branches, digest, fixed_id,
                                fn, loop, observe, parent, pin, read_value, review, run, start_wait,
                                verdict)


def choice(control, steps, old="old", current="current", extra=()):
    return [f"var first type:file.reader value:{old}", f"var second type:file.reader value:{current}",
            loop("times count:" + control, "const temp value:first", "set target:first value:second",
                 "set target:second value:temp", *extra), *steps]


def program(mode, number, *, prefix=(), control="times", extra=()):
    # Call order deliberately differs from the declaration. Both the caller
    # and the package must preserve the identity of the same two statements.
    arg = str(number)
    args = [("old", READER), ("times", "integer")]
    if mode == "both":
        move = branches("file.move_read(old,dst)", FAIL,
                        ("성공(current)", choice(control, [read_value("first")])))
        helper = fn(1, "pick", [*args, DST], TEXT, [*prefix, move])
        return helper, parent("", f"return pick(dst:dst,old:r,times:{arg})")
    if mode == "pass":
        helper = fn(1, "pick", [("item", READER)], TEXT, [read_value("item")])
        return helper, after(choice(arg, ["return pick(item:first)"], "r", "fresh"))
    args.append(("current", READER))
    call = f"pick(current:fresh,old:r,times:{arg})"
    if mode == "index":
        access = branches("[current,old][times]", ("없음", [read_value("current")]),
                          ("있음(item)", [read_value("item")]))
        return fn(1, "pick", args, TEXT, [access]), after(["return " + call])
    result = READER if mode == "return" else TEXT
    end = "return first" if mode == "return" else read_value("first")
    body = [*prefix, *choice(control, [end], extra=extra)]
    helper = fn(1, "pick", args, result, body)
    if mode == "return":
        return helper, after([read_value(call)])
    if mode == "task":
        wait = start_wait(call, ["return ok(answer)"]).replace("task.scope(", "task.start(")
        return helper, after([wait])
    if mode == "relay":
        helper += fn(2, "relay", args, TEXT, ["return pick(current:current,times:times,old:old)"])
        call = call.replace("pick(", "relay(")
    return helper, after(["return " + call])


def cases():
    for mode in ("pass", "return", "read", "both", "relay", "task"):
        for n in (1, 2):
            yield f"{mode}-{n}", program(mode, n), n == 2
    for n in (0, 63, 64, 65, 66):
        yield f"swap-{n}", program("read", n), n % 2 == 0
    for n in (0, 1, 2, 3, 4294967298):
        yield f"index-{n}", program("index", n), n == 2
    for n in (1, 2):
        alias = ["const saved value:times", "var count type:integer value:saved",
                 f"set target:count value:{n}"]
        yield f"overwrite-{n}", program("read", 3-n, prefix=alias, control="count"), n == 2
        yield f"alias-{n}", program("read", n, prefix=alias[:2], control="count"), n == 2


def two_choices(first, second):
    return (f"if flag()\n@-1 then\n@-1-1 set target:count value:{first}"
            f"\n@-2 else\n@-2-1 set target:count value:{second}")


def binds():
    # The two paths are kept open by the analysis. Equal assignments may
    # carry a bound across a join. A disagreement must erase the old one.
    branch = fn(3, "left", [], "boolean", ["return false"])
    for n in (1, 2):
        prefix = ["var count type:integer value:times",
                  f"if left()\n@-1 then\n@-1-1 set target:count value:{n}"
                  f"\n@-2 else\n@-2-1 set target:count value:{n}"]
        helper, app = program("read", 3-n, prefix=prefix, control="count")
        yield f"join-{n}", (helper + branch, app), n == 2
        prefix = ["var count type:integer value:1", loop("each name:entry items:[1,times]", "set target:count value:entry")]
        yield f"list-{n}", program("read", n, prefix=prefix, control="count"), n == 2
        prefix = [branches("some(times)", ("없음", [read_value("current")]), ("있음(amount)", choice("amount", [read_value("first")])))]
        _, app = program("read", n)
        helper = fn(1, "pick", [("old", READER), ("times", "integer"), ("current", READER)], TEXT, prefix)
        yield f"option-{n}", (helper, app), n == 2

    # Distinct counts can still select the same reader. Keep both outcomes
    # when a boolean result has not been proved by the ownership checker.
    for left, right in ((1, 2), (1, 3), (2, 4), (0, 2), (63, 65), (66, 64)):
        for boolean in ("true", "false"):
            steps = ["var count type:integer value:times", two_choices(left, right)]
            helper, app = program("read", 2, prefix=steps, control="count")
            helper += fn(3, "flag", [], "boolean", ["return " + boolean])
            count = left if boolean == "true" else right
            name = "branch" if (left, right) == (1, 2) else f"pair-{left}-{right}"
            yield f"{name}-{boolean}", (helper, app), count % 2 == 0


def locked(exe, work, key, helper, app):
    source, lib, lock, client = (work / filename for filename in
                                ("helpers.omni", "helpers.ons", "use.lock", "app.omni"))
    export = re.sub(r"^(\d+ function \w+)$", r"\1 module:M visibility:public", helper, flags=re.M)
    source.write_bytes(pin(export, key, 1, True).encode())
    text = pin("", key + "-client", 1, True) + pin(app, key, 1, False)
    client.write_bytes(text.replace("pick(", "L::pick(").replace("relay(", "L::relay(").encode())
    run(exe, "pack", lib, source)
    run(exe, "lock", lock, lib, "M", "L")
    return client, lock, lib


def check(exe, base, previous, work, name, parts, stale, *, expected=None, fallback=False):
    work.mkdir()
    key = "reader-args/" + name
    helper, app = parts
    fallback_id = None
    if fallback:
        def read_path(reader):
            path, = [x.split()[0] for x in helper.splitlines() if f"file.byte_at({reader},0)" in x]
            return path
        fallback_id = fixed_id(key + "/1/" + read_path("current"))
    raw, package, image = [work / ("whole." + ext) for ext in ("omni", "ons", "obc")]
    raw.write_bytes(pin(helper + app, key, 1, True).encode())
    run(exe, "pack", package, raw)
    run(exe, "build", raw, image)
    client, lock, lib = locked(exe, work, key, helper, app)
    focus = fixed_id(key + "/1/4")
    args = ("review-readers-linked", focus, lock, client, lib)
    linked_report = review(exe, *args)
    checks = [
        ("source", review(exe, "review-readers", raw, "4")),
        ("packed", review(exe, "review-readers", package, focus)),
        ("linked", linked_report),
    ]
    if base:
        checks.append(("seed", review(base / "seed.exe", *args)))
    # In these two cases the checker cannot resolve the boolean returned by
    # the helper. Neither path alone proves the final reader's identity.
    if expected is None:
        expected = "conditional" if name.startswith("branch-") else "definite" if stale else "clear"
    assert expected == "conditional" or expected == ("definite" if stale else "clear")
    hits = {}
    for label, report in checks:
        assert report["selected"]["id"] == focus, name
        assert verdict(report) == expected, (name, label, report)
        assert not report.get("unexpandedLoops"), (name, label, report)
        if expected == "clear":
            continue
        hit, = report["findings"] + report["conditional"]
        if fallback:
            assert expected == "conditional" and hit["use"]["id"] == fixed_id(key + "/1/" + read_path("item"))
        hits[label] = hit
        move, = hit["transfers"]
        for site in (hit["use"], move["site"], *hit.get("via", [])):
            if label == "source":
                assert site["id"] == fixed_id(key + "/1/" + site["path"]), site
        original = hits["source"]
        assert hit["use"]["id"] == original["use"]["id"]
        assert move["site"]["id"] == original["transfers"][0]["site"]["id"]
        assert [v["id"] for v in hit.get("via", [])] == [v["id"] for v in original.get("via", [])]
        if label == "linked":
            assert hit["use"]["unit"] == int(not name.startswith("return-"))
            assert move["site"]["unit"] == int(name.startswith("both-"))
            if hit["use"]["unit"]:
                assert hit["via"][0]["unit"] == 0
    whole = review(exe, "review-readers", raw)
    for group in ("findings", "conditional"):
        assert whole[group] == checks[0][1][group], (name, whole)
    answer = '성공(성공("expired"))' if stale else '성공(성공("read"))'
    for f in (raw, package, image):
        assert run(exe, "run", f, "--read-file", DATA) == answer, (name, f)
    observe(exe, image, name, stale, hits.get("source"), answer, fallback_id=fallback_id)
    linked = work / "linked.obc"
    flags = ["--lock", lock, "--library", lib]
    for mode, opts in (("linked", ()), ("rechecked", ("--recheck-libraries",))):
        output = work / (mode + ".obc")
        run(exe, "build", client, output, *flags, *opts)
        assert output.read_bytes() == linked.read_bytes()
        assert run(exe, "run", output, "--read-file", DATA) == answer, name
    observe(exe, linked, name, stale, hits.get("linked"), answer, fallback_id=fallback_id)
    row = dict(case=name, expired=stale, diagnosis=verdict(linked_report),
               unexpandedLoops=linked_report.get("unexpandedLoops", 0), linkedSha256=digest(linked))
    if previous:
        old = work / "prior.obc"
        run(previous, "build", client, old, *flags)
        assert old.read_bytes() == linked.read_bytes()
        assert run(previous, "run", old, "--read-file", DATA) == answer
        old_report = review(previous, *args)
        old_source = review(previous, "review-readers", raw, "4")
        assert verdict(old_report) == verdict(old_source)
        assert old_report.get("unexpandedLoops", 0) == old_source.get("unexpandedLoops", 0)
        row.update(previous=verdict(old_report), previousUnexpandedLoops=old_report.get("unexpandedLoops", 0))
    return row


def fallback(exe, work):
    raw = work / "uncertain.omni"
    flag = fn(3, "flag", [], "boolean", ["return true"])
    steps = ["var count type:integer value:times", two_choices(1, 2)]

    def inspect(prefix, copies=True):
        extra = () if copies else ("const marker value:1",)
        helper, app = program("read", 2, prefix=prefix, control="count", extra=extra)
        raw.write_bytes(pin(helper + flag + app, "uncertain", 1, True).encode())
        return review(exe, "review-readers", raw, "4")

    report = inspect(steps + [two_choices("count", 3)])
    assert report["unexpandedLoops"] == 1 and verdict(report) == "clear", report
    report = inspect(steps, copies=False)
    assert report["unexpandedLoops"] == 1 and verdict(report) == "clear", report
    report = inspect(steps + [two_choices(2, "count")])
    assert not report.get("unexpandedLoops") and verdict(report) == "conditional", report


def boundaries(exe, work):
    """Check the large copy plans statically, then exercise runtime errors."""
    src = work / "boundary.omni"

    def inspect(parts, *selection):
        src.write_bytes(pin("".join(parts), "boundary", 1, True).encode())
        return review(exe, "review-readers", src, *selection)

    for count, outcome in ((4294967294, "definite"), (4294967295, "clear")):
        report = inspect(program("read", count), "4")
        assert verdict(report) == outcome and not report.get("unexpandedLoops")
    # The 32-bit residue is 2. A silent conversion would run two swaps,
    # read an expired ticket and return a normal result from the child.
    for count in (-1, 4294967298):
        report = inspect(program("read", count), "4")
        assert report["unexpandedLoops"] == 1 and verdict(report) == "clear"
        packed = work / f"limit{count}.ons"
        image = work / f"limit{count}.obc"
        run(exe, "pack", packed, src)
        run(exe, "build", src, image)
        for path in (src, packed, image):
            args = (exe, "run", path, "--read-file", DATA)
            if count < 0:
                run(*args, error="E_DOMAIN")
            else:
                assert run(*args).startswith("성공(실패(실행실패("), path

    # A literal inside a helper is not a selection from this invocation.
    # Reading an unrelated caller-controlled loop must not double-report.
    separate = program("both", 1, control="2",
                       prefix=[loop("times count:times", "const unrelated value:times")])
    assert verdict(inspect(separate, "4")) == "clear"
    direct, = inspect(separate)["findings"]
    assert not direct.get("via")
    # Here the helper by itself has no bound. Only the call proves expiry.
    bound = program("both", 2)
    assert inspect(bound, "1")["unexpandedLoops"] == 1
    called, = inspect(bound)["findings"]
    assert called["via"][0]["id"] == fixed_id("boundary/1/4-4-2-1")
    assert inspect(bound, "4")["findings"] == [called]

def rotations(exe, work):
    """Separate oracle for the copy composition. Only slot zero starts revoked."""
    raw = work / "rings.omni"
    tally = Counter()
    for width in (2, 3, 4, 5):
        names = [f"hold{k}" for k in range(width)]
        handles = ["r", *("fresh" if i % 2 else "other" for i in range(1, width))]
        start = [f"var {name} type:file.reader value:{item}" for name, item in zip(names, handles)]
        copies = ["const temp value:hold0", *[f"set target:{a} value:{b}" for a, b in zip(names, names[1:])],
                  f"set target:{names[-1]} value:temp"]
        for a, b in ((2, 4), (0, 3), (0, 6), (1, 4), (63, 65), (64, 66), (5, 45), (128, 512),
                     (4294967294, 4294967295)):
            expired = [n % width == 0 for n in (a, b)]
            expected = "definite" if all(expired) else "conditional" if any(expired) else "clear"
            for boolean, count in (("true", a), ("false", b)):
                body = [*start, "var count type:integer value:0", two_choices(a, b),
                        loop("times count:count", *copies), read_value("hold0")]
                code = after(body, fn(3, "flag", [], "boolean", ["return " + boolean]))
                raw.write_bytes(pin(code, "rings", 1, True).encode())
                report = review(exe, "review-readers", raw, "4")
                assert not report.get("unexpandedLoops") and verdict(report) == expected, (width, a, b, report)
                if count <= 512:
                    actual = run(exe, "run", raw, "--read-file", DATA)
                    assert actual == ('성공(성공("expired"))' if count % width == 0 else '성공(성공("read"))')
                    tally["executed"] += 1
                else:
                    tally["reviewOnly"] += 1
    return dict(tally)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--base", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--report", type=Path)
    args = cli.parse_args()
    tool = args.exe.resolve(strict=True)
    before = digest(DATA)
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        boundaries(tool, work)
        fallback(tool, work)
        rows = [check(tool, args.base, args.previous, work / name, name, parts, stale)
                for name, parts, stale in chain(cases(), binds())]
        if args.previous:
            ring_checks = rotations(tool, work)
    assert before == digest(DATA)
    total = len(rows)
    expired = sum(row["expired"] for row in rows)
    assert total == len(set(row["case"] for row in rows)) == 44 and expired == 22
    found = sum(row["diagnosis"] == "definite" and row["expired"] for row in rows)
    possible = Counter(r["expired"] for r in rows if r["diagnosis"] == "conditional")
    print(f"읽기표 인자 · {total}개, 실제 만료 {expired}건 중 확정 {found}건과 조건부 {possible[True]}건, "
          f"정상 {total-expired}건 중 조건부 {possible[False]}건, 단일 원문·저장본·패키지 분리와 고정 ID 확인")
    report = dict(format="omnis-reader-arguments/1", runner=digest(tool), cases=rows)
    if args.previous:
        report["previous"] = digest(args.previous)
        report["rotationChecks"] = ring_checks
        print("별도 순환 검사", ring_checks)
        print("직전판 진단", dict(Counter((r["previous"], r["expired"]) for r in rows)))
    if args.report:
        with args.report.open("x", encoding="utf8", newline="\n") as target:
            json.dump(report, target, indent=2, ensure_ascii=False)
            target.write("\n")


if __name__ == "__main__":
    main()
