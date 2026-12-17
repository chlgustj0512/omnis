"""Check loop-carried reader identities against actual handoffs and reads."""
import argparse
from collections import Counter
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

from check_reader_overlap import (DATA, DST, FAIL, READER, REPLY, SRC, TEXT, branches, digest,
                                  fixed_id, fn, parent, pin, read_value, review, root, run,
                                  start_wait, verdict)


def loop(control, *steps):
    lines = ["loop mode:" + control]
    for i, line in enumerate(steps, 1):
        lines.append(f"@-{i} " + line.replace("@", f"@-{i}"))
    return "\n".join(lines)


def after(body, extra=""):
    move = branches("file.move_read(r,dst)", FAIL, ("성공(fresh)", body))
    return parent(extra, branches("file.open_read(src)", FAIL, ("성공(other)", [move])))


def assign(n):
    return after(["var saved type:file.reader value:other",
                  loop(f"times count:{n}", "set target:saved value:r"), read_value("saved")])


def each(items):
    return after(final_pair(items))


def swap(n):
    return after(["var first type:file.reader value:r", "var second type:file.reader value:fresh",
                  loop(f"times count:{n}", "const temp value:first", "set target:first value:second",
                       "set target:second value:temp"), read_value("first")])


def relay(select, launch="start"):
    give = fn(1, "give", [("r", READER), DST], REPLY, ["return file.move_read(r,dst)"])
    leaf = fn(2, "leaf", [*SRC, DST], REPLY, [
        "const initial value:propagate(file.open_read(src))", "return file.move_read(initial,dst)"])
    if launch == "direct":
        moved = branches("give(r:answer,dst:dst)", FAIL, ("성공(fresh)", select))
    else:
        wait = branches("task.wait(job)", FAIL, ("성공(fresh)", select))
        moved = branches("task.start(give(r:answer,dst:dst))", FAIL, ("성공(job)", [wait]))
    middle = fn(4, "middle", [*SRC, DST], TEXT, [
        branches("file.receive_here()", FAIL, ("성공(mid)", [
            start_wait("leaf(src:src,dst:mid)", [moved])]))])
    outer = fn(7, "outer", SRC, TEXT, [
        branches("file.receive_here()", FAIL, ("성공(dst)", [
            start_wait("middle(src:src,dst:dst)", ["return ok(answer)"])]))])
    return give + leaf + middle + outer + root()


def repeat(control, *, reuse=True):
    transfer = branches("file.move_read(item,dst)", ("실패(e)", ["return ok(file.error_code(e))"]),
                        ("성공(sent)", ["const saved value:sent"]))
    if reuse:
        opener = ["const item value:r", transfer]
    else:
        opener = [branches("file.open_read(src)", FAIL, ("성공(item)", [transfer]))]
    last = 'return ok("passed")' if reuse else read_value("kept")
    return parent("", branches("some(r)", ("없음", ['return err("missing")']),
                                ("있음(kept)", [loop(control, *opener), last])))


def choose(left, right, value):
    extra = fn(3, "takeLeft", [], "boolean", ["return " + value])
    pick = (f"if takeLeft()\n@-1 then\n@-1-1 set target:picked value:{left}" +
            f"\n@-2 else\n@-2-1 set target:picked value:{right}")
    return after(["var picked type:file.reader value:other", loop("times count:2", pick),
                  read_value("picked")], extra)


def read_each(items, nested=False):
    action = branches("file.byte_at(item,0)", ("실패(e)", ["return ok(file.error_code(e))"]),
                      ("성공(b)", ["const kept value:b"]))
    body = loop(f"each name:item items:[{items}]", action)
    if nested:
        body = loop("times count:2", body)
    return after([body, 'return ok("read")'])


def final_pair(items):
    return ["var saved type:file.reader value:fresh",
            loop(f"each name:item items:[{items}]", "set target:saved value:item"), read_value("saved")]


def chained(items):
    return relay(final_pair(items))


def against_later_move(a, b):
    step = branches("file.move_read(saved,dst)", FAIL, ("성공(sent)", [read_value("r")]))
    return parent("", branches("file.open_read(src)", FAIL, ("성공(other)", [
        "var saved type:file.reader value:other", loop(f"each name:item items:[{a},{b}]", "set target:saved value:item"), step])))


def delayed_result():
    worker = fn(1, "give", [("r", READER), DST], REPLY, ["return file.move_read(r,dst)"])
    wait = branches("task.wait(saved)", FAIL, ("성공(fresh)", [read_value("r")]))
    return parent(worker, branches("task.start(give(r:r,dst:dst))", FAIL, ("성공(job)", [
        "var saved type:task<file.reader,file.error> value:job", loop("times count:2", "set target:saved value:job"), wait])))


