"""Keep the logical call and its diagnostics even when its values can move."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from check_pacing import STEREO, build as build_stereo
from check_refactor import ROOT, digest, run
from check_usage import command
from decode_instructions import decode
from source_fixture import fixed_id, pin
from test_channels import call, cancel_after_direct, choose, fn, match, prog, sender_exit
from test_file_chunks import checksum
from test_files import OPEN, RBYTE, entry as file_entry


def program():
    single = [("x", "integer")]
    wide = [(f"a{i}", "integer") for i in range(10)]
    fields = ",".join(f"{k}:x" for k, _ in wide)
    triple = [(name, "integer") for name in ("n", "left", "right")]
    stop = ("if value:n=0\n@-1 then\n@-1-1 return left*100+right\n"
            "@-2 else\n@-2-1 return ")
    return "".join([
        fn(1, "flip", triple, "integer", [stop + "flip(right:left,n:n-1,left:right)"]),
        # Pending arithmetic needs the caller's original local on return.
        fn(2, "pending", single, "integer", [
            "if value:x=0\n@-1 then\n@-1-1 return 10\n@-2 else\n@-2-1 return pending(x-1)+x"]),
        fn(3, "wide", wide, "integer", ["return a0+a9"]),
        fn(4, "small", single, "integer", ["return x+2"]),
        fn(5, "both", single, "integer", [f"const y value:wide({fields})", "return small(y)"]),
        fn(6, "alternate", single, "integer", [
            "var total type:integer value:0",
            "loop mode:times count:x\n@-1 set target:total value:total+both(x)", "return total"]),
        # Heap-backed integers are still live while their argument slots move.
        fn(7, "grow", triple, "integer", [stop + "grow(right:left*3,n:n-1,left:right*2)"]),
        fn(8, "divide", single, "integer", ["return 13%x"]),
        fn(9, "outer", single, "integer", ["return divide(x)"]),
        # No spare local to stage the two arguments, even though this is a return.
        fn(10, "overlap", [], "integer", ["return flip(n:3,right:43,left:11)"]),
        fn(11, "user", single, "integer", ["return small(x)*2+small(x+1)"]),
        fn(12, "nested", single, "integer", ["return small(x)+1"]),
        fn(13, "nestedAlternate", single, "integer", [
            "var total type:integer value:0",
            "var scratch type:list<integer> value:[1,2,3]",
            "set target:scratch value:[]",
            "loop mode:times count:x\n@-1 set target:total value:total+both(x)+nested(x)",
            "return total"]),
        # Keep both lists live through alternating calls, even at a collection.
        fn(14, "alternatingData", single, "integer", [
            "var total type:integer value:0",
            "loop mode:times count:x\n@-1 const first value:[total,x]\n"
            f"@-2 const y value:wide({fields})\n@-3 const second value:[x,y,total]\n"
            "@-4 set target:total value:total+small(y)+list.length(first)+list.length(second)",
            "return total"]),
        fn(15, "medium", wide[:5], "integer", ["return a4+1"]),
        fn(16, "threeSizes", single, "integer", [
            "var total type:integer value:0",
            "loop mode:times count:x\n@-1 const first value:[total,x]\n"
            f"@-2 const y value:wide({fields})\n@-3 const second value:[x,y,total]\n"
            "@-4 const z value:medium(a4:x,a3:y,a2:0,a1:0,a0:y)\n@-5 const third value:[z,x,total]\n"
            "@-6 set target:total value:total+small(y)+z+list.length(first)+list.length(second)+list.length(third)",
            "return total"]),
        # A small frame is displaced by relay. Reusing it for the last
        # call must not prevent relay from lending its own cells instead.
        fn(17, "size0", single, "integer", [
            "if value:x=0\n@-1 then\n@-1-1 return 0\n@-2 else\n"
            "@-2-1 var xs type:list<integer> value:[]\n"
            "@-2-2 loop mode:times count:512\n@-2-2-1 set target:xs value:list.append(xs,x)\n"
            "@-2-3 return list.length(xs)"]),
        fn(18, "relay", wide, "integer", ["return size0(a0)"]),
        fn(19, "forward", single, "integer", [
            "var temp type:integer value:0",
            "loop mode:times count:500\n@-1 set target:temp value:list.length([x,x,x])",
            "const first value:size0(0)", f"return x+first+relay({fields})"]),
    ])


def calls(exe, image, cases, limit=None):
    opts = ["--run-memory", limit] if limit else []
    out = json.loads(run(exe, *opts, "run-many", image, "--usage", *command(cases)))
    assert out["imageSha256"] == digest(image)
    return [int(r["value"]) for r in out["results"]], out["usage"]["samples"]


def failure(exe, image, roots, args, code, site):
    p = subprocess.run([exe, "run-many", image, "--case", "small", "--arg", "5", *command([args])],
                       capture_output=True, timeout=30)
    error = p.stderr.decode()
    # Stored root positions follow package IDs. Compute the expected address
    # independently, while the source statement's identity stays unchanged.
    root, rest = site.split("-", 1)
    address = 1 + roots.index(fixed_id("call-storage/0/" + root))
    assert p.returncode and not p.stdout and code in error and f"[{address}-{rest}]" in error, error
    assert fixed_id("call-storage/0/" + site) in error, error
    return error


def reader_images(home, files, scheduled):
    # Reuse the exact same image and local grant/lease numbers with
    # different bytes. The chunk sender must also retain its own budget.
    a, b = home / "앞 입력.bin", home / "뒤 입력.bin"
    a.write_bytes(bytes(range(256))*3)
    b.write_bytes(bytes(reversed(range(256)))*3)
    files.update({a: digest(a), b: digest(b)})
    params = [("at0", "integer"), ("inputFile", "file.source")]
    offset = fn(1, "body", params, RBYTE, [OPEN, "return file.byte_at(r,at0)"]) + file_entry(args=params)
    # Grant slots are argument positions, even with ordinary data in between.
    pair_args = [("inputFile", "file.source"), ("at0", "integer"), ("otherFile", "file.source")]
    pair = fn(1, "body", pair_args, "result<list<option<integer>>,file.error>", [
        OPEN, "const s value:propagate(file.open_read(otherFile))",
        "const x value:propagate(file.byte_at(r,at0))",
        "const y value:propagate(file.byte_at(s,at0))", "return ok([x,y])"
    ]) + file_entry("list<option<integer>>", args=pair_args)
    first, second = ("--read-file", a), ("--read-file", b)
    return [
        # The first use needs no chunk masks. Revisit this program after
        # unrelated loads with the same channel budget but a bounded pool.
        scheduled("조각전달", f"성공(성공({checksum(a.read_bytes())}))", options=first),
        scheduled("첫바이트", "성공(성공(있음(0)))", options=first),
        scheduled("첫바이트", "성공(성공(있음(255)))", options=second),
        scheduled("읽기인계", "성공(성공(있음(255)))", options=second),
        scheduled("옛표검토", '성공(성공("expired"))', options=first),
        scheduled("두파일표식", "성공(성공([있음(8), 있음(247)]))", options=first+second),
        scheduled("offset", "성공(성공(있음(77)))", offset, options=("--arg", "77", *first)),
        scheduled("pair", "성공(성공([있음(77), 있음(178)]))", pair, options=(*first, "--arg", "77", *second)),
        scheduled("조각전달", f"성공(성공({checksum(a.read_bytes())}))",
                  options=(*first, "--channel-bytes", "1048576", "--chunk-bytes", "304")),
        scheduled("조각전달", f"성공(성공({checksum(b.read_bytes())}))",
                  options=(*second, "--chunk-bytes", "1024")),
        scheduled("조각전달", '성공(실패(실행실패("no_space")))', options=(*first, "--channel-bytes", "0")),
        scheduled("조각전달", '성공(실패(실행실패("chunk_budget")))', options=(*second, "--chunk-bytes", "0"), cancelled=1),
    ]


def scheduled_images(exe, home, files, sources, summaries):
    # Use the ordinary task trace for the inner schedule, never the image
    # scheduler's own turn counts. The expected values come from the programs.
    def scheduled(name, answer, code=None, *, cancelled=0, limited=0, options=()):
        path = home / (name + ".obc")
        folder = "files" if "--read-file" in options else "tasks"
        source, entry = ROOT/"examples"/folder/(name + ".omni"), "주함수"
        if code:
            source, entry = path.with_suffix(".omni"), "main"
            source.write_bytes(pin(code, name, 0, True).encode())
            sources[path] = source.name, source.read_text(encoding="utf8").splitlines(), name
        if path not in files:
            run(exe, "build", source, path)
            files[path] = digest(path)
        error = answer[0] if isinstance(answer, tuple) else None
        case = (entry, *options)
        value = run(exe, "run", path, *case, error=error)
        trace = [json.loads(s) for s in call(exe, "trace-tasks", path, "--turns", *case, error=error).splitlines()]
        attempts = sum(t["dispatches"] for t in trace if t["event"] == "turn")
        if not error:
            result = trace[-1]
            assert result["value"] == value == answer and result["dispatches"] == attempts
            assert sum(t["event"] == "cancelled" for t in trace) == cancelled
            counts = {k: result[k] for k in ("started", "peak", "turns", "waits", "dispatches")}
            if "--chunk-bytes" in options:
                counts.update({k: result[k] for k in ("chunkLimitBytes", "chunkPeakBytes", "chunkParks", "chunkRefusals")})
            summaries[path, case] = dict(counts, channelParks=result.get("channelParks", 0),
                                         cancelled=cancelled, limited=limited)
        # Only sender_exit exhausts its fuel. The one refused dispatch
        # consumes no OBC instruction. An exact cap must still allow cleanup.
        count = attempts - limited
        return path, case, None if error else count, count, answer

    # Main returns a heap value before its child creates garbage. The value
    # must remain reachable after main has left the scheduler's ready list.
    code = fn(1, "slow", [], "result<integer,text>", [
        "loop mode:times count:300\n@-1 const pair value:[29,17]", "return ok(0)"]) + fn(
        2, "main", [], "result<list<integer>,task.start_error>", [
            "const child value:propagate(task.start(slow()))", "return ok([33,45])"])
    live = scheduled("live", "성공([33, 45])", code)
    short = live[0], live[1], live[3]-1, live[3]-1, ("E_RESOURCE", "1-3")
    # A grandchild's arithmetic fault skips both the child resource handler
    # and a closing scope. Its peer must still resume the waiting root.
    param = [("n", "integer")]
    code = (fn(1, "work", param, "result<integer,text>", ["return ok(7%n)"])
            + fn(2, "group0", param, "result<integer,task.start_error>", [
                "const kid value:propagate(task.start(work(n:n)))", "return ok(17)"])
            + fn(3, "main", param, "result<result<integer,task_reason<task.start_error>>,task.start_error>", [
                "const h value:propagate(task.scope(group0(n:n)))", "return ok(task.wait(h))"]))
    resumed = scheduled("nested", "성공(성공(17))", code, options=("--arg", "1"))
    # Ordinary dispatch starts a fresh task scope after gc_begin. Resetting
    # the program's threshold to zero here would collect on the first turn.
    audit = json.loads(run(exe, "audit-tasks", resumed[0], "--usage", *resumed[1]))
    assert audit["value"] == resumed[4] and audit["usage"]["collections"] == 0
    path, case, _, completed, fault = scheduled("nested", ("E_ZERO_DIVIDE", "1-3"), code, options=("--arg", "0"))
    # The failing turn never emits its trace. Count through the remainder
    # instruction in the straight-line worker using the independent decoder.
    operands = []
    decode(path.read_bytes(), operands)
    pc, = [op["pc"] for op in operands if op["data"] == "%"]
    stop = completed + pc
    last = resumed[3] - 1
    nested = [(path, case, resumed[3], stop, fault), resumed,
              (path, case, stop, stop, fault),
              (path, case, stop-1, stop-1, ("E_RESOURCE", "1-3")),
              (path, resumed[1], last, last, ("E_RESOURCE", "3-4"))]
    # Each Packet is the first record in its own program. The slot needs
    # one Value, an allocation and a list header, then one Value per field.
    # Reopen without closing so the collector must release the old charge.
    slots = []
    for n in (1, 3):
        fields = "".join(f"1-{i} field f{i} type:boolean\n" for i in range(1, n+1))
        args = ",".join(f"f{i}:{'true' if i == n else 'false'}" for i in range(1, n+1))
        code = "1 record Packet\n" + fields + fn(2, "main", [], "result<boolean,channel.error>", [
            "var last type:boolean value:false",
            "loop mode:times count:3\n@-1 const rx value:propagate(channel.open<Packet>())"
            "\n@-2 const ready value:propagate(channel.arm(rx))"
            f"\n@-3 const sent value:propagate(channel.send(channel.sender(rx),Packet({args})))"
            "\n@-4 const got value:propagate(channel.receive(rx))"
            f"\n@-5 set target:last value:got.f{n}", "return ok(last)"])
        size = 88 + 48 + 8 + n*88
        for quota, value in ((size, "성공(참)"), (size-1, "실패(no_space)")):
            slots.append(scheduled(f"slots{n}", value, code, options=("--channel-bytes", str(quota))))
    return live, nested, [
        *slots,
        live, short, scheduled("저녁준비", "성공(성공(13))"),
        scheduled("정리순서", '성공(있음([정리문제(3, 실행실패("나중에 받은 자원")), '
                          '정리문제(2, 실행실패("먼저 받은 자원"))]))'),
        scheduled("화면닫기", '성공(실패(실행실패("화면 닫힘")))', cancelled=1),
        scheduled("한칸전달", "성공(7)"),
        scheduled("direct", '성공(성공("empty"))', cancel_after_direct(), cancelled=1),
        scheduled("fuel", "성공(성공(실패(peer_limited)))", sender_exit(True), limited=1),
        scheduled("stall", ("E_TASK_CYCLE", "1-4"), prog(["return channel.send(tx,true)"])),
    ], reader_images(home, files, scheduled)


def image_turns(exe, home, image, saved):
    # Same entry names but different signatures, type tables and source sites.
    # Keep an input list alive across suspended calls and repeated collections.
    source, other = home / "store.omni", home / "store.obc"
    source.write_bytes((fn(1, "flip", [("xs", "list<integer>")], "result<option<list<integer>>,text>", [
        "loop mode:times count:100\n@-1 const copy0 value:[xs,xs]", "return ok(some(xs))"]) +
        fn(2, "outer", [], "result<integer,text>", ['return err("음소거")'])).encode())
    run(exe, "build", source, other)
    files = {p: digest(p) for p in (image, other)}
    original = home / "expanded.omni"
    run(exe, "unpack", saved, original)
    lines = original.read_text(encoding="utf8").splitlines()
    sources = {image: (saved.name, lines, "call-storage")}
    summaries = {}

    def normal(path, args, value):
        row = json.loads(run(exe, "run-many", path, "--usage", *command([args])))
        assert row["results"][0]["value"] == value
        case = tuple(command([args])[1:])
        assert run(exe, "run", path, *case) == value
        return path, case, None, row["usage"]["samples"][0]["instructions"], value

    flip = normal(image, ["flip", "63", "17", "29"], "2917")
    items = normal(other, ["flip", "[29,17]"], "성공(있음([29, 17]))")
    failed = normal(other, ["outer"], '실패("음소거")')
    small = normal(image, ["small", "4"], "6")
    count = small[3]
    exact = image, small[1], count, count, "6"
    short = image, small[1], count-1, count-1, ("E_RESOURCE", "4-3")
    # The remainder fails before the two return instructions.
    zero = image, ("outer", "--arg", "0"), None, normal(image, ["outer", "1"], "0")[3]-2, ("E_ZERO_DIVIDE", "8-3")

    def exercise(jobs, quantum, memory="1MiB", workers=None):
        args = ["run-images", "--slice-instructions", str(quantum)]
        if workers:
            args.extend(("--workers", str(workers)))
        for path, case, limit, _, _ in jobs:
            args.extend(("--image", path, *case))
            if workers is not None and "--image-memory" not in case:
                args.extend(("--image-memory", "1MiB"))
            if limit is not None:
                args.extend(("--limit", str(limit)))
        p = subprocess.run([exe, "--memory-stats", "--run-memory", str(memory), *args],
                           capture_output=True, timeout=60)
        assert p.returncode == int(any(isinstance(j[4], tuple) for j in jobs)), p
        report, stats = json.loads(p.stdout), json.loads(p.stderr)
        assert report["format"] == "omnis-image-runs/1" and report["sliceInstructions"] == quantum
        rounds = [(j[3]+quantum-1)//quantum for j in jobs]
        assert report["turns"] == sum(rounds) and stats["runsStarted"] == 1
        for i, (job, row) in enumerate(zip(jobs, report["images"], strict=True)):
            path, case, limit, count, answer = job
            assert row["index"] == i+1 and row["imageSha256"] == files[path] and row["entry"] == case[0]
            assert row["limit"] == (limit or 16000000) and row["instructions"] == count, row
            assert row["turns"] == rounds[i]
            assert row["lastTurn"] == sum(min(n, rounds[i] - (j > i)) for j, n in enumerate(rounds))
            if isinstance(answer, tuple):
                code, site = answer
                name, lines, group = sources[path]
                key = fixed_id(group + "/0/" + site)
                line, = [n for n, s in enumerate(lines, 1) if f'@id:"{key}"' in s]
                assert row["status"] == "fault" and row["code"] == code and row["message"] and "value" not in row
                assert (row["file"], row["line"], row["path"], row["id"]) == (
                    name, line, lines[line-1].split()[0], key)
                assert "tasks" not in row
            else:
                assert row["status"] == "returned" and row["value"] == answer and "code" not in row
                if (path, case) in summaries:
                    assert summaries[path, case].items() <= row["tasks"].items(), row
                else:
                    assert "tasks" not in row
        return args, report["images"], stats["runPeakBytes"]

    # Replace the only integer remainder with an integer power. The
    # signature is legal, but a negative exponent violates it at run
    # time. Only this image should fail, at the original operator site.
    power = home / "power.obc"
    body, remainder = image.read_bytes()[:-64], bytes([0x26, 1, 4, 1, 1])
    assert body.count(remainder) == 1
    body = body.replace(remainder, bytes([0x26, 1, 5, 1, 1]))
    power.write_bytes(body + sha256(body).hexdigest().encode())
    files[power], sources[power] = digest(power), sources[image]
    exponent = normal(power, ["divide", "2"], "169")
    # The failing operation is charged, the return is never reached.
    invalid = power, ("divide", "--arg", "-1"), None, exponent[3]-1, ("E_OBC", "8-3")
    exercise([exponent, invalid, items], 1)
    exercise([items, invalid, exponent], 7, "3MiB", 3)

    # The two images use the same local type numbers for incompatible
    # layouts. Check rendering as well as the calculations and call stacks.
    records, echoes, conversions, array_slots = [], [], [], set()
    packets = (("mark", "001", [5, 17]), ("tag", "0000011", [3, 5, 7, 9]))
    for field, bits, values in packets:
        src = home / (field + ".omni")
        path = src.with_suffix(".obc")
        array = f"array<integer,{len(values)}>"
        numbers = ",".join(map(str, values))
        code = (f"1 record Packet\n1-1 field {field} type:bits<{len(bits)}>\n1-2 field data type:{array}\n" +
                fn(2, "main", [], "Packet", [f"const xs value:{array}.of({numbers})",
                                            f"return Packet({field}:0b{bits},data:xs)"]) +
                fn(3, "convert", [("xs", "list<integer>")], f"option<{array}>",
                   [f"return {array}.from_list(xs)"]) +
                fn(4, "echo", [("row", "Packet")], "Packet", ["return row"]))
        src.write_bytes(pin(code, field, 0, True).encode())
        sources[path] = src.name, src.read_text(encoding="utf8").splitlines(), field
        run(exe, "build", src, path)
        files[path] = digest(path)
        table = {}
        decode(path.read_bytes(), table_trace=table)
        entry, = (t for t in table["rows"] if t["family"] == "array")
        assert (entry["first"], entry["length"]) == (1, len(values))
        array_slots.add(entry["type"])
        value = f"Packet({field}: 0b{bits}, data: 배열{values})"
        records.append(normal(path, ["main"], value))
        # Revisit each image after its namesake. Reverse the field order
        # and change both values so returning main's packet cannot pass.
        data = ",".join(map(str, reversed(values)))
        literal = f"Packet(data:{array}.of({data}),{field}:0b{bits[::-1]})"
        answer = f"Packet({field}: 0b{bits[::-1]}, data: 배열{values[::-1]})"
        echoes.append(normal(path, ["echo", literal], answer))
        # Each list must fit in exactly one image, including after a yield.
        for _, _, xs in packets:
            answer = f"있음(배열{xs})" if len(xs) == len(values) else "없음"
            job = normal(path, ["convert", str(xs)], answer)
            conversions.append(job)
            if len(xs) == len(values):
                limit = job[3]-1  # Stop just before returning the converted array.
                conversions.append((path, job[1], limit, limit, ("E_RESOURCE", "3-3")))
    assert len(array_slots) == 1
    records.extend(echoes)
    # The last request names a field belonging only to the middle image.
    # Reject it during admission, before either valid image can run.
    mark, tag = (job[0] for job in echoes)
    wrong = "Packet(tag:0b0000011,data:array<integer,4>.of(3,5,7,9))"
    p = subprocess.run([exe, "--memory-stats", "run-images", "--slice-instructions", "1",
                        "--image", mark, "main", "--image", tag, "echo", "--arg", wrong,
                        "--image", mark, "echo", "--arg", wrong], capture_output=True, timeout=30)
    assert p.returncode == 2 and not p.stdout and p.stderr.startswith(f"{mark}:1 [-] E_FIELD:".encode()), p
    assert json.loads(p.stderr.splitlines()[-1])["runsStarted"] == 0

    # The same local handle must keep its own sign, bit-string kind and
    # width after every switch. Decode the stored table independently.
    scalars, scalar_slots = [], set()
    for kind, width, expr, expected in [
            ("signed", 1, "signed<1>.wrap(1)", "-1"),
            ("unsigned", 1, "unsigned<1>.wrap(1)", "1"),
            ("bits", 1, "bits.bit_not(0b0)", "0b1"),
            ("signed", 8, "signed<8>.wrap_add(127,1)", "-128"),
            ("unsigned", 64, "unsigned<64>.wrap_sub(0,1)", str(2**64-1)),
            ("bits", 64, "bits.bit_not(0b" + "0"*64 + ")", "0b" + "1"*64)]:
        group = f"{kind}{width}"
        src = home / (group + ".omni")
        path = src.with_suffix(".obc")
        code = fn(1, "main", [], f"{kind}<{width}>", ["return " + expr])
        src.write_bytes(pin(code, group, 0, True).encode())
        sources[path] = src.name, src.read_text(encoding="utf8").splitlines(), group
        run(exe, "build", src, path)
        files[path] = digest(path)
        table = {}
        decode(path.read_bytes(), table_trace=table)
        entry, = table["rows"]
        assert entry["family"] == "machine" and entry["width"] == width
        assert entry.get("signed") is (None if kind == "bits" else kind == "signed")
        scalar_slots.add(entry["type"])
        job = normal(path, ["main"], expected)
        scalars.append(job)
        limit = job[3]-1
        scalars.append((path, job[1], limit, limit, ("E_RESOURCE", "1-2")))
    assert len(scalar_slots) == 1
    exercise(scalars, 1)
    exercise(scalars[::-1], 1)

    jobs = [zero, items, short, failed, flip, exact, *records, *conversions]
    for q in (1, 7, 16000000):
        exercise(jobs, q)
        exercise(jobs[::-1], q)
    data = normal(image, ["alternatingData", "200"], str(200*(2*200+7)))
    _, rows, _ = exercise([data, items], 7, "32KiB")
    assert all(r["collections"] > 1 for r in rows)
    args, rows, peak = exercise([small, failed], 1)
    assert exercise([small, failed], 1, peak)[1] == rows
    p = subprocess.run([exe, "--run-memory", str(peak-1), *args], capture_output=True, timeout=30)
    assert p.returncode == 3 and not p.stdout and b"E_RESOURCE" in p.stderr, p
    # The same image, entry and argument keep independent live heaps.
    # A local fault must carry the exact saved append site, even after GC.
    grow = normal(image, ["size0", "1"], "512")
    low_case = (*grow[1], "--image-memory", "2KiB")
    high_case = (*grow[1], "--image-memory", "4KiB")
    cmd = ["run-images", "--slice-instructions", "1", "--image", image]
    p = subprocess.run([exe, *cmd, *low_case, "--image", image, *small[1]], capture_output=True, timeout=30)
    assert p.returncode == 1 and not p.stderr, p
    fault, peer = json.loads(p.stdout)["images"]
    assert 0 < fault["instructions"] < grow[3] and "--image-memory" in fault["message"]
    assert peer["value"] == "6" and "memoryLimitBytes" not in peer and "memoryPeakBytes" not in peer
    low_job = image, low_case, None, fault["instructions"], ("E_RESOURCE", "17-3-2-2-1")
    high_job = image, high_case, None, grow[3], "512"
    for q in (1, 7, 16000000):
        for jobs in ([low_job, high_job], [high_job, low_job]):
            _, results, _ = exercise(jobs, q, "256KiB")
            for job, row in zip(jobs, results, strict=True):
                assert row["memoryLimitBytes"] == (2048 if job == low_job else 4096)
                assert 0 < row["memoryPeakBytes"] <= row["memoryLimitBytes"] and row["collections"]
    # The first threshold is half the local allowance, rounded down. Use
    # the isolated batch peak to put it exactly there or one byte higher.
    # Stopping before return excludes the final collection in both cases.
    got, (sample,) = calls(exe, image, [["size0", "1"]], "16KiB")
    assert got == [512] and sample["collections"] == 1
    top, last = sample["gcPeakBytes"], grow[3]-1
    boundary = []
    for extra in (1, 2):
        case = (*grow[1], "--image-memory", str(2*top+extra))
        boundary.append((image, case, None, grow[3], "512"))
        boundary.append((image, case, last, last, ("E_RESOURCE", "17-3-2-3")))
    for jobs, counts in ((boundary, [2, 1, 1, 0]), (boundary[::-1], [0, 1, 1, 2])):
        _, rows, _ = exercise(jobs, 1, "256KiB")
        assert [r["collections"] for r in rows] == counts, rows
        assert all(r["memoryPeakBytes"] == top for r in rows)
    # One list lives across collections. Trap once while evaluating the
    # input and once while rendering the return. Neither may invalidate
    # another program's stack, returned text or diagnostic.
    numbers = str(list(range(100)))
    value = f"성공(있음({numbers}))"
    count = normal(other, ["flip", numbers], value)[3]
    job = ["--image", other, "flip", "--arg", numbers, "--image-memory"]
    baseline = ["run-images", "--slice-instructions", "1", *job, "16KiB"]
    top = json.loads(run(exe, *baseline))["images"][0]["memoryPeakBytes"]
    for quantum, caps in ((1, [top, 9216, top-1, top]), (16000000, [top, top-1, 9216, top])):
        args0 = [arg for cap in caps for arg in (*job, str(cap))]
        p = subprocess.run([exe, "--run-memory", "64KiB", "run-images", "--slice-instructions",
                            str(quantum), *args0], capture_output=True, timeout=30)
        assert p.returncode == 1 and not p.stderr, p
        for cap, row in zip(caps, json.loads(p.stdout)["images"], strict=True):
            assert row["collections"] and row["memoryPeakBytes"] <= cap
            if cap == top:
                assert row["value"] == value and row["instructions"] == count
                continue
            assert row["code"] == "E_RESOURCE" and "value" not in row
            site = (0, other.name, 1, "-") if cap == 9216 else (count, source.name, 6, "1-4")
            assert (row["instructions"], Path(row["file"]).name, row["line"], row["path"]) == site
            if cap == 9216:
                assert row["turns"] == 1
    # First allocation, exact fit and one byte short. No implicit split.
    args0 = [*cmd, *small[1], "--image-memory"]
    p = subprocess.run([exe, "--memory-stats", *args0, "1GiB"], capture_output=True, timeout=30)
    assert p.returncode == 0 and not json.loads(p.stderr)["split"], p
    limit = json.loads(p.stdout)["images"][0]["memoryPeakBytes"]
    assert json.loads(run(exe, *args0, limit))["images"][0]["value"] == "6"
    p = subprocess.run([exe, *args0, str(limit-1)], capture_output=True, timeout=30)
    assert p.returncode == 1 and not p.stderr and json.loads(p.stdout)["images"][0]["code"] == "E_RESOURCE", p
    for cap in ("1", "2"):
        p = subprocess.run([exe, "--run-memory", "1", *args0, cap], capture_output=True, timeout=30)
        assert p.returncode == 3 and not p.stdout and b"--run-memory" in p.stderr, p
    for bad in ("0", "-1", "2GiB", "1K"):
        run(exe, *args0, bad, error="E_ARGUMENT")
    run(exe, *args0, "1MiB", "--image-memory", 1, error="E_ARGUMENT")
    run(exe, *cmd, *small[1], "--limit", 1, "--image-memory", 1, error="E_ARGUMENT")
    # An image stopped just before returning cannot pin the interrupted
    # stack for the next image. All eight faults fit when run in sequence.
    long_case = ["--image", image, "alternatingData", "--arg", "200", "--limit", "16500"]
    p = subprocess.run([exe, "--run-memory", "32KiB", "run-images", "--slice-instructions", "16000000",
                        *long_case*8, "--image", image, "small", "--arg", "4"],
                       capture_output=True, timeout=30)
    assert p.returncode == 1 and not p.stderr, p
    rows = json.loads(p.stdout)["images"]
    assert [r.get("code", r.get("value")) for r in rows] == ["E_RESOURCE"]*8 + ["6"]
    # Exhausting the host's heap is fatal, including list allocations
    # rejected before they reach the underlying allocator.
    xs = "[" + ",".join(["1"]*300) + "]"
    run(exe, "--run-memory", "8KiB", *args, "--image", other, "flip", "--arg", xs, error="E_RESOURCE")
    run(exe, *args, "--limit", 0, error="E_ARGUMENT")
    run(exe, *args, "--image", image, "small", "--arg", '"bad"', error="E_TYPE")
    live, nested, tasks, readers = scheduled_images(exe, home, files, sources, summaries)
    for q in (1, 7, 32, 16000000):
        exercise([zero, *nested, exact], q)
        exercise([exact, *reversed(nested), zero], q)
        exercise([items, *tasks, small], q)
        exercise([small, *reversed(tasks), items], q)
    _, rows, _ = exercise([live, items], 7, "32KiB")
    assert all(r["collections"] > 1 for r in rows)
    run(exe, "run-many", home/"저녁준비.obc", "--case", "주함수", error="E_BATCH_EFFECT")
    for q in (1, 31, 16000000):
        _, rows, _ = exercise([items, *readers, small], q)
        assert any(r.get("tasks", {}).get("chunkParks") for r in rows)
        exercise([small, *reversed(readers), items], q)
    # Compare at the same private limits, including source IDs, last
    # logical turns, task counters, GC and file leases, in both orders.
    mixed_jobs = [zero, items, short, failed, flip, exact, *records, *conversions]
    for batch in (mixed_jobs, [live, *nested, exact], [items, *tasks, small], [*readers, short, items]):
        for order, q in ((batch, 1), (batch[::-1], 16000000)):
            control = exercise(order, q, "16MiB", 0)[1]
            for workers in (1, 2, len(batch)):
                assert exercise(order, q, "16MiB", workers)[1] == control
    # The first fault must not spend a byte of the successful neighbour's
    # allowance. Each case also fits when the caps sum to the exact budget.
    prefix = ["run-images", "--slice-instructions", "7"]
    tiny = ["--image", image, *small[1], "--image-memory", "1"]
    # One missing byte changes the neighbour's first GC threshold.
    peer = ["--image", image, *boundary[2][1]]
    total = str(int(peer[-1])+1)
    for order, step in ((tiny + peer, 1), (peer + tiny, -1)):
        for workers in (1, 2):
            p = subprocess.run([exe, "--run-memory", total, *prefix, "--workers", str(workers), *order],
                               capture_output=True, timeout=30)
            assert p.returncode == 1 and not p.stderr, p
            bad, good = json.loads(p.stdout)["images"][::step]
            assert bad["code"] == "E_RESOURCE" and "--image-memory" in bad["message"]
            assert bad["instructions"] == bad["memoryPeakBytes"] == 0 and good["value"] == "512"
            assert good["collections"] == 1
    assert exercise([low_job], 1, "2KiB", 1)[1][0]["code"] == "E_RESOURCE"
    # Even preallocated diagnostics cannot waive the final report budget.
    p = subprocess.run([exe, "--memory-stats", "--run-memory", "2", *prefix, "--workers", "2", *tiny, *tiny],
                       capture_output=True, timeout=30)
    assert p.returncode == 3 and not p.stdout and b"--run-memory" in p.stderr, p
    assert json.loads(p.stderr.splitlines()[-1])["runsStarted"] == 1
    for bad in ("0", "-1", "3", "17", "1KiB", "99999999999999999"):
        run(exe, *prefix, "--workers", bad, *tiny, *peer, error="E_ARGUMENT")
    run(exe, *prefix, "--workers", 2, *peer, *tiny[:-2], error="E_ARGUMENT")
    run(exe, *prefix, "--workers", 1, "--workers", 1, *peer, error="E_ARGUMENT")
    grant, data = home / "첫바이트.obc", home / "앞 입력.bin"
    # Reject overcommit before opening an invalid file or starting any run.
    missing = ["--image", grant, "주함수", "--read-file", home/"missing", "--image-memory", "1"]
    p = subprocess.run([exe, "--memory-stats", "--run-memory", peer[-1], *prefix, "--workers", "2",
                        *peer, *missing], capture_output=True, timeout=30)
    assert p.returncode == 3 and not p.stdout and b"E_RESOURCE" in p.stderr, p
    assert json.loads(p.stderr.splitlines()[-1])["runsStarted"] == 0
    run(exe, *args, "--image", grant, "주함수", error="E_BATCH_EFFECT")
    run(exe, "run-many", grant, "--case", "주함수", error="E_BATCH_EFFECT")
    run(exe, *args, "--image", image, "small", "--read-file", data, error="E_ENTRY")
    read = [*args, "--image", grant, "주함수", "--read-file", data]
    run(exe, *read, "--image", grant, "주함수", "--read-file", home/"missing", error="E_FILE_GRANT")
    # The middle image fails on its second grant. No earlier image ran,
    # and neither the preceding nor the last document owns the diagnostic.
    pair = home / "pair.obc"
    p = subprocess.run([exe, *read, "--image", pair, "main", "--read-file", data, "--arg", "77",
                        "--read-file", home/"missing", "--image", image, "small", "--arg", "4"],
                       capture_output=True, timeout=30)
    assert p.returncode == 2 and not p.stdout and p.stderr.startswith(f"{pair}:1 [-] E_FILE_GRANT:".encode()), p
    # Validate every signature before the first file is opened.
    run(exe, *args, "--image", grant, "주함수", "--read-file", home/"missing",
        "--image", image, "small", "--arg", '"bad"', error="E_TYPE")
    run(exe, *read, "--chunk-bytes", 0, "--chunk-bytes", 1, error="E_ARGUMENT")
    # A channel raises the OBC feature level even when a separate function
    # still takes file authority. Inspect the entire image before any turn.
    mixed = home / "mixed.omni"
    mixed.write_bytes((prog(["return channel.arm(rx)"]) +
                       fn(2, "first", [("src0", "file.source")], "result<file.reader,file.error>",
                          ["return file.open_read(src0)"])).encode())
    run(exe, "build", mixed, mixed.with_suffix(".obc"))
    run(exe, *args, "--image", mixed.with_suffix(".obc"), "main", error="E_BATCH_EFFECT")
    # A recursive task needs a full stack reservation. The outer program
    # must still catch a fault after that reservation has been refused.
    rejected = home / "reject.omni"
    code = fn(1, "worker", [("n", "integer")], "result<integer,text>", [
        choose("n=0", "return ok(7)", "return worker(n:n-1)")]) + fn(
        2, "main", [("q", "integer")], "integer", [
            match("task.start(worker(n:0))", ["return 7%q"], ["return 19"])])
    rejected.write_bytes(code.encode())
    run(exe, "build", rejected, rejected.with_suffix(".obc"))
    start = ["run-images", "--slice-instructions", 16000000, "--image", rejected.with_suffix(".obc"),
             "main", "--arg", 0]
    sibling = ["--image", image, "small", "--arg", 4]
    for shared, private in (("4KiB", []), ("1MiB", ["--image-memory", "4KiB"])):
        low = subprocess.run([exe, "--run-memory", shared, *map(str, start + private + sibling)],
                             capture_output=True, timeout=30)
        assert low.returncode == 1 and not low.stderr, low
        fault, peer = json.loads(low.stdout)["images"]
        assert (fault["code"], fault["path"], peer["value"]) == ("E_ZERO_DIVIDE", "2-3-1-1", "6")
    enough = run(exe, "--run-memory", "8KiB", *start, *sibling)
    assert [r["value"] for r in json.loads(enough)["images"]] == ["19", "6"]
    assert all(digest(p) == before for p, before in files.items())
    print("프로그램별 메모리 · 개별 중단과 원문 위치, 교대·회수, 경계와 전체 한도 우선순위")
    print("프로그램 교대 · 동명 함수와 독립 자료형, 재귀·명령 한도·오류 위치, 목록 회수와 메모리 경계")
    print("고정 폭 교대 · 같은 자료형 번호에서 부호·비트열 구별, 1·8·64비트 경계와 중단 위치")
    print("배열 교대 · 같은 자료형 번호에 길이 2와 4, 목록 변환의 성공과 없음, 반환 직전 중단 위치")
    print("통신 크기 · 같은 자료형 번호의 서로 다른 묶음, 정확한 예산과 한 바이트 미달, 전달과 회수")
    print("작업 교대 · 단독 작업 집계와 예산, 취소·정리, 두 연결 방식과 대기 중단, 먼저 반환한 목록 보존")
    print("읽기 교대 · 파일별 권한, 인계와 만료, 조각·연결 예산 및 대기, 입력 순서와 원본 보존")


def task_reservations(exe, home):
    # Each case passed, then failed at a *higher* limit in 248ada5.
    # Keep the instruction just before admission distinct from allocation
    # failure inside an already admitted task. Amounts include VM headers.
    data = home / "reservation.bin"
    data.write_bytes(b"A")
    small = ["const z value:list.length([1])", "const p value:list.length([1,1])"]
    larger = [small[0], "const p value:list.length([1,1,1,1,1])"]
    task = "result<result<integer,task_reason<text>>,task.start_error>"
    child = fn(1, "body", [("p", "integer")], "result<integer,text>", ["return ok(p)"]) + fn(
        2, "main", [], task, [*small, "const h value:propagate(task.start(body(p:p)))", "return ok(task.wait(h))"])
    read = fn(1, "body", [("inputFile", "file.source")], "result<integer,file.error>",
              [*larger, OPEN, "return ok(p)"]) + file_entry("integer")
    # This list exists only on the operand stack when reserving the cleanup.
    cleanup = fn(1, "finish0", [("saved", "list<integer>")], "result<boolean,text>", [
        choose("list.length(saved)=3", "return ok(true)", 'return err("missing")')]) + fn(
        2, "parent0", [], "result<integer,task.start_error>", [
            *larger, "const accepted value:propagate(task.cleanup(finish0(saved:[p,1,p])))", "return ok(p)"]) + fn(
        3, "main", [], "result<result<integer,task_reason<task.start_error>>,task.start_error>", [
            "const g value:propagate(task.scope(parent0()))", "return ok(task.wait(g))"])
    # The first completed task is collectible. Recursion forces the second
    # task to reserve the full stack even though this call returns directly.
    deep = fn(1, "small", [], "result<integer,text>", ["return ok(1)"]) + fn(
        2, "b2", [], "result<integer,text>", [choose("false", "return b2()", "return ok(34)")]) + fn(
        3, "main", [], task, ["const h value:propagate(task.start(small()))", "const a value:task.wait(h)",
            match("a", ["return ok(result<integer,task_reason<text>>.err(e))"],
                  ["const discard value:[" + ",".join(["v"]*15) + "]",
                   "const b value:propagate(task.start(b2()))", "return ok(task.wait(b))"])])
    no_space = "실패(시작공간부족)"
    for name, code, answer, first, gap, end, refused, started in (
        ("child", child, 2, 1544, 1906, 1920, no_space, 1),
        ("read", read, 5, 2704, 3266, 3344, "성공(실패(실행실패(읽기공간부족)))", 2),
        ("cleanup", cleanup, 5, 3248, 3618, 3888, "성공(실패(실행실패(시작공간부족)))", 2),
        ("deep", deep, 34, 7944, 8482, 8648, no_space, 2),
    ):
        source, image = home/(name+"-reservation.omni"), home/(name+"-reservation.obc")
        source.write_bytes(code.encode())
        run(exe, "build", source, image)
        opts = ["--read-file", data] if name == "read" else []
        expected = f"성공(성공({answer}))"
        for path in (source, image):
            assert run(exe, "--run-memory", gap, "run", path, "main", *opts) == expected
        caps = [first-1, first, gap-1, gap, end-1, end]
        for quantum, workers, order in [(1, [], caps), (32, ["--workers", 2], caps[::-1])]:
            args = ["run-images", "--slice-instructions", quantum, *workers]
            for limit in order:
                args.extend(["--image", image, "main", *opts, "--image-memory", limit])
            rows = json.loads(run(exe, *args))["images"]
            for limit, row in zip(order, rows, strict=True):
                assert row["memoryPeakBytes"] <= row["memoryLimitBytes"] == limit, row
                assert row["value"] == (refused if limit < first else expected), row
                assert row["tasks"]["started"] == started - (limit < first), row
            assert len({row["instructions"] for row in rows if row["value"] == expected}) == 1
    assert data.read_bytes() == b"A"
    print("작업 예약 · 자식, 재귀, 정리와 파일 읽기표의 예산 역전 및 한 바이트 부족 경계")


def file_values(exe, home):
    # A reducer consumes chunks. Neither its initial state nor finishing
    # the sum for frames (1,2), (2,3) needs a file grant.
    stereo = build_stereo(exe, STEREO, home/"stereo.obc")
    sample = "누계(프레임수:2,왼쪽합:5,오른쪽합:13,모노합:34,변화합:2,직전왼쪽:2,직전오른쪽:3)"
    empty = "누계(프레임수: 0, 왼쪽합: 0, 오른쪽합: 0, 모노합: 0, 변화합: 0, 직전왼쪽: 0, 직전오른쪽: 0)"
    expected = [empty, "성공(측정(프레임수: 2, 왼쪽평균제곱: 5/2, 오른쪽평균제곱: 13/2, 모노평균제곱: 17/4, 변화제곱합: 2))",
                '실패("E_PCM_EMPTY")']
    cases = [["시작"], ["완료", sample], ["완료", empty]]
    # A literal-only comparison must not approve a file-driven edit.
    run(exe, "run-many", stereo, *command(cases), error="E_BATCH_EFFECT")
    prefix = ["run-images", "--slice-instructions", 1]
    jobs = []
    for name, *values in cases:
        jobs.extend(["--image", stereo, name])
        for value in values:
            jobs.extend(["--arg", value])
        jobs.extend(["--image-memory", "1MiB"])
    for mode in ([], ["--workers", 2]):
        rows = json.loads(run(exe, *prefix, *mode, *jobs))["images"]
        assert [r["value"] for r in rows] == expected and all("tasks" not in r for r in rows)

    def build(name, code):
        source, image = home/(name+".omni"), home/(name+".obc")
        source.write_bytes(code.encode())
        run(exe, "build", source, image)
        return image

    plain = fn(1, "plain", [("x", "integer")], "integer", ["return x"])
    other = fn(2, "other", [("x", "integer")], "integer", ["return 11"])
    queries = (fn(3, "codeOf", [("e", "file.error")], "text", ["return file.error_code(e)"]) +
               fn(4, "osOf", [("e", "file.error")], "option<integer>", ["return file.os_code(e)"]) +
               fn(5, "lengthOf", [("c", "file.chunk")], "integer", ["return file.chunk_length(c)"]) +
               fn(6, "byteOf", [("c", "file.chunk")], "option<integer>", ["return file.chunk_at(c,0)"]))
    data = build("supplied", plain + other + queries)
    compare = ["--fn", "plain", "--fn", "other", "--case", "--arg", 17]
    run(exe, "contrast", data, *compare, error="E_BATCH_EFFECT")
    case = ["--case", "plain", "--arg", 17]
    run(exe, "run-many", data, "--region", *case, error="E_BATCH_EFFECT")
    result = json.loads(run(exe, *prefix, "--image", data, "plain", "--arg", 17))
    assert result["images"][0]["value"] == "17"
    issues = json.loads(run(exe, "inspect-region", data, "plain"))["findings"]
    assert [(i["reason"], i["scope"]) for i in issues] == [("batchInputs", "image")]
    for name in ("lengthOf", "codeOf"):
        issues = json.loads(run(exe, "inspect-region", data, name))["findings"]
        assert {i["reason"] for i in issues} == {"unsupported", "batchInputs"}
        run(exe, *prefix, "--image", data, name, "--arg", 0, error="E_TYPE")
        run(exe, *prefix, "--image", data, name, "--read-file", home/"missing", error="E_ENTRY")
    run(exe, *prefix, "--image", stereo, "시작", "--chunk-bytes", 0, error="E_ARGUMENT")

    # An unused capability alone still excludes the whole image, even
    # beneath an option and even if another job was admitted first.
    for n, kind in enumerate(("option<file.source>", "file.reader", "file.receiver")):
        forbidden = build(f"grant{n}", plain + other + queries +
                          fn(7, "unused", [("x", kind)], "integer", ["return 1"]))
        run(exe, *prefix, *jobs, "--image", forbidden, "plain", "--arg", 17, error="E_BATCH_EFFECT")
        run(exe, "run-many", forbidden, *case, error="E_BATCH_EFFECT")
        run(exe, "contrast", forbidden, *compare, error="E_BATCH_EFFECT")
    channel = build("channelValues", prog(["return channel.arm(rx)"]) + other + queries)
    run(exe, "run-many", channel, "--case", "other", "--arg", 17, error="E_BATCH_EFFECT")
    assert json.loads(run(exe, *prefix, "--image", channel, "main"))["images"][0]["value"] == "성공(참)"
    print("파일 값과 권한 · 스테레오 초기화·평균·빈 입력, 묶음·병렬·비교·보호 구간, 권한과 통신 구별")


def main(exe, prior, home):
    source = home / "calls.omni"
    source.write_bytes(pin(program(), "call-storage", 0, True).encode())
    saved, image = home / "calls.ons", home / "calls.obc"
    run(exe, "pack", saved, source)
    run(exe, "build", saved, image)
    key = digest(image)
    depths = (0, 1, 31, 62, 63)
    counts = (4, 4000)
    cases = [["flip", str(n), "17", "29"] for n in depths]
    cases += [["alternate", str(n)] for n in counts]
    cases += [["pending", "41"], ["overlap"], ["user", "9"]]
    expected = [2917 if n % 2 else 1729 for n in depths]
    expected += [(n*2+2)*n for n in counts] + [10+sum(range(42)), 4311, 34]
    values, samples = calls(exe, image, cases)
    assert values == expected
    assert len({s["gcPeakBytes"] for s in samples[:len(depths)]}) == 1
    short, long = samples[len(depths):len(depths)+2]
    assert short["gcPeakBytes"] == long["gcPeakBytes"] and not long["collections"]
    # A collection, even one that freed earlier scratch space, must not
    # turn alternating stack-only calls into a fresh allocation per call.
    for name, answer in (("alternate", lambda n: (2*n+2)*n),
                         ("nestedAlternate", lambda n: (3*n+5)*n)):
        got, (few, many) = calls(exe, image, [[name, str(n)] for n in counts], "4KiB")
        assert got == [answer(n) for n in counts]
        for metric in ("collections", "gcPeakBytes"):
            assert many[metric] == few[metric], (name, metric, few, many)
    assert calls(exe, image, cases[:len(depths)], "2KiB")[0] == expected[:len(depths)]
    # Source, package, and the verified instruction stream all use the same
    # argument order. The CLI also runs without the batch measurement path.
    for path in (source, saved, image):
        assert run(exe, "run", path, "flip", "--arg", "63", "--arg", "17", "--arg", "29") == "2917"
        assert run(exe, "run", path, "pending", "--arg", "41") == "871"
    a, b = -(2**201+7), 2**272+3
    grown, measurements = calls(exe, image, [["grow", "60", str(a), str(b)]], "4KiB")
    assert grown == [(a*100+b)*6**30] and measurements[0]["collections"] > 0
    # wide returns 2*x, small adds 2, medium returns x+1. Keep lists with
    # lengths 2, 3 and (in the three-callee case) 3 alive across calls.
    n = 2000
    data = [["alternatingData", str(n)], ["threeSizes", str(n)]]
    for limit in ("4KiB", "32KiB"):
        got, usage = calls(exe, image, data, limit)
        assert got == [n*(2*n+7), n*(3*n+11)] and all(s["collections"] > 0 for s in usage)
        if prior:
            old_values, old_usage = calls(prior, image, data, limit)
            assert old_values == got
            for case, was, now in zip(data, old_usage, usage, strict=True):
                assert was["instructions"] == now["instructions"]
                print(case[0], limit, "· 회수", was["collections"], "→", now["collections"])
    for limit in (5016, 5048, 5496):
        assert run(exe, "--run-memory", limit, "run", image, "forward", "--arg", 7) == "519"
    problems = [(["flip", "64", "1", "2"], "E_RESOURCE", "1-5-2-1"),
                (["outer", "0"], "E_ZERO_DIVIDE", "8-3")]
    roots = json.loads(saved.read_bytes())["roots"]
    errors = [failure(exe, image, roots, *probe) for probe in problems]
    assert "깊이 한도(64)" in errors[0]
    task_reservations(exe, home)
    file_values(exe, home)
    image_turns(exe, home, image, saved)
    print("호출 공간 · 64단계", samples[len(depths)-1]["gcPeakBytes"], "바이트 · 4,000회 교차",
          long["gcPeakBytes"], "바이트 · 큰 정수 회수", measurements[0]["collections"], "회")
    if prior:
        old = home / "previous.obc"
        run(prior, "build", saved, old)
        assert digest(old) == key
        original, before = calls(prior, image, cases)
        assert original == expected and calls(exe, old, cases)[0] == expected
        assert [s["instructions"] for s in before] == [s["instructions"] for s in samples]
        assert errors == [failure(prior, image, roots, *probe) for probe in problems]
        print("직전판 대조 · 명령 파일·실행 수·오류 위치 일치 · 호출 깊이별 최고치",
              [s["gcPeakBytes"] for s in before[:len(depths)]], "→",
              [s["gcPeakBytes"] for s in samples[:len(depths)]])
    assert digest(image) == key


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--prior-exe", type=Path)
    options = parser.parse_args()
    with TemporaryDirectory(prefix="옴니스 호출 ") as temp:
        main(options.exe.resolve(), options.prior_exe, Path(temp))
