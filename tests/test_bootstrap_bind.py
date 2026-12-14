"""Exercise the live Omnis binding/type contracts and the OBC programs built using them."""
import argparse
from functools import partial
import json
from pathlib import Path
import statistics
import subprocess
import tempfile
import time
import unicodedata

from test_bootstrap_expr import EXE, ROOT, corpus, digest, equivalent, output, prepare, run, run_examples
from build_expr import BIND_LINKER, BIND_SOURCE, FLOW_SOURCE, checked_locals, compile_program
from source_fixture import fixed_id, pin

GAME = ROOT / "examples/values/두갈래보상.omni"


def reward(artifact):
    rows = {}
    for arg, expected in (("있음(0)", "0"), ("있음(7)", "7"), ("없음", "1/2")):
        actual = output(EXE, artifact, ["보상", "--arg", arg])
        assert actual == (0, expected), (artifact, arg, actual)
        rows[arg] = expected
    return rows


def rebuild(work, expr, flow, binder, out, *, contract_source=BIND_SOURCE, calls=False, context=False, operators=False, widths=False,
            game_source=GAME, verify_game=reward):
    sources = (work / "식생성기.omni", FLOW_SOURCE, contract_source)
    images = (expr, flow, binder)
    history = [{"digests": [digest(p) for p in images]}]
    for generation in (2, 3):
        previous = images
        build = partial(compile_program, compiler=previous[0], flow_compiler=previous[1],
                        binding_compiler=previous[2], calls=calls, context=context, operators=operators, widths=widths)
        images = tuple(work / f"g{generation}-{s.stem}.obc" for s in sources)
        start = time.perf_counter()
        stats = [build(src, dest) for src, dest in zip(sources, images, strict=True)]
        assert all(a.read_bytes() == b.read_bytes() for a, b in zip(previous, images, strict=True))
        assert all(s["localContracts"]["layouts"] and s["localContracts"]["typeChecks"] for s in stats)
        history.append({"digests": [digest(p) for p in images], "builds": stats,
                        "seconds": round(time.perf_counter()-start, 3)})
    game = work / "reward.obc"
    compile_program(game_source, game, compiler=images[0], flow_compiler=images[1], binding_compiler=images[2],
                    calls=calls, context=context, operators=operators, widths=widths)
    outputs = verify_game(game)
    for name, src in ((contract_source.with_suffix(".obc").name, images[2]), (game_source.with_suffix(".obc").name, game)):
        (out / name).write_bytes(src.read_bytes())
    return {"order": [s.name for s in sources], "imageBytes": [p.stat().st_size for p in images],
            "generations": history, "fromThirdGeneration": outputs}


def inspect_edit(work, expr, binder, build):
    text = GAME.read_text(encoding="utf8")
    original = checked_locals(GAME, binder)
    source = GAME.read_bytes()
    uses = [u for u in original["uses"] if u["name"] == "점수"]
    assert [(u["type"], u["slot"], u["declaration"]) for u in uses] == [
        ("integer", 1, "1-3-1"), ("rational", 2, "1-3-2-1")]
    assert checked_locals(GAME, binder, statement="1-3-2-2") == {**original, "uses": [uses[1]]}
    many = work / "three-reads.omni"
    many.write_text("1 함수 합\n1-1 입력 a 종류:정수\n1-2 입력 b 종류:정수\n"
                    "1-3 출력 정수\n1-4 반환 a+b+a\n", encoding="utf8")
    reads = checked_locals(many, binder, statement="1-4")["uses"]
    assert [(u["name"], u["declaration"]) for u in reads] == [("a", "1-1"), ("b", "1-2"), ("a", "1-1")]
    assert all(source[u["begin"]:u["end"]].decode() == "점수" for u in uses)
    # A BOM, decomposed identifiers, CRLF and physical order are independent of scope.
    raw = work / "physical.omni"
    raw.write_bytes(b"\xef\xbb\xbf"+unicodedata.normalize("NFD","\r\n".join(reversed(text.splitlines()))).encode())
    scan = checked_locals(raw, binder)
    raw_bytes = raw.read_bytes()
    assert {(u["statement"],u["declaration"],u["slot"]) for u in scan["uses"]} == {
        (u["statement"],u["declaration"],u["slot"]) for u in original["uses"]}
    for u in scan["uses"]:
        assert unicodedata.normalize("NFC", raw_bytes[u["begin"]:u["end"]].decode()) == u["name"]
    pinned, package, after = work/"fixed.omni", work/"base.ons", work/"edited.ons"
    pinned.write_text(pin(text, "reward-local", 1, True), encoding="utf8")
    run([EXE, "pack", package, pinned])
    report = checked_locals(package, binder)
    use_id = fixed_id("reward-local/1/1-3-2-2")
    selected = checked_locals(package, binder, statement=use_id)
    assert selected == {**report, "uses": [u for u in report["uses"] if u["statementId"] == use_id]}
    uid = selected["uses"][0]["id"]
    try:
        checked_locals(package, binder, statement="1-3-2-2")
    except ValueError as exc:
        assert "문장 고정 주소" in str(exc)
    else:
        raise AssertionError("a display path selected a declaration in a package")
    assert uid == fixed_id("reward-local/1/1-3-2-1") and all("begin" not in u for u in report["uses"])
    revision = report["revision"]
    run([EXE, "patch", package, revision, after, uid, "name", "참가점수"])
    docs = [json.loads(p.read_bytes()) for p in (package, after)]
    a, b = [{n["id"]:n for n in doc["nodes"]} for doc in docs]
    assert a.keys() == b.keys() and [k for k in a if a[k] != b[k]] == [uid]
    after_view = checked_locals(after, binder)
    assert [(u["statementId"],u["id"],u["slot"],u["type"]) for u in report["uses"]] == [
        (u["statementId"],u["id"],u["slot"],u["type"]) for u in after_view["uses"]]
    assert next(u for u in after_view["uses"] if u["statementId"] == use_id)["name"] == "참가점수"
    bad = work / "stale.ons"
    stale = subprocess.run([EXE,"patch",after,revision,bad,uid,"name","다른점수"],capture_output=True)
    assert stale.returncode and b"E_REVISION" in stale.stderr and not bad.exists()
    rows = []
    for i, src in enumerate((GAME,package,after)):
        dest = work / str(i)
        dest.mkdir()
        stats = equivalent(src, dest, expr, build)
        rows.append({"outputs":reward(dest/"own.obc"), **stats})
    return {"source":original, "base":report,"after":after_view,"images":rows,
            "preservedIds":len(a),"renamedOnly":uid,"staleRejected":True,
            "severalReadsInOneStatement": reads}