def previous_item(count, old_last):
    items = ["fresh"] * count
    items[-1 if old_last else -2] = "r"
    return after(["var last type:file.reader value:other", "var prior type:file.reader value:other",
                  loop(f"each name:item items:[{','.join(items)}]",
                       "set target:prior value:last", "set target:last value:item"), read_value("prior")])


def rotate(count):
    return after(["var first type:file.reader value:r", "var second type:file.reader value:fresh",
                  "var third type:file.reader value:other",
                  loop(f"times count:{count}", "const temp value:first", "set target:first value:second",
                       "set target:second value:third", "set target:third value:temp"), read_value("first")])


def cases():
    # Expected effect, optional visits and conditional status come from
    # the source construction. No expectations are copied from a runner.
    for n in (0, 1, 2):
        yield f"assign-{n}", assign(n), n > 0, (), False
    for n in (2, 3, 64, 65, 66):
        yield f"swap-{n}", swap(n), n % 2 == 0, (), False
    for n in (72, 73, 74):
        yield f"rotate-{n}", rotate(n), n % 3 == 0, (), False
    for items in ("r,fresh", "fresh,r", "other,r"):
        yield "items-" + items.replace(",", "-"), each(items), items.endswith(",r"), (), False
    for count in (64, 65, 79):
        for old_last in (False, True):
            yield f"previous-{count}-{int(old_last)}", previous_item(count, old_last), not old_last, (), False
    yield "before-old", against_later_move("other", "r"), True, (), False
    yield "before-other", against_later_move("r", "other"), False, (), False
    yield "either-old", choose("r", "fresh", "true"), True, (), True
    yield "either-new", choose("r", "fresh", "false"), False, (), True
    yield "both-old", choose("r", "r", "true"), True, (), False
    yield "both-valid", choose("other", "fresh", "false"), False, (), False
    yield "second-move", repeat("times count:2"), True, (2,), False
    yield "reopen", repeat("times count:2", reuse=False), False, (), False
    yield "third-read", read_each("other,fresh,r"), True, (3,), False
    yield "nested", read_each("fresh,r", nested=True), True, (1, 2), False
    yield "nested-live", read_each("other,fresh", nested=True), False, (), False
    for mode in ("direct", "start"):
        for var in ("answer", "fresh"):
            yield f"hop-{mode}-{var}", relay([read_value(var)], mode), var == "answer", (), False
    yield "hop-list-old", chained("fresh,answer"), True, (), False
    yield "hop-list-new", chained("answer,fresh"), False, (), False
    yield "wait", delayed_result(), True, (), False


def observe(exe, image, name, stale, hit, answer, *, fallback_id=None):
    args = ("--read-file", DATA)
    trace = run(exe, "trace-files", image, "--effects", *args)
    events = list(map(json.loads, trace.splitlines()))
    assert events[0]["artifactSha256"] == digest(image)
    ids = {e["site"]: e["id"] for e in events if e["event"] == "site"}
    live, revoked, issued = {}, {}, set()
    moves, uses = [], []
    closes = 0
    for e in events:
        event = e["event"]
        if event == "file-open":
            assert e["state"] == "ok" and e["ticket"] not in live
            live[e["ticket"]] = (e["nextReader"], e["owner"])
        elif event == "file-move" and e["state"] == "ok":
            assert live[e["ticket"]] == (e["reader"], e["owner"])
            assert e["owner"] != e["to"]
            live[e["ticket"]] = (e["nextReader"], e["to"])
            revoked[e["reader"]] = e
            moves.append(e)
        elif event == "file-close":
            assert e["state"] == "ok" and live.pop(e["ticket"]) == (e["reader"], e["owner"])
            closes += 1
        elif event in ("file-read", "file-move"):
            uses.append(e)
            if e["state"] == "error":
                assert e["code"] == "expired" and e["reader"] in revoked
            else:
                assert e["state"] == "data" and live[e["ticket"]][0] == e["reader"]
        if "nextReader" in e:
            assert e["nextReader"] not in issued
            issued.add(e["nextReader"])
    assert not live and moves and uses
    assert len(moves) == (2 if name.startswith("hop-") or name == "reopen" else 1)
    if name.startswith("hop-"):
        first, second = moves
        assert closes == 1 and first["ticket"] == second["ticket"]
        assert first["nextReader"] == second["reader"] and first["actor"] != second["actor"]
        assert (second["actor"] == second["owner"]) == name.startswith("hop-direct-")
    if name == "reopen":
        assert closes == 3 and moves[0]["ticket"] != moves[1]["ticket"]
    assert len(uses) == {"third-read": 3, "nested": 2, "nested-live": 4}.get(name, 1)
    assert all(e["state"] == "data" for e in uses[:-1])
    use = uses[-1]
    assert (use["state"] == "error") == stale, name
    if fallback_id:
        # An out-of-range access runs the none arm. A possible expiration
        # in the some arm must point at a different statement.
        assert not stale and ids[use["site"]] == fallback_id
        assert not hit or hit["use"]["id"] != fallback_id
    if hit:
        if not fallback_id:
            assert ids[use["site"]] == hit["use"]["id"]
        assert hit["operation"] == ("file.move_read" if name == "second-move" else "file.byte_at")
        transfer, = hit["transfers"]
        primitive = (transfer["route"] or [transfer["site"]])[-1]
        assert primitive["id"] == ids[moves[-1]["site"]]
        if stale:
            assert revoked[use["reader"]] == moves[-1]
        if name.startswith(("hop-start-", "hop-list-")) or name == "wait":
            assert transfer["taskStart"]["kind"] == "match"
    audit = json.loads(run(exe, "audit-tasks", image, "--events", *args).splitlines()[-1])
    assert audit["value"] == answer and audit["fileClosers"] == closes and not audit["unread"]


