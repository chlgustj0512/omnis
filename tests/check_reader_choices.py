"""Preserve the relationship between a reader and the number selecting it."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from time import perf_counter

from check_reader_arguments import (DATA, FAIL, READER, TEXT, after, branches, check, digest, fn,
                                    loop, parent, pin, read_value, review, run, verdict)
from check_reader_scopes import FLAG


def select(test, yes, no):
    lines = [f"if {test}"]
    for arm, (word, changes) in enumerate([("then", yes), ("else", no)], 1):
        lines.append(f"@-{arm} {word}")
        lines.extend(f"@-{arm}-{k} set target:{name} value:{val}"
                     for k, (name, val) in enumerate(changes, 1))
    return "\n".join(lines)


def flag(n, name, arm):
    return fn(n, name, [], "boolean", ["return " + ("false" if arm else "true")])


def setup(order, counts, old, live, *, tests=("flag()", "secondFlag()")):
    steps = [f"var first type:file.reader value:{old}", f"var second type:file.reader value:{live}",
             "var count type:integer value:0"]
    tickets = [[("first", old), ("second", live)], [("first", live), ("second", old)]]
    choices = [[("count", n)] for n in counts]
    if order == "same":
        steps.append(select(tests[0], *[x+y for x, y in zip(tickets, choices, strict=True)]))
    else:
        decisions = [select(tests[0], *tickets), select(tests[1], *choices)]
        steps.extend(decisions if order == "tickets" else reversed(decisions))
    return steps


def access(mode, control="count"):
    if mode == "swap":
        return [loop("times count:" + control, "const saved value:first", "set target:first value:second",
                     "set target:second value:saved"), read_value("first")]
    expr = f"[first,second][{control}]" if mode == "list" else f"array.at(array<file.reader,2>.of(first,second),{control})"
    return [branches(expr, ("없음", [read_value("current")]), ("있음(item)", [read_value("item")]))]


def program(mode, order, counts, a, b, via="direct"):
    flags = flag(2, "flag", a) + flag(3, "secondFlag", b)
    if via == "stored":
        # The container predates both the branch and the transfer. One
        # candidate can be absent, so the merge may drop the reader ID.
        kind, value, expr = (("list<file.reader>", "[r,other]", "cells[count]") if mode == "list" else
                             ("array<file.reader,2>", "array<file.reader,2>.of(r,other)", "array.at(cells,count)"))
        params = [("cells", kind), ("count", "integer"), ("current", READER)]
        access_stored = branches(expr, ("없음", [read_value("current")]), ("있음(item)", [read_value("item")]))
        helper = fn(1, "pick", params, TEXT, [access_stored])
        call = "return pick(count:count,current:fresh,cells:cells)"
        start = ["const cells value:" + value, "var count type:integer value:0",
                 select("flag()", *[[("count", n)] for n in counts]),
                 branches("file.move_read(r,dst)", FAIL, ("성공(fresh)", [call]))]
        return helper, parent(flags, branches("file.open_read(src)", FAIL, ("성공(other)", start)))
    if via == "later":
        # Choose first, then revoke r. The branch snapshot alone cannot
        # describe the lifetime at the read in the linked function.
        params = [("firstIn", READER), ("secondIn", READER), ("count", "integer"), ("current", READER)]
        steps = ["var first type:file.reader value:firstIn", "var second type:file.reader value:secondIn"]
        helper = fn(1, "pick", params, TEXT, steps + access(mode))
        call = "return pick(count:count,current:fresh,secondIn:second,firstIn:first)"
        moved = branches("file.move_read(r,dst)", FAIL, ("성공(fresh)", [call]))
        start = setup(order, counts, "r", "other")
        return helper, parent(flags, branches("file.open_read(src)", FAIL, ("성공(other)", [*start, moved])))
    if via == "relay":
        params = [("firstIn", READER), ("secondIn", READER), ("count", "integer"), ("current", READER)]
        steps = ["var first type:file.reader value:firstIn", "var second type:file.reader value:secondIn"]
        helper = fn(1, "pick", params, TEXT, steps + access(mode))
        start = setup(order, counts, "r", "fresh")
        call = "return pick(count:count,current:fresh,secondIn:second,firstIn:first)"
        return helper, after([*start, call], flags)
    args = [("old", READER), ("current", READER)]
    steps = setup(order, counts, "old", "current")
    if via == "box":
        steps.append(branches("[count,0][1]", ("없음", [read_value("current")]),
                              ("있음(n)", access(mode, "n"))))
    elif via == "overwrite":
        steps += ["set target:count value:1", *access(mode)]
    else:
        steps += access(mode)
    return fn(1, "pick", args, TEXT, steps) + flags, after(["return pick(current:fresh,old:r)"])


def expired(mode, arm, number):
    # None denotes a missing position. The fallback reads a valid ticket at a separate site.
    tickets = [True, False] if arm == 0 else [False, True]
    if mode == "swap":
        for _ in range(number):
            tickets.reverse()
        return tickets[0]
    pos = number-1 if mode == "list" else number
    return tickets[pos] if 0 <= pos < len(tickets) else None


def scenarios():
    for mode, pair in (("swap", (1, 2)), ("list", (1, 2)), ("array", (0, 1))):
        for counts in (pair, pair[::-1]):
            for order in ("same", "tickets", "numbers"):
                yield mode, order, counts, "direct"
            for via in ("relay", "later", "box"):
                yield mode, "same", counts, via
    for counts in ((0, 1), (1, 0), (2, 4), (63, 66), (66, 63)):
        yield "swap", "same", counts, "direct"
    for mode in ("swap", "list"):
        yield mode, "same", (1, 2), "overwrite"
    for mode, counts in (("list", (1, 3)), ("array", (2, 1)), ("list", (0, 3)), ("array", (2, 3))):
        yield mode, "same", counts, "direct"
    for mode, first in (("list", 1), ("array", 0)):
        for pair in ((first, first+1), (first, first+2), (first+1, first+2)):
            for counts in (pair, pair[::-1]):
                yield mode, "same", counts, "stored"


def cases():
    for mode, order, counts, via in scenarios():
        arms = [(0, 0), (1, 1)] if order == "same" else list(product(range(2), repeat=2))
        outcomes = {(a, b): expired(mode, 0 if via == "stored" else a,
                                     1 if via == "overwrite" else counts[b]) for a, b in arms}
        effects = {bool(v) for v in outcomes.values()}
        if len(effects) == 2:
            diagnosis = "conditional"
        else:
            diagnosis = "definite" if True in effects else "clear"
        for (a, b), stale in outcomes.items():
            key = f"{mode}-{order}-{counts[0]}-{counts[1]}-{via}-{a}{b}"
            yield key, program(mode, order, counts, a, b, via), bool(stale), diagnosis, stale is None


def dynamic(mode, order, counts):
    # The same compiled image takes two independent choices from its input.
    params = [("old", READER), ("current", READER), ("a", "boolean"), ("b", "boolean")]
    steps = setup(order, counts, "old", "current", tests=("a", "b"))
    helper = fn(1, "pick", params, TEXT, steps + access(mode)) + FLAG
    call = "return pick(old:r,current:fresh,a:isA(v:left),b:isA(v:right))"
    second = branches("file.byte_at(other,1)", FAIL, ("성공(right)", [call]))
    first = branches("file.byte_at(other,0)", FAIL, ("성공(left)", [second]))
    return helper + after([first])


def changing_input(tool, work):
    data = work / "choice.dat"
    builds = reads = 0
    for mode, pair in (("swap", (1, 2)), ("list", (1, 2)), ("array", (0, 1))):
        for order, counts in (("same", pair), ("same", pair[::-1]), ("tickets", pair), ("numbers", pair)):
            key = f"dynamic-{mode}-{order}-{counts[0]}"
            source, image = [work / (key + ext) for ext in (".omni", ".obc")]
            source.write_bytes(pin(dynamic(mode, order, counts), key, 1, True).encode())
            report = review(tool, "review-readers", source, "4")
            run(tool, "build", source, image)
            before = digest(image)
            builds += 1
            seen = set()
            for a, b in product(range(2), repeat=2):
                data.write_bytes(bytes((65+a, 65+b)))
                stale = expired(mode, a, counts[a if order == "same" else b])
                expected = "expired" if stale else "read"
                answer = run(tool, "run", image, "--read-file", data)
                assert answer == f'성공(성공("{expected}"))', (key, a, b, answer)
                reads += 1
                seen.add(stale)
            assert digest(image) == before
            if order != "same":
                assert seen == {True, False}
                diagnosis = "conditional"
            else:
                assert len(seen) == 1
                diagnosis = "definite" if True in seen else "clear"
            assert verdict(report) == diagnosis, (key, report)
    assert (builds, reads) == (12, 48)
    print(f"읽기표 입력 대조 · 실행용 파일 {builds}개, 입력만 바꾼 실행 {reads}건")


def summary(rows, key):
    return {label: dict(Counter(r[key] for r in rows if r["expired"] == stale))
            for label, stale in (("expired", True), ("valid", False))}


def check_cases(tool, base, previous, folder, workers):
    items = list(cases())
    # Each case writes source, package, lock and executable files. Check
    # directory independence before starting any process on Windows.
    names = [item[0] for item in items]
    assert len(names) == 142 == len({name.casefold() for name in names})

    def one(item):
        name, parts, stale, expected, fallback = item
        return check(tool, base, previous, folder/name, name, parts, stale,
                     expected=expected, fallback=fallback)

    if workers == 1:
        rows = [one(item) for item in items]
    else:
        with ThreadPoolExecutor(max_workers=workers) as pool:
            # Keep case order. Reading every result also propagates failures
            # before the caller can write a report or clean up the directory.
            rows = list(pool.map(one, items))
    assert [row["case"] for row in rows] == names
    return rows


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--base", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--report", type=Path)
    cli.add_argument("--workers", type=int, choices=(1, 2), default=1)
    args = cli.parse_args()
    tool = args.exe.resolve(strict=True)
    original = digest(DATA)
    with TemporaryDirectory() as tmp:
        changing_input(tool, Path(tmp))
        started = perf_counter()
        rows = check_cases(tool, args.base, args.previous, Path(tmp), args.workers)
        elapsed = perf_counter()-started
    assert len(rows) == 142 == len(set(row["case"] for row in rows)) and original == digest(DATA)
    report = dict(format="omnis-reader-choices/1", runner=digest(tool), cases=rows)
    print(f"읽기표 선택 · {len(rows)}건, 원문·저장본·연결 앱의 선택 판정과 실제 읽기 대조", summary(rows, "diagnosis"))
    print(f"읽기표 선택 구간 · 동시 검사 {args.workers}개, {elapsed:.3f}초")
    if args.previous:
        report["previous"] = digest(args.previous)
        print("직전판 진단", summary(rows, "previous"))
    if args.report:
        with args.report.open("x", encoding="utf8", newline="\n") as out:
            print(json.dumps(report, indent=2, ensure_ascii=False), file=out)
