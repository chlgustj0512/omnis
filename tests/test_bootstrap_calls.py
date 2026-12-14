"""Exercise live Omnis call resolution in the bootstrap compiler, including offline package links."""
import argparse
from functools import partial
import json
from pathlib import Path
import statistics
import subprocess
import tempfile
import time
import unicodedata

from test_bootstrap_bind import rebuild
from test_bootstrap_expr import EXE, ROOT, corpus, digest, prepare, run, run_examples
from build_expr import BIND_LINKER, FLOW_SOURCE, checked_locals, compile_program, prepare_binder
from source_fixture import fixed_id, pin

GAME = ROOT / "examples/modules/대회점수.omni"
LIB = ROOT / "examples/modules/점수.ons"
LOCK = ROOT / "examples/imports/점수.lock"
START = ROOT / "examples/imports/시작.omni"
DEFAULT_OUT = ROOT / "output/bootstrap-calls-0.23"


def execute(artifact):
    value = run([EXE, "run", artifact]).decode().strip()
    assert value == "[17, 14]", value
    return value


def diagnostic(command, code):
    result = subprocess.run(command, capture_output=True, timeout=120)
    assert result.returncode and code.encode() in result.stderr and not result.stdout, (command, result)
    return result.stderr.decode().strip()


def packaged(work, source, key):
    pinned = work / f"{key}.omni"
    package = work / f"{key}.ons"
    pinned.write_text(pin(source, key, 1, True), encoding="utf8")
    run([EXE, "pack", package, pinned])
    return package


def focused(work, binder, build, out):
    view = partial(checked_locals, compiler=binder, calls=True)
    text = GAME.read_text(encoding="utf8")
    base = packaged(work, text, "score")
    before = json.loads(base.read_bytes())
    statement = fixed_id("score/1/5-2")
    query = view(base, statement=statement)
    rows = query["calls"]
    assert [r["target"]["id"] for r in rows] == [fixed_id(f"score/1/{i}") for i in (2, 1, 4, 3)]
    assert [r["index"] for r in rows] == list(range(4))
    assert all([a["slot"] for a in r["arguments"]] == [1, 0] for r in rows)
    assert rows[0]["arguments"][1]["canonicalType"] == ["record", rows[1]["target"]["id"]]
    assert rows[2]["arguments"][1]["canonicalType"] == ["record", rows[3]["target"]["id"]]
    assert rows == [r for r in view(base)["calls"] if r["statement"]["id"] == statement]
    assert view(GAME, statement="5-1")["calls"] == []
    physical = work / "재배치.omni"
    physical.write_bytes(b"\xef\xbb\xbf" + unicodedata.normalize("NFD", "\r\n".join(reversed(text.splitlines()))).encode())
    assert view(physical, statement="5-2")["calls"] == view(GAME, statement="5-2")["calls"]
    diagnostic([BIND_LINKER, "--call-contracts", "--call-view", base, "5-2", binder], "E_VIEW")
    # Use the declaration returned by the compiler as the patch target.
    target = rows[0]["arguments"][0]["target"]["id"]
    revised = work / "renamed.ons"
    run([EXE, "patch", base, query["revision"], revised, target, "name", "결승배수"])
    after = json.loads(revised.read_bytes())
    a, b = ({n["id"]: n for n in d["nodes"]} for d in (before, after))
    assert a.keys() == b.keys() and [k for k in a if a[k] != b[k]] == [target]
    new_rows = view(revised, statement=statement)["calls"]
    assert new_rows[0]["arguments"][0]["target"]["name"] == "결승배수"
    assert new_rows[2]["arguments"][0]["target"]["name"] == "배수"
    stale = work / "stale.ons"
    diagnostic([EXE, "patch", revised, query["revision"], stale, target, "name", "x"], "E_REVISION")
    assert not stale.exists()
    checked = []
    for i, src in enumerate((GAME, base, revised, physical)):
        ours, standard = work / f"own{i}.obc", work / f"seed{i}.obc"
        receipt = build(src, ours)
        run([EXE, "build", src, standard])
        assert ours.read_bytes() == standard.read_bytes()
        checked.append({"value": execute(ours), "sha256": digest(ours), **receipt})
    before_text = pin(text, "score", 1, True)
    label = fixed_id("score/1/2")
    formal = fixed_id("score/1/2-2")
    old_labels = work / "old-labels.omni"
    old_labels.write_text(before_text.replace("본선::점수(배수:2", f'다른::옛함수@"{label}"(옛배수@"{formal}":2'), encoding="utf8")
    traced = view(old_labels, statement="5-2")["calls"][0]
    assert traced["target"]["id"] == label and traced["arguments"][0]["target"]["id"] == formal
    assert execute(old_labels) == execute(base)
    (out / "대회.ons").write_bytes(base.read_bytes())
    (out / "본선입력이름변경.ons").write_bytes(revised.read_bytes())
    return {"statementId": statement, "before": query, "after": new_rows, "preservedIds": len(a),
            "onlyChanged": target, "staleRejected": True, "normalizedAndReordered": True, "images": checked}


