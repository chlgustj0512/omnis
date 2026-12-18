"""Check both sides of type constraints and the *old* callers of a rejected upgrade."""
import argparse
from pathlib import Path
import re
from tempfile import TemporaryDirectory

import check_binary_stream as media
from check_contract_sites import TARGETS, refusal
from check_linked_units import FULL, PUBLIC, main
from check_refactor import digest, read, run
from check_state_identity import source
from check_target import inspect
from check_type_origins import shift
from check_upgrade_contracts import actual, consumer, lock, package, review
from source_fixture import fixed_id, pin
from test_channels import fn


def constraints(exe, work, previous):
    helpers = (fn(1, "number", [], "integer", ["return 0"]) +
               fn(2, "word", [], "text", ['return "x"']) +
               fn(3, "bad", [], "result<integer,boolean>", ["return err(true)"]) +
               fn(4, "read0", [], "result<integer,text>", ["return ok(2)"]))

    def key(path):
        return fixed_id("origin/0/" + path)

    def issue(expr, setup=(), *, plain=False, kind="", pinned=True):
        statement = "const xs " + ("type:" + kind + " " if kind else "") + "value:" + expr
        code = helpers + fn(5, "main", [], "integer" if plain else "result<integer,text>",
                            [*setup, statement, "return 1" if plain else "return ok(1)"])
        src = source(work, pin(code, "origin", 0, True) if pinned else code)
        err = refusal(exe, src, [], "E_TYPE", "source")
        if previous:
            old = inspect(previous, src, error="E_TYPE")["error"]
            for k in ("code", "file", "line", "path", "id", "contract"):
                assert old.get(k) == err.get(k)
        if pinned:
            assert err["id"] == key(f"5-{2+len(setup)}")
        return err["typeProblem"]

    for text, position, basis, left, right in [
        ("[number(),word()]", [2], 1, 1, 2),
        ("[word(),number()]", [2], 1, 2, 1),
        ("[없음,some(number()),some(word())]", [3], 2, 1, 2),
        ("[[],[number()],[word()]]", [3], 2, 1, 2),
        ("[전파(성공(word())),number()]", [1, "propagate", "ok"], 2, 1, 2),
    ]:
        p = issue(text)
        assert p["context"] == position and p["basisItem"] == basis
        for field, wanted in (("basis", left), ("actual", right)):
            side = p[field]
            assert side.get("source", side.get("partSource"))["id"] == key(f"{wanted}-1"), p
    assert issue("[number(),2,word()]")["basisItem"] == 1
    p = issue("[1,1/2,word()]")
    assert p["basisItem"] == 2 and p["basis"] == {"type": "분수"}
    p = issue("[number(),word()]", kind="list<integer>")
    assert "basis" not in p and p["context"] == [2]
    p = issue("[전파(실패(7)),number()]")
    assert "basis" not in p and p["failureOf"]["id"] == key("5-1")
    assert issue("[err(7),result<integer,text>.ok(2)]")["basisItem"] == 2
    for op, expr in (("append", "list.append([number()],word())"),
                     ("replace", "list.replace([number()],1,word())")):
        p = issue(expr)
        assert p["context"] == [op, "item"]
        assert p["collection"]["partSource"]["id"] == key("1-1")
        assert p["actual"]["source"]["id"] == key("2-1")
    p = issue("list.at([number()],word())")
    assert p["context"] == ["at", "index"] and "collection" not in p
    p = issue("list.replace([number()],word(),word())")
    assert p["context"] == ["replace", "index"] and "collection" not in p
    p = issue("[propagate(read0()), word()]")
    assert p["basis"]["successOf"]["id"] == key("4-1")
    assert issue("[number(),propagate(read0())]", kind="list<text>")["context"] == [1]
    p = issue("propagate(read0())", kind="text")
    assert p["actual"]["successOf"]["id"] == key("4-1")
    p = issue("전파(word())")
    assert p["reason"] == "not-result" and p["actual"]["source"]["id"] == key("2-1")
    p = issue("전파(bad())", plain=True)
    assert p["reason"] == "return-type" and p["enclosing"]["id"] == key("5-1")
    assert "operandSource" not in p
    p = issue("전파(bad())", pinned=False)
    assert p["reason"] == "failure-type" and "id" not in p["enclosing"]
    assert p["actual"]["type"] == "판정" and p["expected"]["type"] == "글자"
    p = issue("전파(copy0)", ("const x value:bad()", "const copy0 value:x"))
    assert p["operandSource"]["id"] == key("5-3") and p["inferredFrom"]["id"] == key("3-1")
    # No sibling inference through a different function's input declaration.
    inside = fn(1, "consume", [("x", "integer")], "integer", ["return x"])
    code = inside + fn(2, "main", [], "integer", ["const xs value:[1,consume(true)]", "return 0"])
    failure = refusal(exe, source(work, code), [], "E_TYPE", "source")
    assert "basis" not in failure["typeProblem"] and "context" not in failure["typeProblem"]


