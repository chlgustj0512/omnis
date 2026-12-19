"""One obligation per result-bearing leaf. Never infer handling from storage reuse."""
import argparse
import json
from pathlib import Path
from random import Random
import subprocess
from tempfile import TemporaryDirectory

from check_document_scale import low_budget
from check_linked_units import FULL, PUBLIC, libraries, main
from check_local_scale import device, handled_program, source
from check_refactor import digest, run
from check_target import inspect
from test_channels import choose, fn, match

T = "result<integer,text>"


def handler(module=""):
    return fn(2, "use" + module, [("x", T)], "integer",
              [match("x", ["return 0"], ["return v"])])


def normal(exe, src, expected):
    artifact = src.with_suffix(".obc")
    run(exe, "build", src, artifact)
    for file in (src, artifact):
        assert run(exe, "run", file) == str(expected), src.name


def refused(exe, src, reason, path=None):
    before = digest(src)
    failure = inspect(exe, src, error="E_UNHANDLED")["error"]
    assert Path(failure["file"]) == src and reason in failure["message"], (src, failure)
    if path:
        assert failure["path"] == path, (src, failure)
    out = src.with_suffix(".obc")
    run(exe, "build", src, out, error="E_UNHANDLED")
    assert not out.exists() and digest(src) == before


def batch(n, keep, skip=-1):
    setup, late = ["var acc type:integer value:0"], []
    for k in range(n):
        expr = 'err("failed")' if k == n//2 else f"ok({k+1})"
        setup.append(f"const r{k} type:{T} value:{expr}")
        if k != skip:
            (late if keep else setup).append(f"set target:acc value:acc+use(x:r{k})")
    return setup + late + ["return acc"]