def diagnostics(work, binder):
    def compare(name, code, expected):
        src = work / (name+".omni")
        src.write_bytes(code.encode())
        args = ([EXE,"check",src], [BIND_LINKER,"--local-view",src,binder])
        native, own = [subprocess.run(a,capture_output=True,timeout=60) for a in args]
        assert native.returncode == own.returncode and own.returncode != 0, (name,native.stderr,own.stderr)
        assert own.stderr == native.stderr and expected.encode() in own.stderr and not own.stdout, (name,native.stderr,own.stderr,own.stdout)
        return own.stderr.decode().strip().replace(str(src),src.name)
    def fn(body):
        return "1 function main\n1-1 output integer\n"+body+"\n"
    bad_id = fixed_id("missing")
    cases = {
        "missing":(fn("1-2 return missing"),"E_NAME"),
        "missing-id":(fn(f'1-2 return missing@"{bad_id}"'),"E_ID"),
        "immutable":(fn("1-2 const x value:1\n1-3 set target:x value:2\n1-4 return x"),"E_IMMUTABLE"),
        "shadow":(fn("1-2 const x value:1\n1-3 if true\n1-3-1 then\n1-3-1-1 const x value:3\n1-3-2 else\n1-4 return x"),"E_NAME"),
        "initializer":(fn("1-2 const x value:x\n1-3 return x"),"E_NAME"),
        "sibling":(fn("1-2 if true\n1-2-1 then\n1-2-1-1 const y value:7\n1-2-2 else\n1-2-2-1 return y\n1-3 return 0"),"E_NAME"),
        "narrowing":(fn("1-2 return 1/2"),"E_TYPE"),
        "unknown-as-bool":("1 function main\n1-1 output boolean\n1-2 return 논리.모름\n","E_TYPE"),
        "slots":(fn("\n".join(f"1-{i+2} const x{i} value:{i}" for i in range(257))+"\n1-259 return 0"),"E_RESOURCE"),
    }
    local_id = fixed_id("scope/example")
    cases["sibling-id"] = (fn(
        f'1-2 if true\n1-2-1 then\n1-2-1-1 const @id:"{local_id}" name:y value:7\n'
        f'1-2-2 else\n1-2-2-1 return y@"{local_id}"\n1-3 return 0'), "E_ID")
    fields = []
    pair = "result<integer,text>"
    for n in range(1, 9):
        fields.extend([f"{n} record R{n}", f"{n}-1 field a type:{pair}", f"{n}-2 field b type:{pair}"])
        pair = f"R{n}"
    prefix = "\n".join([*fields, "9 function main", f"9-1 input value1 type:{pair}"]) + "\n"
    cases["flow-width"] = (prefix + "9-2 input extra type:result<integer,text>\n9-3 output R8\n9-4 return value1\n", "E_RESOURCE")
    failures = {key: compare(key, *case) for key, case in cases.items()}
    limits = {
        "flow256": prefix + "9-2 output R8\n9-3 return value1\n",
        "locals256": fn("\n".join(f"1-{i+2} const x{i} value:{i}" for i in range(256)) + "\n1-258 return x255"),
        "old-label": fn(f'1-2 var @id:"{local_id}" name:현재값 type:integer value:5\n'
                        f'1-3 set target:옛이름@"{local_id}" value:8\n1-4 return 옛이름@"{local_id}"'),
    }
    accepted = {}
    for key, source in limits.items():
        path = work / f"{key}.omni"
        path.write_text(source, encoding="utf8")
        run([EXE, "check", path])
        accepted[key] = checked_locals(path, binder)["uses"]
    assert accepted["locals256"][-1]["slot"] == 255
    assert accepted["flow256"][-1]["type"] == "R8"
    assert [(u["role"], u["id"], u["slot"]) for u in accepted["old-label"]] == [
        ("write", local_id, 0), ("read", local_id, 0)]
    # Nominally distinct types cannot be widened by an equal-looking field layout.
    failures["nominal"]=compare("nominal","1 record A\n1-1 field x type:integer\n2 record B\n2-1 field x type:integer\n3 function main\n3-1 output A\n3-2 return B(x:3)\n","E_TYPE")
    # Alter just the Omnis policy, using the unmodified linker. A lossless
    # widening normally accepted by the seed now fails before publication.
    policy = work/"strict.omni"
    spec = BIND_SOURCE.read_text(encoding="utf8")
    policy.write_text(spec.replace(' 또는 (expected="rational" 그리고 actual="integer")',''),encoding="utf8")
    stricter=work/"strict.obc"
    run([EXE,"build",policy,stricter])
    refused = work/"refused.obc"
    try:
        compile_program(GAME,refused,binding_compiler=stricter)
    except ValueError as exc:
        assert "E_TYPE" in str(exc) and "[1-3-1-1]" in str(exc) and not refused.exists()
    else:
        raise AssertionError("native widening silently replaced the Omnis rule")
    return {"identicalErrors": failures, "accepted": accepted,
            "stricterCompiler": "E_TYPE at 1-3-1-1, no candidate"}