def links(work, binder, build, out):
    def compare(src, lock, packages, label, expected):
        ours, seed = work / f"{label}.obc", work / f"{label}-seed.obc"
        receipt = build(src, ours, lock=lock, libraries=packages)
        run([EXE, "link", seed, lock, src, *packages])
        assert ours.read_bytes() == seed.read_bytes()
        value = run([EXE, "run", ours]).decode().strip()
        assert value == expected, value
        return {"value": value, "bytes": ours.stat().st_size, "sha256": digest(ours), **receipt}

    def rejected(src, lock, packages, code):
        candidate = work / "rejected.obc"
        control = diagnostic([EXE, "link", candidate, lock, src, *packages], code)
        try:
            build(src, candidate, lock=lock, libraries=packages)
        except ValueError as exc:
            assert str(exc) == control and not candidate.exists(), (exc, control)
        else:
            raise AssertionError("invalid linked program accepted")
        return control.replace(str(work), "<trial>")

    linked = compare(START, LOCK, [LIB], "league", "12")
    view = checked_locals(START, binder, calls=True, statement="1-3", lock=LOCK, libraries=[LIB])
    target = view["calls"][0]["target"]
    assert target["module"] == "경기" and target["unit"] == 1 and target["name"] == "계산"
    units = json.loads(run([EXE, "impact-linked", target["id"], LOCK, START, LIB]))["units"]
    assert units == view["units"] and view["lockSha256"] == digest(LOCK)
    assert view["calls"][0]["arguments"][0]["canonicalType"][0] == "record"
    (out / "가져온리그.obc").write_bytes((work / "league.obc").read_bytes())
    # Identical library filenames and module/field/parameter names across
    # two pinned packages. Their UUIDs and nominal types must stay separate.
    packs = []
    for i in range(2):
        folder = work / str(i)
        folder.mkdir()
        code = ("1 record R module:M visibility:public\n1-1 field v type:integer\n"
                "2 function f module:M visibility:public\n2-1 input x type:R\n"
                f"2-2 output integer\n2-3 return x.v+{i+1}\n"
                "3 function secret module:M\n3-1 output integer\n3-2 return 99\n")
        pkg = packaged(folder, code, f"library{i}")
        same_name = folder / "library.ons"
        same_name.write_bytes(pkg.read_bytes())
        packs.append(same_name)
    lock = work / "both.lock"
    run([EXE, "lock", lock, packs[0], "M", "A", packs[1], "M", "B"])
    src = work / "client.omni"
    def client(value, result="list<integer>"):
        src.write_text(f"1 function main\n1-1 output {result}\n1-2 return {value}\n", encoding="utf8")
    client("[A::f(A::R(v:4)), B::f(B::R(v:4))]")
    first = compare(src, lock, packs, "first", "[5, 6]")
    second = compare(src, lock, packs[::-1], "second", "[5, 6]")
    assert first["sha256"] == second["sha256"]
    call_view = checked_locals(src, binder, calls=True, lock=lock, libraries=packs)
    assert len(call_view["units"]) == 3
    target_ids = [r["target"]["id"] for r in call_view["calls"] if r["kind"] == "call"]
    assert set(target_ids) == {fixed_id(f"library{i}/1/2") for i in range(2)}
    errors = {}
    client("A::f(B::R(v:4))", "integer")
    errors["nominal"] = rejected(src, lock, packs, "E_TYPE")
    client('A::secret@"' + fixed_id("library0/1/3") + '"()', "integer")
    errors["privateId"] = rejected(src, lock, packs, "E_VISIBILITY")
    errors["duplicateLibrary"] = rejected(src, lock, [packs[0], packs[0]], "E_IMPORT")
    errors["missingLibrary"] = rejected(src, lock, packs[:1], "E_IMPORT")
    changed = work / "changed.ons"
    rev = json.loads(packs[0].read_bytes())["revision"]
    run([EXE, "patch", packs[0], rev, changed, fixed_id("library0/1/2"), "name", "g"])
    errors["revision"] = rejected(src, lock, [changed, packs[1]], "E_REVISION")
    return {"league": linked, "selected": view, "twoPackages": first, "reverseOrder": second,
            "distinctCalls": target_ids, "errors": errors}