def batches(exe, work, qemu, previous):
    n = 512
    expected = sum(range(1, n+1)) - (n//2+1)
    for keep in (False, True):
        program = fn(1, "main", [], "integer", batch(n, keep)) + handler()
        src = source(work, "batch" + str(int(keep)), program)
        normal(exe, src, expected)
        low_budget(exe, src, src.with_suffix(".obc"))
        device(exe, src, qemu, None if keep else expected)
        if previous:
            reason = inspect(previous, src, error="E_RESOURCE")["error"]
            assert "결과" in reason["message"] and reason["path"] == ("1-259" if keep else "1-515")
        # Drop exactly the error in the middle of the list.
        bad = fn(1, "main", [], "integer", batch(n, keep, n//2)) + handler()
        refused(exe, source(work, src.stem + "lost", bad), "'r256'", "1-1026")

    library = fn(1, "series" + PUBLIC, [], "integer", batch(257, False)) + handler(" module:M")
    flags = libraries(exe, work, [library])
    src = source(work, "linked", main("A::series()"))
    images = []
    for label, extra in (("adopt", []), ("recheck", FULL)):
        img = work / (label + ".obc")
        stats = json.loads(run(exe, "build", src, img, *flags, *extra, "--stats"))
        assert stats["reusedUnits"] == int(not extra), stats
        assert run(exe, "run", img) == str(sum(range(1, 258)) - 129)
        images.append(digest(img))
    assert images[0] == images[1]


def branches(exe, work):
    # Enough independent owners to require multiple buffer growths.
    # Both successful branch bodies must discharge a result for it to
    # disappear from the join. Branch-local moves cannot alter siblings.
    def make(name, lines, output="integer"):
        program = fn(1, "decide", [("flag", "boolean")], output, lines)
        entry = "return decide(flag:true)+decide(flag:false)" if output == "integer" else "return decide(flag:true)"
        return source(work, name, program + handler() + fn(3, "main", [], output, [entry]))

    init = [f"var r{i} type:{T} value:ok({i})" for i in range(260)]
    calls = [f"call use(x:r{i})" for i in range(260)]
    yes, no = calls[256], calls[259]
    for left, right in ((yes, yes), (yes, no), (no, yes), (no, no)):
        lines = init + [choose("flag", left, right)] + calls[:256] + calls[257:] + ["return 7"]
        path = make(f"branch{int(left==yes)}{int(right==yes)}", lines)
        if left == right == yes:
            normal(exe, path, 14)
        else:
            refused(exe, path, "'r256'", "1-523")

    # Reinsert older declarations in reverse order. The first lost owner
    # follows source order even after the pending set has become empty.
    clear = init + calls
    again = ["set target:r259 value:ok(4)", "set target:r2 value:ok(3)"]
    refused(exe, make("priority", clear + again + ["return 0"]), "'r2'")
    refused(exe, make("replace", init + [again[0], *calls, "return 0"]), "'r259'", "1-263")
    refused(exe, make("early", init + [choose("flag", "return 2", yes), *calls, "return 0"]), "'r0'", "1-263-1-1")
    propagate = 'return ok(propagate(result<integer,text>.err("interrupted")))'
    refused(exe, make("propagate", clear + again + [propagate], T), "'r2'")

    for jump in ("break", "continue"):
        loop = "loop mode:times count:2\n@-1 const late type:" + T + " value:ok(6)\n@-2 "
        bad = make(jump + "lost", init + [loop + jump, *calls, "return 7"])
        refused(exe, bad, "'late'", "1-263-2")
        good = make(jump + "clear", init + [loop + "call use(x:late)\n@-3 " + jump, *calls, "return 7"])
        normal(exe, good, 14)

    # On the second iteration the value set on the first pass is still
    # pending. The second assignment must fail before returning.
    loop = "loop mode:times count:2\n@-1 set target:r2 value:ok(3)"
    refused(exe, make("nextPass", clear + [loop, calls[2], "return 0"]), "'r2'", "1-523-1")

    # Shift a single outstanding result one step per iteration. The
    # first two passes have equal counts but different pending owners.
    shift = ("loop mode:times count:3\n@-1 set target:r259 value:r258"
             "\n@-2 set target:r258 value:r257\n@-3 set target:r257 value:r256")
    moves = clear + ["set target:r256 value:ok(1)", shift] + calls[256:259]
    refused(exe, make("thirdPass", moves + ["return 0"]), "'r259'")
    normal(exe, make("thirdPassHandled", moves + [calls[259], "return 7"]), 14)

    # Three fields in the same record. Discharging different fields in
    # different arms must leave both obligations at the join.
    record = ("4 record Row\n" + "".join(f"4-{k+1} field p{k} type:{T}\n" for k in range(3)))
    pair = ["const row value:Row(p0:ok(1),p1:ok(2),p2:ok(3))",
            choose("flag", "call use(x:row.p0)", "call use(x:row.p2)")]
    for drop in (-1, 0, 1, 2):
        picked = [f"call use(x:row.p{k})" for k in range(3) if k != drop]
        program = fn(1, "run1", [("flag", "boolean")], "integer",
                     init + pair + calls + picked + ["return 7"]) + handler()
        program += fn(3, "main", [], "integer", ["return run1(flag:true)+run1(flag:false)"])
        src = source(work, f"pair{drop+1}", program + record)
        if drop < 0:
            normal(exe, src, 14)
        else:
            refused(exe, src, "'row'")


def path_oracle(exe, work):
    # Enumerate all 16 input combinations independently. Different arms
    # may remove, reintroduce or leave a result alone. A fresh input for
    # every condition makes every generated path feasible.
    for seed, width in enumerate((3, 5, 9, 17, 33, 65, 129, 257)):
        rng = Random(seed + 471)
        states = [set(range(width)) for _ in range(16)]
        body = [f"var r{k} type:{T} value:ok({k})" for k in range(width)]
        inputs = [(f"flag{i}", "boolean") for i in range(4)]
        for i, (name, _) in enumerate(inputs):
            branch = [f"if {name}"]
            for arm, label in ((1, "then"), (2, "else")):
                branch.append(f"@-{arm} {label}")
                lines = []
                for k in rng.sample(range(width), min(7, width)):
                    replace = rng.choice((False, True))
                    lines.append(f"call use(x:r{k})")
                    if replace:
                        lines.append(f"set target:r{k} value:ok({i})")
                    for flags, pending in enumerate(states):
                        if bool(flags & (1 << i)) == (arm == 1):
                            if replace:
                                pending.add(k)
                            else:
                                pending.discard(k)
                branch.extend(f"@-{arm}-{j} {s}" for j, s in enumerate(lines, 1))
            body.append("\n".join(branch))
        remaining = sorted(set.union(*states))
        assert remaining
        rng.shuffle(remaining)
        args = ",".join(f"{name}:true" for name, _ in inputs)
        for omit in (0, min(len(remaining), 3)):
            tail = [f"call use(x:r{k})" for k in remaining[omit:]] + ["return 17"]
            code = fn(1, "pick", inputs, "integer", body + tail) + handler()
            code += fn(3, "main", [], "integer", [f"return pick({args})"])
            path = source(work, f"paths{width}skip{omit}", code)
            if omit:
                refused(exe, path, f"'r{min(remaining[:omit])}'")
            else:
                normal(exe, path, 17)


def previous_examples(exe, work, previous):
    # Reuse the original case generators, not their historical build paths.
    import test_build_collections as collections
    import test_build_record_results as records
    import test_build_results as results
    import test_build_stages as stages

    lists = collections.programs()
    lists["order"] = (collections.SAFE.read_text(encoding="utf8"), ["재료 부족", "접수", "접수", "접수"], "")
    lists["loss"] = (collections.LOSS.read_text(encoding="utf8"), None, "교체로")
    suites = [results.examples(), records.programs(), lists,
              {k: (s, v, msg) for k, s, v, msg in stages.cases()}]
    accepted = rejected = 0
    for i, examples in enumerate(suites):
        for name, (code, want, why) in examples.items():
            src = work / f"prior{i}{name}.omni"
            src.write_bytes(code.encode())
            observations = []
            for j, runner in enumerate((previous, exe)):
                image = src.with_suffix(f".{j}.obc")
                proc = subprocess.run([runner, "build", src, image], capture_output=True, timeout=120)
                if why:
                    assert proc.returncode == 2 and b"E_UNHANDLED" in proc.stderr and not image.exists(), name
                    if isinstance(why, str):
                        assert why in proc.stderr.decode(), (name, why, proc)
                    observations.append(proc.stderr)
                else:
                    assert proc.returncode == 0, (name, proc)
                    value = run(runner, "run", image)
                    assert (value if isinstance(want, str) else json.loads(value)) == want, (name, value)
                    observations.append(image.read_bytes())
            assert observations[0] == observations[1], (i, name)
            rejected += int(bool(why))
            accepted += int(not why)
    print(f"직전판 대조 · 실행 결과와 실행 파일 {accepted}건, 거절과 진단 {rejected}건 일치")


def measure(exe, work):
    """Report, but don't freeze, preparation budgets for the same computation."""
    def observe(limit, action, *files):
        result = subprocess.run([exe, "--memory-stats", "--build-memory", limit, action, *files],
                                capture_output=True, timeout=180)
        stats = json.loads(result.stderr.decode().splitlines()[-1])
        assert stats["buildPeakBytes"] <= stats["buildLimitBytes"]
        if result.returncode:
            assert (limit == "128MiB" and action == "run" and files[0].suffix == ".omni"
                    and result.returncode == 3 and b"E_RESOURCE" in result.stderr
                    and b"--build-memory" in result.stderr and not result.stdout
                    and not stats["runsStarted"]), result
        elif action == "run":
            assert int(result.stdout) == count and stats["runsStarted"] == 1
        return stats

    for count in (256, 512, 1024, 2048, 3072, 4096):
        raw = work / f"processed{count}.omni"
        raw.write_bytes(handled_program(count).encode())
        image = raw.with_suffix(".obc")
        small = observe("128MiB", "run", raw)
        direct = small if small["runsStarted"] else observe("256MiB", "run", raw)
        build = observe("256MiB", "build", raw, image)
        loaded = observe("128MiB", "run", image)
        assert direct["runPeakBytes"] == loaded["runPeakBytes"]
        print(json.dumps(dict(count=count, sourceBytes=raw.stat().st_size, imageBytes=image.stat().st_size,
                              ranAt128MiB=bool(small["runsStarted"]), direct=direct["buildPeakBytes"],
                              build=build["buildPeakBytes"], load=loaded["buildPeakBytes"],
                              run=loaded["runPeakBytes"])))


def suite(exe, work, qemu=None, previous=None):
    batches(exe, work, qemu, previous)
    branches(exe, work)
    path_oracle(exe, work)
    if previous:
        previous_examples(exe, work, previous)
    print("결과 추적 · 순차·동시 512개, 패키지 재검사, 분기·반복·조기 종료·전파·재대입, " +
          ("QEMU에서 실패 포함 합계 확인" if qemu else "기기 변환 확인, 기기 실행 미검증"))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--qemu", type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--measure", action="store_true", help="also measure preparation on larger inputs")
    args = cli.parse_args()
    with TemporaryDirectory() as tmp:
        suite(args.exe.resolve(strict=True), Path(tmp),
              args.qemu.resolve(strict=True) if args.qemu else None,
              args.previous.resolve(strict=True) if args.previous else None)
        if args.measure:
            measure(args.exe.resolve(strict=True), Path(tmp))