def spans(group, changes, callee, lines):
    # Physical byte positions in the checked text without its optional BOM.
    raw = group[3].read_bytes().removeprefix(b"\xef\xbb\xbf")
    matches = list(re.finditer(re.escape(callee.encode()), raw))
    assert len(matches) == len(lines)
    assert len(changes) == len(lines)
    for item, m, expected in zip(changes, matches, lines, strict=True):
        assert (item["startByte"], item["endByte"]) == m.span()
        assert item["line"] == expected and raw.splitlines()[expected-1].decode().split()[0] == item["path"]
        if "id" in item:
            assert item["id"].encode() in raw.splitlines()[expected-1]


def rejected_upgrade(exe, work, previous):
    body = fn(1, "읽기" + PUBLIC, [], "result<integer,text>", ["return ok(7)"])
    old = package(exe, work, "base", body)
    new = package(exe, work, "next", body.replace("integer,text", "integer,boolean"))
    twin = package(exe, work, "twin", body, key="other")
    manifest = lock(exe, old)
    lock(exe, new)
    captured = consumer(work, "captured", main("ok(x)", "result<integer,text>",
                        ["const r value:A::읽기()", "const x value:전파(r)"]), manifest, old)
    nested = consumer(work, "nested", main("ok(전파(A::읽기())+propagate(A::읽기()))",
                        "result<integer,text>"), manifest, old)
    nested[3].write_bytes(b"\xef\xbb\xbf" + nested[3].read_bytes().replace(b"\n", b"\r\n"))
    outside = consumer(work, "outside", main("1"), manifest, old)
    broken = consumer(work, "broken", main("none=none", "boolean"), manifest, old)
    cases = [captured, nested, outside, broken]
    statuses = ["candidate-error", "candidate-error", "checked", "baseline-error"]
    rows = review(exe, new, *cases, expected=statuses)
    assert rows == review(exe, new, *reversed(cases), expected=statuses[::-1])[::-1]
    assert "changedOutputs" not in rows[3]["diagnostic"]
    for g, row, want, lines in zip(cases[:2], rows[:2], ["성공(7)", "성공(14)"], [[4], [4, 4]], strict=True):
        actual(exe, g, old, want)
        error = actual(exe, g, new, None, "E_TYPE")
        d = row["diagnostic"]
        assert error["typeProblem"] == d["typeProblem"]
        change, = d["changedOutputs"]
        assert change["before"]["id"] == change["after"]["id"] == fixed_id("lib/0/1-1")
        assert change["beforeType"] == "result<integer,text>" and change["afterType"] == "result<integer,boolean>"
        spans(g, change["previousCalls"], "A::읽기", lines)
        assert all(a["id"] == fixed_id(g[1] + "/0/1-2") for a in change["previousCalls"])
        for target in TARGETS:
            refusal(exe, g[3], ["--lock", new.with_suffix(".lock"), "--library", new, *target], "E_TYPE", "source")
    if previous:
        prior = review(previous, new, *cases, expected=statuses)
        for row in prior[:2]:
            assert not {"changedOutputs", "typeProblem"}.intersection(row["diagnostic"])

    # Same spelling, different identities. A string and an identically named
    # function from a second package must not be counted as calls into A.
    dual = work / "dual.lock"
    run(exe, "lock", dual, old, "M", "A", twin, "M", "B")
    code = main("ok(전파(A::읽기())+전파(B::읽기()))", "result<integer,text>",
                ['const note value:"A::읽기()"'])
    both = consumer(work, "both", code, dual, twin, old)
    d = review(exe, new, both, expected=["candidate-error"])[0]["diagnostic"]
    change, = d["changedOutputs"]
    site, = change["previousCalls"]
    raw = both[3].read_bytes()
    assert raw[site["startByte"]:site["endByte"]] == "A::읽기".encode()
    assert site["id"] == fixed_id("both/0/1-3") and site["line"] == 5
    replaced = package(exe, work, "replaced", body.replace("integer,text", "integer,boolean"),
                       replace=(fixed_id("lib/0/1-1"), fixed_id("different-output")))
    row, = review(exe, replaced, nested, expected=["candidate-error"])
    change, = row["diagnostic"]["changedOutputs"]
    assert change["change"] == "replaced" and change["after"]["id"] == fixed_id("different-output")
    # The changed producer can be the *earlier* list item, even when the
    # later integer is what triggered the refusal.
    first = package(exe, work, "first", fn(1, "수" + PUBLIC, [], "integer", ["return 1"]), key="data")
    other = package(exe, work, "other", fn(1, "수" + PUBLIC, [], "text", ['return "x"']), key="data")
    app = consumer(work, "list0", main("list.length(xs)", setup=["const xs value:[A::수(),7]"]),
                   lock(exe, first), first)
    row, = review(exe, other, app, expected=["candidate-error"])
    d = row["diagnostic"]
    assert d["typeProblem"]["basisItem"] == 1 and d["typeProblem"]["context"] == [2]
    change, = d["changedOutputs"]
    assert change["after"]["id"] == d["typeProblem"]["basis"]["source"]["id"] == fixed_id("data/0/1-1")
    spans(app, change["previousCalls"], "A::수", [4])