def errors(work, binder, build):
    text = GAME.read_text(encoding="utf8")
    pinned = pin(text, "score", 1, True)
    wrong = fixed_id("score/1/4-2")
    variants = {
        "private": (text.replace("함수 점수 모듈:본선 범위:공개", "함수 점수 모듈:본선"), "E_VISIBILITY"),
        "unknown": (text.replace("본선::점수(", "없는::점수("), "E_NAME"),
        "unknown-input": (text.replace("배수:2", "다른값:2"), "E_ARGUMENT"),
        "input-id": (pinned.replace("배수:2", f'배수@"{wrong}":2', 1), "E_ID"),
        "positional": (text.replace("배수:2", "2", 1), "E_ARGUMENT"),
        "duplicated": (text.replace("선수:본선::기록", "배수:본선::기록"), "E_ARGUMENT"),
        "record-input": (text.replace("감점:3", "모르는칸:3", 1), "E_FIELD"),
        "record-id": (pinned.replace("감점:3", f'감점@"{wrong}":3', 1), "E_ID"),
        "required": (text.replace("감점:3,득점:10", "감점:3", 1), "E_ARGUMENT"),
    }
    diagnostics = {}
    for name, (source, code) in variants.items():
        path = work / f"{name}.omni"
        path.write_text(source, encoding="utf8")
        control = diagnostic([EXE, "check", path], code)
        checked = diagnostic([BIND_LINKER, "--call-contracts", "--call-view", path, binder], code)
        assert control == checked
        diagnostics[name] = checked.replace(str(work), "<trial>")
    # A counterfactual checker must change the real compiler's outcome.
    policy = work / "strict.omni"
    content = (work / "호출검사기.omni").read_text(encoding="utf8")
    policy.write_text(content.replace('scope!=moduleName 그리고 visibility="module"', 'scope!=moduleName'), encoding="utf8")
    strict = work / "strict.obc"
    run([EXE, "build", policy, strict])
    candidate = work / "forbidden.obc"
    try:
        build(GAME, candidate, binding_compiler=strict)
    except ValueError as exc:
        assert "E_VISIBILITY" in str(exc) and not candidate.exists()
    else:
        raise AssertionError("the compiler ignored the modified access contract")
    # The access decision may call other pure Omnis functions. Check the
    # whole reachable graph before running even the first source query.
    effectful = work / "effect.omni"
    effectful.write_text(content.replace('5-9 반환 "allowed"', '5-9 반환 helper()') + (
        '\n8 function helper module:호출계약\n8-1 output text\n8-2 match value:task.start(worker())\n'
        '8-2-1 case pattern:err(why)\n8-2-1-1 return "module"\n'
        '8-2-2 case pattern:ok(handle)\n8-2-2-1 match value:task.wait(handle)\n'
        '8-2-2-1-1 case pattern:ok(v)\n8-2-2-1-1-1 return "allowed"\n'
        '8-2-2-1-2 case pattern:err(why2)\n8-2-2-1-2-1 return "module"\n'
        '9 function worker module:호출계약\n9-1 output result<integer,text>\n9-2 return ok(1)\n'), encoding="utf8")
    image = work / "effect.obc"
    run([EXE, "build", effectful, image])
    diagnostic([BIND_LINKER, "--call-contracts", "--call-view", GAME, image], "E_FOLD_EFFECT")
    return {"exactDiagnostics": diagnostics, "changedOmnisRuleRejectedGame": True, "effectfulCheckerRejected": True}


