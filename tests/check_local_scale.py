"""Declaration identity is independent of frame storage and pending results."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
import subprocess
from tempfile import TemporaryDirectory

from check_common_semantics import ICOUNT, TARGET, TRACE, guest, ok
from check_document_scale import low_budget
from check_linked_units import FULL, PUBLIC, libraries, main
from check_refactor import digest, nodes, read, run
from check_regions import inspect as region
from check_target import inspect
from check_type_witnesses import spans
from check_upgrade_contracts import consumer, lock, package, review
from decode_instructions import decode
from source_fixture import fixed_id, pin
from test_channels import RX, choose, fn, match, stream


def chain(count):
    return ["const a0 value:1"] + [f"const a{k} value:a{k-1}+1" for k in range(1, count)]


def simultaneous(count):
    # No slot can be released before the last initializer.
    return main("sum0", setup=[f"const a{k} value:{k+1}" for k in range(count)] +
                ["var sum0 type:integer value:0"] +
                [f"set target:sum0 value:sum0+a{k}" for k in range(count)])


def source(work, name, code):
    src = work / (name + ".omni")
    src.write_bytes(pin(code, name, 0, True).encode())
    return src


def measure(exe, file, expected):
    p = subprocess.run([exe, "--memory-stats", "run", file], capture_output=True,
                       check=True, timeout=120)
    assert p.stdout.decode().strip() == str(expected)
    report = json.loads(p.stderr)
    assert report["runsStarted"] == 1
    return report["runPeakBytes"]


def device(exe, src, qemu, expected, *flags):
    args = [TARGET, "--task", "main", TRACE, *flags]
    image = src.with_suffix(".elf")
    if expected is None:
        fault = inspect(exe, src, *args, error="E_RV_LIMIT")["error"]
        assert Path(fault["file"]) == src and fault["path"] == "1" and "2032" in fault["message"]
        run(exe, "build", src, image, *args, error="E_RV_LIMIT")
        assert not image.exists()
        return
    report = inspect(exe, src, *args)
    run(exe, "build", src, image, *args)
    assert digest(image) == report["sha256"]
    if qemu:
        result, _ = guest(qemu, image, ICOUNT)
        assert result == ok(0, expected), result


def scale(exe, work, qemu, previous):
    for count in (256, 257, 512, 4097):
        src = source(work, f"wide{count}", main(f"a{count-1}", setup=chain(count)))
        image = src.with_suffix(".obc")
        run(exe, "build", src, image)
        table = {}
        decode(image.read_bytes(), function_trace=table)
        assert json.loads(run(exe, "profile", image, "--functions"))["functionTable"] == table
        assert len(table["rows"][0]["locals"]) == count
        peak = measure(exe, image, count)
        assert measure(exe, src, count) == peak
        if count == 256:
            assert run(exe, "--run-memory", "4KiB", "run", image) == "256"
        if previous:
            if count == 256:
                run(previous, "--run-memory", "4KiB", "run", image, error="E_RESOURCE")
                old = work / "old.obc"
                run(previous, "build", src, old)
                assert old.read_bytes() == image.read_bytes()
                before = measure(previous, image, count)
                assert peak < before
                print(f"직전판 대조 · 순차 계산 {count}개, 같은 실행 파일의 관리 메모리 {before} → {peak}바이트")
            else:
                run(previous, "run", image, error="E_OBC")
                run(previous, "run", src, error="E_RESOURCE")
        if count == 4097:
            low_budget(exe, src, image)
        if count != 512:
            continue
        device(exe, src, qemu, count)
        packed, renamed = src.with_suffix(".ons"), work / "renamed.ons"
        run(exe, "pack", packed, src)
        doc = read(packed)
        target = fixed_id("wide512/0/1-258")
        run(exe, "patch", packed, doc["revision"], renamed, target, "name", "중간값")
        a, b = nodes(doc), nodes(read(renamed))
        assert a.keys() == b.keys() and [i for i in a if a[i] != b[i]] == [target]
        assert all(run(exe, "run", file) == str(count) for file in (packed, renamed))
        run(exe, "patch", renamed, doc["revision"], work / "bad.ons", target,
            "name", "다른값", error="E_REVISION")
        assert not (work / "bad.ons").exists()
        # The limit on a declaration table is checked before reading the
        # following types. Keep a valid checksum even on corrupt input.
        raw = image.read_bytes()
        row = table["rows"][0]
        start = table["offset"] + row["offset"]
        # 512 slots (varint), then the actual local types. Scope encoding
        # differs between OBC versions, so locate this verified row's suffix.
        section = b"\x80\x04" + bytes(row["locals"])
        end = table["offset"] + table["bytes"]
        assert raw.count(section, start, end) == 1
        size = raw.index(section, start, end)
        for body in (raw[:size] + b"\xff\x7f" + raw[size+2:-64], raw[:size+258]):
            corrupt = work / "broken.obc"
            corrupt.write_bytes(body + sha256(body).hexdigest().encode())
            run(exe, "run", corrupt, error="E_OBC")
            run(exe, "profile", corrupt, "--functions", error="E_OBC")
        sequential = peak
    # The 254 cells include the sum, two temporaries and return address.
    # One more live local would displace the iterator's position word.
    for count in (247, 248):
        seq = fn(1, "main", [], "integer", [f"const a{k} value:1" for k in range(count)] +
                 ["var t type:integer value:0", "loop mode:each items:array<unsigned<8>,2>.of(2,3) name:x"
                  "\n@-1 set target:t value:t+integer.widen(x)"] +
                 [f"set target:t value:t+a{k}" for k in range(count)] + ["return t"])
        full = source(work, f"positions{count}", seq)
        assert run(exe, "run", full) == str(count+5)
        device(exe, full, qemu, count+5 if count == 247 else None)
    for count in (250, 251, 512):
        full = source(work, f"all{count}", simultaneous(count))
        total = count*(count+1)//2
        assert measure(exe, full, total) > sequential
        device(exe, full, qemu, total if count == 250 else None)
    print("지역 선언 · 256·257·512·4,097개, 원문과 실행 파일, 편집·이전 판본 거절·손상 검사")


def linked(exe, work, previous):
    flags = libraries(exe, work, [fn(1, "series" + PUBLIC, [], "integer",
                                     chain(300) + ["return a299"])])
    src = source(work, "linked", main("A::series()+1"))
    for label, extra in (("reuse", []), ("full", FULL)):
        image = work / (label + ".obc")
        stats = json.loads(run(exe, "build", src, image, *flags, *extra, "--stats"))
        assert stats["reusedUnits"] == int(not extra)
        assert run(exe, "run", image) == "301"
    assert digest(work / "reuse.obc") == digest(work / "full.obc")

    body = fn(1, "읽기" + PUBLIC, [], "result<integer,text>", ["return ok(1)"])
    old = package(exe, work, "base", body)
    new = package(exe, work, "next", body.replace(",text>", ",boolean>"))
    code = main("ok(x511)", "result<integer,text>",
                [f"const x{k} value:전파(A::읽기())" for k in range(512)])
    group = consumer(work, "many", code, lock(exe, old), old)
    row, = review(exe, new, group, expected=["candidate-error"], focus=fixed_id("lib/0/1-1"))
    diag = row["diagnostic"]
    assert diag["code"] == "E_TYPE" and diag["path"] == "1-2"
    change, = diag["changedOutputs"]
    assert change["previousCallsComplete"] and change["previousCallCount"] == 512
    spans(group, change["previousCalls"], "A::읽기", range(4, 516))
    if previous:
        old_row, = review(previous, new, group, expected=["baseline-unverified"])
        assert old_row["diagnostic"]["code"] == "E_RESOURCE"
        assert old_row["diagnostic"]["path"] == "1-258"


def blocks(exe, work, qemu):
    # The same spelling may occur in different arms. An earlier value, an
    # input, and the running sum must all survive the back edge.
    inner = "\n".join(f"@-{k+1} {line}" for k, line in enumerate(chain(260)))
    loop = ("loop mode:times count:3\n" + inner +
            "\n@-261 if a259=260\n@-261-1 then\n@-261-1-1 const v value:a259+x"
            "\n@-261-1-2 set target:t value:t+v\n@-261-2 else"
            "\n@-261-2-1 const v value:0\n@-261-2-2 set target:t value:v")
    code = fn(1, "sum1", [("x", "integer")], "integer",
              ["var t type:integer value:1", loop, "return t+x"])
    code += fn(2, "main", [], "integer", ["return sum1(x:7)+sum1(x:8)"])
    src = source(work, "blocks", code)
    image = src.with_suffix(".obc")
    run(exe, "build", src, image)
    want = sum(1+3*(260+x)+x for x in (7, 8))
    for file in (src, image):
        assert run(exe, "run", file) == str(want)
    device(exe, src, qemu, want)

    # An expired declaration cannot be selected by ID even if the name
    # exists in the other arm and the implementation reuses storage.
    bad_id = fixed_id("blocks/0/1-4-261-1-1")
    bad = src.read_text(encoding="utf8").replace("target:t value:v ",
                                                f'target:t value:v@"{bad_id}" ')
    assert bad_id in bad and bad.count(bad_id) == 2
    other = work / "stale.omni"
    other.write_bytes(bad.encode())
    inspect(exe, other, error="E_ID")
    for label, instruction, reason in (
        ("shadow", "const a0 value:42", "E_NAME"),
        ("expired", "return a259", "E_NAME"),
        ("immutable", "set target:a259 value:2", "E_IMMUTABLE"),
    ):
        bad = (code.replace("return t+x", instruction) if label == "expired" else
               code.replace("const v value:a259+x", instruction))
        inspect(exe, source(work, label, bad), error=reason)

    each = main("total", setup=chain(257) + ["var total type:integer value:a256",
                "loop mode:each name:part items:[2,3,4]\n@-1 set target:total value:total+part"])
    loop_src = source(work, "elements", each)
    each_image = loop_src.with_suffix(".obc")
    run(exe, "build", loop_src, each_image)
    assert run(exe, "run", each_image) == "266"
    # The frame budget must include logical inputs but not 300 dead values.
    plain = main("a299", setup=[f"const a{k} value:{k}" for k in range(300)])
    raw = source(work, "reserved", plain)
    ready = raw.with_suffix(".obc")
    run(exe, "build", raw, ready, "--require-region", "main")
    plan = region(exe, ready, "main")
    assert plan["eligible"]
    guarded = json.loads(run(exe, "run-many", ready, "--region", "--case", "main"))
    assert guarded["results"][0]["value"] == "299"


def varied(exe, work, qemu, previous):
    # The Python calculation keeps every intermediate. Revisit values from
    # both the start and the last six steps, including across branch joins.
    counts = [17, 32, 68, 109, 198, 247, 253, 257, 275, 331, 410, 512]
    for seed, count in enumerate(counts * 2):
        if not previous and seed not in (0, 11):
            continue
        rng = Random(seed)
        lines = ["var acc type:integer value:10"]
        inputs = (9, 3)
        values = {x: [] for x in inputs}
        total = 10 * len(inputs)
        for k in range(count):
            if k >= 6 and k % 7 == 0:
                index = rng.choice([0, 1, 2, 5])
            else:
                index = rng.randrange(max(k-6, 0), k) if k else 0
            increment = rng.randrange(1, 51)
            base = f"w{index}" if k else "x"
            lines.append(f"const w{k} value:{base}+{increment}")
            if k and k % 39 == 0:
                lines.append(choose("x=9", f"set target:acc value:acc+w{k}",
                                    f"set target:acc value:acc+w{index}"))
            for x, row in values.items():
                row.append((row[index] if k else x) + increment)
                if k and k % 39 == 0:
                    total += row[k if x == 9 else index]
        expected = total + sum(row[-1]+row[2]+row[0] for row in values.values())
        lines.append(f"return acc+w{count-1}+w2+w0")
        code = fn(1, "series", [("x", "integer")], "integer", lines)
        code += fn(2, "main", [], "integer", ["return series(x:9)+series(x:3)"])
        src = source(work, f"mix{seed}", code)
        image = src.with_suffix(".obc")
        run(exe, "build", src, image)
        for runner in ([exe, previous] if previous and count < 256 else [exe]):
            for entry in (src, image):
                assert run(runner, "run", entry) == str(expected), (seed, count, entry)
        if count > 256:
            device(exe, src, qemu, expected)


def handoff(exe, work):
    # Park a receiving task with a wide frame, then resume it from the
    # producer. Mixed actor order must not change the destination cell.
    for direct in (False, True):
        code = stream(4, direct)
        start, tail = code.index("2 function"), code.index("3 function")
        consumer_fn = fn(2, "consume", [("rx", RX)], "result<integer,channel.error>",
                         chain(257) + ["var total type:integer value:0",
                         "loop mode:times count:4\n@-1 const x value:propagate(channel.receive(rx))"
                         "\n@-2 set target:total value:total*256+integer.widen(x)",
                         "return ok(total+a256)"])
        src = source(work, "transfer" + str(int(direct)), code[:start] + consumer_fn + code[tail:])
        image = src.with_suffix(".obc")
        run(exe, "build", src, image)
        for quantum in ("1", "64"):
            text = run(exe, "run", image, "--task-quantum", quantum)
            assert text == "성공(성공(성공(66308)))", text


def handled_steps(indices, failure="return 0"):
    steps = ["var acc type:integer value:0"]
    for k in indices:
        steps += [f"const r{k} type:result<integer,text> value:ok(1)",
                  match(f"r{k}", [failure], [f"set target:acc value:acc+v{k}"],
                        ok=f"v{k}", err=f"e{k}")]
    return steps


def handled_program(count, drop_last=False):
    steps = handled_steps(range(count))
    if drop_last:
        steps.pop()
    return fn(1, "main", [], "integer", steps + ["return acc"])


def pending(exe, work):
    # Fully handle one result at a time. Dropping just the final match
    # must report the original name even after hundreds of local bindings.
    for n in (256, 257, 512):
        good = source(work, f"handled{n}", handled_program(n))
        bad = source(work, f"lost{n}", handled_program(n, drop_last=True))
        assert run(exe, "run", good) == str(n)
        lost = inspect(exe, bad, error="E_UNHANDLED")["error"]
        assert f"'r{n-1}'" in lost["message"] and lost["path"] == f"1-{2*n+2}"

    # Each value still has its own bounded mask. An additional input is
    # independent, and must now be handled before the return.
    fields, kind = [], "result<integer,text>"
    for n in range(1, 9):
        fields.extend([f"{n} record R{n}", f"{n}-1 field a type:{kind}", f"{n}-2 field b type:{kind}"])
        kind = f"R{n}"
    records = "\n".join(fields) + "\n"
    for extra in (False, True):
        inputs = [("obj", kind)]
        if extra:
            inputs.append(("extra", "result<integer,text>"))
        src = source(work, "results" + str(int(extra)),
                     records + fn(9, "main", inputs, kind, chain(300) + ["return obj"]))
        if extra:
            failure = inspect(exe, src, error="E_UNHANDLED")["error"]
            assert "'extra'" in failure["message"] and failure["path"] == "9-304"
            handled = fn(9, "main", inputs, kind,
                         [match("extra", [], []), "return obj"])
            good = source(work, "separate", records + handled)
            run(exe, "build", good, good.with_suffix(".obc"))
        else:
            run(exe, "build", src, src.with_suffix(".obc"))
    huge = records + f"9 record Larger\n9-1 field obj type:{kind}\n9-2 field extra type:result<integer,text>\n"
    too_big = source(work, "tooBig", huge + fn(10, "main", [("item", "Larger")], "Larger", ["return item"]))
    refusal = inspect(exe, too_big, error="E_RESOURCE")["error"]
    assert "결과" in refusal["message"] and refusal["path"] == "10-1"


def suite(exe, work, qemu=None, previous=None):
    scale(exe, work, qemu, previous)
    linked(exe, work, previous)
    blocks(exe, work, qemu)
    varied(exe, work, qemu, previous)
    handoff(exe, work)
    pending(exe, work)
    print("지역 저장 · 패키지 판본과 512곳, 분기·반복·인계·예약·실패 처리 경계, " +
          ("QEMU에서 순차 512개와 반복 호출 실행" if qemu else "기기 변환 확인, 기기 실행 미검증"))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--qemu", type=Path)
    cli.add_argument("--previous", type=Path)
    args = cli.parse_args()
    with TemporaryDirectory() as tmp:
        suite(args.exe.resolve(strict=True), Path(tmp),
              args.qemu.resolve(strict=True) if args.qemu else None,
              args.previous.resolve(strict=True) if args.previous else None)