def crowded(exe, work, previous):
    # A text occurrence is not a resolved call. Do not pay for reporting
    # every caller on an ordinary refusal, but never omit one on expansion.
    body = fn(1, "읽기" + PUBLIC, [], "result<integer,text>", ["return ok(1)"])
    old = package(exe, work, "old", body)
    new = package(exe, work, "new", body.replace(",text>", ",boolean>"))
    count = 512
    code = main("ok(x)", "result<integer,text>", ["var x type:integer value:0"] +
                ["set target:x value:전파(A::읽기())"] * count)
    group = consumer(work, "wide", code, lock(exe, old), old)
    first, = review(exe, new, group, expected=["candidate-error"])
    if previous:
        prior, = review(previous, new, group, expected=["candidate-error"])
        assert "changedOutputs" not in prior["diagnostic"]
        assert prior["diagnostic"]["id"] == first["diagnostic"]["id"]
    summary, = first["diagnostic"]["changedOutputs"]
    assert summary["previousCallCount"] == count and not summary["previousCallsComplete"]
    assert len(summary["previousCalls"]) == 2
    for field in ("id", "ownerId"):
        row, = review(exe, new, group, expected=["candidate-error"], focus=summary["after"][field])
        detail, = row["diagnostic"]["changedOutputs"]
        assert detail["previousCallCount"] == count and detail["previousCallsComplete"]
        assert detail["previousCalls"][:2] == summary["previousCalls"]
        spans(group, detail["previousCalls"], "A::읽기", range(5, count + 5))
        assert row["sourceTextSha256"] == first["sourceTextSha256"]
        assert row["candidateLockSha256"] == first["candidateLockSha256"]
        assert row["diagnostic"]["typeProblem"] == first["diagnostic"]["typeProblem"]

    # The old output may no longer exist in the candidate. Both identities
    # must still open the complete reference list of the locked consumer.
    replaced = package(exe, work, "replaced", body.replace(",text>", ",boolean>"),
                       replace=(fixed_id("lib/0/1-1"), fixed_id("replacement")))
    for focus in (summary["before"]["id"], fixed_id("replacement")):
        row, = review(exe, replaced, group, expected=["candidate-error"], focus=focus)
        change, = row["diagnostic"]["changedOutputs"]
        assert change["change"] == "replaced" and change["previousCallsComplete"]
        assert change["previousCalls"] == detail["previousCalls"]


def altered_media(work, lib):
    package = read(lib)
    output, = [n for n in package["nodes"] if n["kind"] == "output" and isinstance(n["attributes"]["type"], list)]
    previous = output["attributes"]["type"]
    new = [*previous[:2], "text"]
    output["attributes"]["type"] = new
    changed = 0
    for node in package["nodes"]:
        if node["kind"] != "return":
            continue
        value = node["attributes"]["value"]
        if value[:2] != ["variant", previous]:
            continue
        value[1] = new
        if value[2] == "err":
            value[3] = ["text", "E_DECODE"]
            changed += 1
    assert changed == 6
    candidate = work / "trial.ons"
    candidate.write_bytes(media.serialize(package))
    return candidate, output["id"], previous, new