def order(work, binder, build):
    prefix = ("1 function f\n1-1 input a type:integer\n1-2 input b type:integer\n1-3 output integer\n"
              "1-4 return a-b\n2 function main\n2-1 output result<integer,text>\n2-2 return ")
    fail = '전파(result<integer,text>.err("첫인자"))'
    cases = {"early": (f"ok(f(b:{fail},a:1%0))", '실패("첫인자")'),
             "reverse": (f"ok(f(a:1%0,b:{fail}))", "E_ZERO_DIVIDE")}
    records = {}
    for name, (expr, expected) in cases.items():
        src, seed, own = (work / f"{name}{suffix}" for suffix in (".omni", "-seed.obc", ".obc"))
        src.write_text(prefix + expr + "\n", encoding="utf8")
        run([EXE, "build", src, seed])
        build(src, own)
        assert seed.read_bytes() == own.read_bytes()
        if name == "early":
            for path in (src, seed, own):
                assert run([EXE, "run", path]).decode().strip() == expected
        else:
            native_error = diagnostic([EXE, "run", seed], expected)
            assert diagnostic([EXE, "run", own], expected) == native_error
        records[name] = {"sha256": digest(own), "expect": expected}
    src = work / "copy.omni"
    src.write_text('1 record R\n1-1 field n type:integer\n1-2 field tag type:option<text>\n'
                   '2 function main\n2-1 output integer\n2-2 const r value:R(n:1)\n'
                   '2-3 return 묶음.복사(r,n:7).n\n', encoding="utf8")
    selected = checked_locals(src, binder, calls=True, statement="2-3")
    assert [r["kind"] for r in selected["calls"]] == ["field", "copy"]
    assert selected["calls"][1]["arguments"][0]["target"]["path"] == "1-1"
    own = work / "copy.obc"
    build(src, own)
    assert run([EXE, "run", own]).strip() == b"7"
    # The maximal valid call uses all formal slots in reverse source order.
    src = work / "sixteen.omni"
    params = [f"p{i}" for i in range(16)]
    rows = ["1 function f", *[f"1-{i+1} input {p} type:integer" for i,p in enumerate(params)],
            "1-17 output integer", "1-18 return p0-p15", "2 function main", "2-1 output integer",
            "2-2 return f(" + ",".join(f"p{i}:{i}" for i in reversed(range(16))) + ")"]
    src.write_text("\n".join(rows) + "\n", encoding="utf8")
    args = checked_locals(src, binder, calls=True, statement="2-2")["calls"][0]["arguments"]
    assert [a["slot"] for a in args] == list(reversed(range(16)))
    max_image = work / "sixteen.obc"
    build(src, max_image)
    assert run([EXE, "run", max_image]).strip() == b"-15"
    return {"evaluation": records, "copyAndField": selected, "maxFormalSlots": [a["slot"] for a in args]}


def costs(work, binder, expr, flow):
    ms = {k: [] for k in ("seed", "locals", "calls")}
    names = list(ms)
    for i in range(5):
        hashes = []
        rotate = i % len(names)
        for name in names[rotate:] + names[:rotate]:
            dest = work / f"{name}-{i}.obc"
            start = time.perf_counter()
            if name == "seed":
                run([EXE, "build", GAME, dest])
            else:
                compile_program(GAME, dest, compiler=expr, flow_compiler=flow, binding_compiler=binder,
                                calls=name == "calls")
            ms[name].append(round(1000*(time.perf_counter()-start), 3))
            hashes.append(digest(dest))
        assert len(set(hashes)) == 1
    return {"samplesMs": ms, "medianMs": {k: statistics.median(v) for k, v in ms.items()}}