def visit_ids(finding):
    return [(v["loop"]["id"], v["visit"]) for v in finding.get("iterations", [])]


def check(exe, previous, base, work, name, code, stale, visits, maybe):
    work.mkdir()
    raw, packed, image = [work / ("probe." + suffix) for suffix in ("omni", "ons", "obc")]
    key = "carry/" + name
    raw.write_bytes(pin(code, key, 1, True).encode())
    run(exe, "pack", packed, raw)
    run(exe, "build", raw, image)
    files = raw, packed, image
    before = [digest(p) for p in files]
    expected = "conditional" if maybe else "definite" if stale else "clear"
    selected = "9" if name.startswith(("hop-start-", "hop-list-")) or name == "wait" else "4"
    selector = fixed_id(key + "/1/" + selected)
    hit = None
    for path, focus in ((raw, ()), (packed, ()), (packed, (selector,))):
        report = review(exe, "review-readers", path, *focus)
        assert not report.get("unexpandedLoops") and verdict(report) == expected, (name, report)
        if expected == "clear":
            continue
        finding, = report["findings"] + report["conditional"]
        transfer, = finding["transfers"]
        if not hit:
            hit = finding
            assert tuple(v["visit"] for v in hit.get("iterations", [])) == visits
            for site in [hit["use"], transfer["site"], *(v["loop"] for v in hit.get("iterations", []))]:
                assert site["id"] == fixed_id(key + "/1/" + site["path"])
            if visits:
                view = overview(work, report)
                assert [v["visit"] for v in view["findings"][0]["iterations"]] == list(visits)
        assert finding["use"]["id"] == hit["use"]["id"]
        # Packing can renumber the tree. The enclosing loops, order of
        # visits and identity of the use must survive that renumbering.
        for v in finding.get("iterations", []):
            assert finding["use"]["path"].startswith(v["loop"]["path"] + "-")
        assert visit_ids(finding) == visit_ids(hit)
        assert transfer["site"]["id"] == hit["transfers"][0]["site"]["id"]
        if focus and selected == "9":
            assert finding["via"][0]["id"] == fixed_id(key + "/1/9-3")
    if base:
        seed = review(base / "seed.exe", "review-readers", raw)
        assert verdict(seed) == expected and not seed.get("unexpandedLoops")
        if hit:
            assert seed["findings"] + seed["conditional"] == [hit]
    answer = '성공(성공("expired"))' if stale else '성공(성공("read"))'
    for path in files:
        assert run(exe, "run", path, "--read-file", DATA) == answer, name
    observe(exe, image, name, stale, hit, answer)
    row = dict(name=name, diagnosis=expected, expired=stale, image=before[-1])
    if visits:
        row["visits"] = list(visits)
    if previous:
        old = work / "old.obc"
        run(previous, "build", raw, old)
        assert old.read_bytes() == image.read_bytes()
        assert run(previous, "run", old, "--read-file", DATA) == answer
        row["previous"] = verdict(review(previous, "review-readers", raw))
    assert [digest(p) for p in files] == before
    return row


def overview(work, report):
    client = Path(__file__).resolve().parents[1] / "experiments/ai_view/reader_view.py"
    saved = work / "report.json"
    saved.write_bytes(json.dumps(report, ensure_ascii=False).encode())
    return json.loads(run(sys.executable, "-B", "-X", "utf8", client, saved))