def costs(work, expr, flow, binder):
    samples = {key: [] for key in ("seed", "flow", "bindings")}
    modes = list(samples)
    for index in range(5):
        images = []
        offset = index % len(modes)
        for mode in modes[offset:] + modes[:offset]:
            dest = work / f"{mode}-{index}.obc"
            start = time.perf_counter()
            if mode == "seed":
                run([EXE, "build", GAME, dest])
            else:
                compile_program(GAME, dest, compiler=expr, flow_compiler=flow,
                                binding_compiler=binder if mode == "bindings" else None)
            samples[mode].append(round(1000 * (time.perf_counter() - start), 3))
            images.append(digest(dest))
        assert len(set(images)) == 1
    return {"samplesMs": samples, "medianMs": {k: statistics.median(v) for k, v in samples.items()},
            "compilerPreparationTimed": False}


def corpus_with_rejections(work, expr, reference, build, binder):
    report = corpus(work, expr, reference, build)
    for name, code in report["seedRejectedStandalone"].items():
        src = ROOT / name
        reference_run = subprocess.run([reference, "check", src], capture_output=True, timeout=60)
        new_run = subprocess.run([BIND_LINKER, "--local-view", src, binder], capture_output=True, timeout=60)
        assert reference_run.returncode == new_run.returncode != 0 and not new_run.stdout, name
        assert reference_run.stderr == new_run.stderr and code.encode() in new_run.stderr, name
    report["sameStandaloneDiagnostics"] = list(report["seedRejectedStandalone"])
    return report


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("suite",choices=["self","edit","errors","corpus","examples","time"])
    parser.add_argument("--out",type=Path,default=ROOT/"output/bootstrap-bind-0.23")
    parser.add_argument("--reference",type=Path,default=EXE)
    args=parser.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        expr=prepare(work)
        flow,binder=work/"flow.obc",work/"binder.obc"
        run([EXE,"build",FLOW_SOURCE,flow])
        run([EXE,"build",BIND_SOURCE,binder])
        build=partial(compile_program,flow_compiler=flow,binding_compiler=binder)
        if args.suite=="self":
            report=rebuild(work,expr,flow,binder,args.out)
        elif args.suite=="edit":
            report=inspect_edit(work,expr,binder,build)
        elif args.suite=="errors":
            report=diagnostics(work,binder)
        elif args.suite=="corpus":
            report=corpus_with_rejections(work, expr, args.reference.resolve(), build, binder)
        elif args.suite=="examples":
            report=run_examples(work,expr,args.out,build)
        else:
            report=costs(work,expr,flow,binder)
    report["linkerSha256"]=digest(BIND_LINKER)
    report["vmSha256"]=digest(BIND_LINKER.with_name("omnis-local-vm.dll"))
    (args.out/(args.suite+".json")).write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",args.suite)