def inline_app(exe, work, lib, src):
    # Keep the library's IDs, then move the app roots behind the reader.
    header = work / (lib.stem + "-" + src.stem + "-reader.omni")
    run(exe, "unpack", lib, header, "--lang", "ko", "--compact")
    app = pin(src.read_text(encoding="utf8"), src.stem, 0, False)
    text = header.read_text(encoding="utf8").rstrip() + "\n" + shift(app, len(read(lib)["roots"]))
    inline = work / (lib.stem + "-" + src.stem + "-inline.omni")
    inline.write_bytes(text.encode())
    return inline


def real_apps(exe, work, previous):
    old = media.LIB
    groups = []
    before = digest(old), digest(media.LOCK)
    for name, dataset in (("녹음", media.audio), ("지형", media.maps)):
        src = work / (name + ".omni")
        src.write_bytes((media.APPS / src.name).read_bytes())
        groups.append(["--consumer", name, media.LOCK, src, old])
        cases = list(dataset())
        image = media.build(exe, src, work / (name + "-base.obc"))
        inline = inline_app(exe, work, old, src)
        single = inline.with_suffix(".obc")
        run(exe, "build", inline, single)
        for raw, expected in cases:
            data = work / "input.bin"
            result = media.check_case(exe, image, data, raw, expected)
            assert media.check_case(exe, single, data, raw, expected) == result
        if previous:
            prior = media.build(previous, src, work / (name + "-prior.obc"))
            assert prior.read_bytes() == image.read_bytes()
    candidate, key, a, b = altered_media(work, old)
    after = candidate.with_suffix(".lock")
    run(exe, "lock", after, candidate, "바이트", "바이트")
    statuses = ["candidate-error", "candidate-error"]
    rows = review(exe, candidate, *groups, expected=statuses)
    assert rows == review(exe, candidate, *reversed(groups), expected=statuses)[::-1]
    for group, row, owner in zip(groups, rows, ("표본구간", "누적"), strict=True):
        d = row["diagnostic"]
        p = d["typeProblem"]
        assert p["kind"] == "propagation" and p["reason"] == "failure-type"
        assert p["enclosing"]["owner"] == owner and p["actual"]["type"] == "글자"
        assert p["expected"]["record"]["id"] == a[2][1] and p["operandSource"]["id"] == key
        change, = d["changedOutputs"]
        assert change["previousCallsComplete"] and change["previousCallCount"] == len(change["previousCalls"])
        assert change["change"] == "type" and change["beforeType"] == a and change["afterType"] == b
        assert change["before"]["id"] == change["after"]["id"] == key
        lines = [i for i, line in enumerate(group[3].read_text(encoding="utf8").splitlines(), 1)
                 if "바이트::정수읽기(" in line]
        assert len(lines) == (2 if group[1] == "녹음" else 1)
        spans(group, change["previousCalls"], "바이트::정수읽기", lines)
        assert all("id" not in x for x in change["previousCalls"])
        assert d["line"] == lines[0]
        inline = inline_app(exe, work, candidate, group[3])
        issue = refusal(exe, inline, [], "E_TYPE", "source")
        assert issue["id"] == fixed_id(group[1] + "/0/" + d["path"])
        inside = issue["typeProblem"]
        assert inside["operandSource"]["id"] == key and inside["enclosing"]["owner"] == owner
        assert inside["expected"]["record"]["id"] == a[2][1] and inside["actual"] == p["actual"]
        for extra in ([], FULL):
            opts = ["--lock", after, "--library", candidate, *extra]
            actual_error = refusal(exe, group[3], opts, "E_TYPE", "source")
            assert actual_error["typeProblem"] == p and actual_error["path"] == d["path"]
        if previous:
            err = inspect(previous, group[3], *opts, error="E_TYPE")["error"]
            assert "typeProblem" not in err and err["path"] == d["path"]
        assert (media.APPS / group[3].name).read_bytes() == group[3].read_bytes()
    assert before == (digest(old), digest(media.LOCK))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--exe", required=True, type=Path)
    cli.add_argument("--previous", type=Path)
    args = cli.parse_args()
    exe = args.exe.resolve(strict=True)
    prev = args.previous.resolve(strict=True) if args.previous else None
    for check in (constraints, rejected_upgrade, crowded, real_apps):
        with TemporaryDirectory() as tmp:
            check(exe, Path(tmp), prev)
    print("자료형 근거 · 목록·전파·잘못된 입력 구별, 호출 위치 512곳, "
          "녹음·지형 단일 파일과 패키지의 값·실패·호출 3곳, 원본 보존" + (", 구판 대조" if prev else ""))