def limits(exe, work):
    # Analysis only. Never execute billions of iterations to check a bound.
    source = work / "bounds.omni"

    def inspect(code):
        source.write_bytes(pin(code, "bounds", 1, True).encode())
        return review(exe, "review-readers", source, "4")

    for program, expected in ((swap(4294967294), "definite"), (swap(4294967295), "clear"),
                              (rotate(4294967295), "definite")):
        result = inspect(program)
        assert verdict(result) == expected and not result.get("unexpandedLoops")
    # Bounded expansion cannot conclude the final binding from a prefix.
    result = inspect(choose("r", "fresh", "true").replace("count:2", "count:65"))
    assert verdict(result) == "clear" and result["unexpandedLoops"] == 1
    assert overview(work, result)["unexpandedLoops"] == 1
    assert inspect(repeat("times count:4294967295"))["unexpandedLoops"] == 1
    nested = "const copy value:some(fresh)"
    for _ in range(3):
        nested = loop("times count:64", nested)
    result = inspect(after([nested, read_value("fresh")]))
    assert verdict(result) == "clear" and result["unexpandedLoops"] > 0


def sample_copies(exe, work):
    """Exercise varied assignment dependencies with a separate serial calculation."""
    import random
    rng = random.Random(2657)
    totals = Counter()
    source = work / "map.omni"
    for k in range(72):
        count = rng.choice((63, 64, 65, 66, 67, 79, 96, 119, 127, 128, 129, 255))
        each_item = k % 2 == 1
        names = ["alpha", "beta", "gamma", "delta"]
        items = [rng.choice(["fresh", "r", "other"]) for _ in range(count)]
        start = ["r", "fresh", "other", "r"]
        table = dict(zip(names, start), r="r", other="other", fresh="fresh")
        setup = [f"var {a} type:file.reader value:{b}" for a, b in zip(names, start)]
        sources = names + (["item"] if each_item else []) + ["r", "other"]
        ops = [(rng.choice(names), rng.choice(sources)) for _ in range(rng.randrange(1, 7))]
        if each_item:
            ops.append((rng.choice(names), "item"))
        pick = rng.choice(names)
        for item in items:
            table["item"] = item
            for a, b in ops:
                table[a] = table[b]
        control = f"each name:item items:[{','.join(items)}]" if each_item else f"times count:{count}"
        body = loop(control, *[f"set target:{a} value:{b}" for a, b in ops])
        code = after(setup + [body, read_value(pick)])
        source.write_bytes(pin(code, "v" + str(k), 1, True).encode())
        result = review(exe, "review-readers", source, "4")
        answer = run(exe, "run", source, "--read-file", DATA)
        expired = table[pick] == "r"
        assert not result.get("unexpandedLoops")
        assert verdict(result) == ("definite" if expired else "clear"), (k, ops, pick, result)
        assert answer == ('성공(성공("expired"))' if expired else '성공(성공("read"))'), (k, answer)
        totals["expired" if expired else "read"] += 1
    return dict(seed=2657, **totals)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    for key in ("exe", "previous", "base", "report"):
        cli.add_argument("--" + key, type=Path, required=key == "exe")
    args = cli.parse_args()
    exe = args.exe.resolve(strict=True)
    previous = args.previous.resolve(strict=True) if args.previous else None
    data = digest(DATA)
    with TemporaryDirectory() as tmp:
        work = Path(tmp)
        results = [check(exe, previous, args.base, work / row[0], *row) for row in cases()]
        limits(exe, work)
        if args.report:
            sample = sample_copies(exe, work)
    assert digest(DATA) == data
    totals = Counter((row["diagnosis"], row["expired"]) for row in results)
    assert totals == {("definite", True): 20, ("conditional", True): 1,
                      ("conditional", False): 1, ("clear", False): 16}
    print("회차별 읽기표 · 38개, 실제 만료 21건 중 확정 20건과 조건부 1건, 정상 17건 중 조건부 1건, "
          "인계·읽기 위치와 최종 소유자, 긴 반복과 분석 생략 확인")
    report = dict(format="omnis-reader-carry/1", runner=digest(exe), cases=results)
    if previous:
        report["previous"] = digest(previous)
        print("이전판 진단", dict(Counter((r["previous"], r["expired"]) for r in results)))
    if args.report:
        report["copySample"] = sample
        print("추가 복사 대조", sample)
        with args.report.open("x", encoding="utf8", newline="\n") as out:
            json.dump(report, out, ensure_ascii=False, indent=2)
            out.write("\n")


if __name__ == "__main__":
    main()