def view_costs(work, binder):
    # Benchmark dependencies belong to the measurement suite, not the compiler.
    from benchmark import Counts
    from compare import wire
    count = Counts()
    text = GAME.read_text(encoding="utf8")
    results = {}
    for functions in (3, 24, 97):
        key = f"call-view-{functions}"
        extra = "".join(f"\n{n} 함수 연습{n}\n{n}-1 출력 목록<정수>\n{n}-2 반환 주함수()\n"
                        for n in range(6, functions + 3))
        base = packaged(work, text + extra, key)
        all_rows = checked_locals(base, binder, calls=True)
        statement = fixed_id(f"{key}/1/5-2")
        one = checked_locals(base, binder, calls=True, statement=statement)
        assert one == {**all_rows, "calls": [r for r in all_rows["calls"] if r["statement"]["id"] == statement]}
        targets = [record["arguments"][0]["target"]["id"] for record in one["calls"]
                   if record["kind"] == "call" and record["target"]["module"] == "본선"]
        target, = targets
        assert target == fixed_id(f"{key}/1/2-2")
        dest = work / f"edited-{functions}.ons"
        change = {"op": "patch", "revision": one["revision"], "id": target, "key": "name", "value": "결승배수"}
        run([EXE, "patch", base, change["revision"], dest, target, "name", change["value"]])
        assert execute(dest) == "[17, 14]"
        old, new = ({n["id"]: n for n in json.loads(p.read_bytes())["nodes"]} for p in (base, dest))
        assert old.keys() == new.keys() and [k for k in old if old[k] != new[k]] == [target]
        receipt = {"verified": True, "revision": json.loads(dest.read_bytes())["revision"]}
        measured = {}
        for name, query, reply in (("full", {"op":"show-calls"}, all_rows),
                                   ("selected", {"op":"show-calls", "atStatement":statement}, one)):
            measured[name] = {"read": count(wire(reply)), "rows": len(reply["calls"]),
                              "exchange": count(wire([query, reply, change, receipt]))}
        results[str(functions)] = {"functions": functions, "sourceTokens": count(text + extra),
                                   "changeTokens": count(wire(change)), "views": measured,
                                   "renamedId": target, "ids": len(old), "modelCalls": 0}
    return {"cases": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite", choices=("self", "corpus", "examples", "focused", "links", "errors", "order", "time", "views"))
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    args.out.mkdir(exist_ok=True, parents=True)
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as tmp:
        work = Path(tmp)
        expr = prepare(work)
        binder = prepare_binder(work, None, EXE, calls=True)
        flow = work / "flow.obc"
        run([EXE, "build", FLOW_SOURCE, flow])
        build = partial(compile_program, compiler=expr, flow_compiler=flow, binding_compiler=binder, calls=True)
        if args.suite == "self":
            result = rebuild(work, expr, flow, binder, args.out, contract_source=work / "호출검사기.omni",
                             calls=True, game_source=GAME, verify_game=execute)
            for generation in result["generations"][1:]:
                assert all(s["localContracts"]["memberPositions"] for s in generation["builds"])
        elif args.suite == "corpus":
            result = corpus(work, expr, EXE, build)
        elif args.suite == "examples":
            result = run_examples(work, expr, args.out, build)
        elif args.suite == "focused":
            result = focused(work, binder, build, args.out)
        elif args.suite == "links":
            result = links(work, binder, build, args.out)
        elif args.suite == "errors":
            result = errors(work, binder, build)
        elif args.suite == "order":
            result = order(work, binder, build)
        elif args.suite == "views":
            result = view_costs(work, binder)
        else:
            result = costs(work, binder, expr, flow)
    result.update({"compilerSha256": digest(EXE), "linkerSha256": digest(BIND_LINKER),
                   "vmSha256": digest(BIND_LINKER.with_name("omnis-local-vm.dll"))})
    (args.out / f"{args.suite}.json").write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf8")
    print("PASS", args.suite)


if __name__ == "__main__":
    main()
