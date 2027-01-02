"""Check file read precedence, cleanup and host failure recovery on the real VM."""
import argparse
from hashlib import sha256
import json
import os
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from check_file_range import chunk_request
from check_refactor import ROOT, run
from check_virt_file import ERROR, some, with_reader
from source_fixture import fixed_id, pin
from test_channels import fn, match
from test_file_handoff import OPEN, branches, leaf, outer, root


def revoked():
    # One still-open file. The alias used below has lost ownership.
    stale = branches("file.read_chunk(r,-1,0)", ("실패(e)", ["return ok(file.error_code(e))"]),
                     ("성공(v)", ['return ok("unexpected data")']))
    return (leaf([OPEN, "const live value:propagate(file.move_read(r,dst))", stale])
            + outer("leaf(src:src,dst:dst)", ["return ok(answer)"]) + root())


def reread(offset):
    # Continue with a different read after either a failed request or EOF.
    second = match("file.read_chunk(r,1,3)", ERROR, [some("v", "return ok(file.chunk_length(item))")])
    return with_reader([match(f"file.read_chunk(r,{offset},3)", [second], [second], "first", "problem")])


def each_chunk():
    # First visit all bytes, then revisit up to the first 255, skipping zeroes.
    scan = fn(1, "scan", [("part", "file.chunk")], "integer", [
        "var total type:integer value:1",
        "loop mode:each items:part name:octet\n@-1 set target:total value:total*256+octet",
        "반복 방식:각각 모음:part 이름:값0\n"
        "@-1 if 값0=0\n@-1-1 then\n@-1-1-1 continue\n@-1-2 else\n"
        "@-2 if 값0=255\n@-2-1 then\n@-2-1-1 break\n@-2-2 else\n"
        "@-3 set target:total value:total*256+값0",
        "return total"])
    return scan + with_reader([match("file.read_chunk(r,0,4)", ERROR,
                                     [some("v", "return ok(scan(part:item))")])])


def after_break(keep):
    read = match("file.read_chunk(r,1,3)", ["return ok(0-file.chunk_length(first))"] if keep else ERROR,
                 [some("v", "return ok(file.chunk_length(item))")])
    body = branches("got", ("없음", ["return ok(-10)"]), ("있음(first)", [
        "loop mode:each items:first name:octet\n@-1 break", read]))
    return with_reader([match("file.read_chunk(r,0,3)", ERROR, [body], "got")])


def saved_bytes():
    # Only the list survives the first read. Appending must not change
    # that version or reacquire the original chunk's budget.
    combine = fn(1, "combine", [("before", "list<integer>"), ("after", "list<integer>")], "integer", [
        "var total type:integer value:1",
        *(f"loop mode:each items:{items} name:x\n@-1 set target:total value:total*256+x"
          for items in ("list.append(before,128)", "after", "before")),
        "return total"])
    second = match("file.read_chunk(r,1,3)", ERROR, [
        some("v", "return ok(combine(before:saved,after:배열.목록으로(item)))")])
    first = branches("got", ("없음", ["return ok(-10)"]), ("있음(part)", [
        "const saved value:array.to_list(part)", second]))
    return combine + with_reader([match("file.read_chunk(r,0,3)", ERROR, [first], "got")])


def check(exe, fault, home):
    raw = home/"bytes.bin"
    data = b"A\0\xffZ"
    raw.write_bytes(data)

    def build(name, text):
        source, image = home/(name+".omni"), home/(name+".obc")
        source.write_bytes(text.encode())
        run(exe, "build", source, image)
        return image

    def audit(tool, image, budget, *, parks=0):
        lines = run(tool, "audit-tasks", image, "--review-files", "main", "--read-file", raw, "--chunk-bytes", budget)
        events = list(map(json.loads, lines.splitlines()))
        opened, = [e for e in events if e["event"] == "file-open"]
        closed, = [e for e in events if e["event"] == "file-close"]
        assert opened["ticket"] == closed["ticket"] and closed["state"] == "ok"
        assert events[-1]["fileClosers"] == 1 and events[-1]["chunkParks"] == parks
        assert raw.read_bytes() == data
        return events, [e for e in events if e["event"] == "file-read"]

    def scanned(payload):
        if not payload:  # EOF produces none, never an empty chunk.
            return "성공(성공(-10))"
        kept = payload.partition(b"\xff")[0].replace(b"\0", b"")
        number = int.from_bytes(b"\1" + payload + kept, "big")
        return f"성공(성공({number}))"

    image = build("each", each_chunk())
    for size in (3, 4):  # A tight budget can shorten a successful read.
        events, (read,) = audit(exe, image, 48 + size)
        assert read["state"] == "data" and read["readSha256"] == sha256(data[:size]).hexdigest()
        assert events[-1]["value"] == scanned(data[:size])

    # Interleave two live iterators one instruction at a time. Skipping the
    # leading zero in the second file must still visit both following bytes.
    peer, empty = home/"peer.bin", home/"empty.bin"
    other = b"\0AZ"
    peer.write_bytes(other)
    empty.write_bytes(b"")
    jobs = [arg for path in (raw, peer, empty) for arg in ("--image", image, "main", "--read-file", path)]
    rows = json.loads(run(exe, "run-images", "--slice-instructions", 1, *jobs))["images"]
    assert all(row["status"] == "returned" and row["turns"] == row["instructions"] for row in rows)
    assert [row["value"] for row in rows] == [scanned(x) for x in (data, other, b"")]

    # Independent windows over the original bytes, including one whose
    # maximum straddles a 4096-byte read and one with a tied maximum.
    frames, peak = home/"frames.bin", home/"peak.obc"
    payload = bytes([16])*4094 + bytes([255])*6 + bytes([8])*18
    frames.write_bytes(payload)
    run(exe, "build", ROOT/"examples/media/지연구간.omni", peak)
    # Check A, B, A before granting any files. Reuse A's verified prefix,
    # but keep room in the loader to type a previously unseen literal.
    pending = ["--image", peak, "주함수", "--read-file", home/"absent.bin", "--arg"]
    before_open = ["run-images", "--slice-instructions", 1, *pending, 3,
                   "--image", image, "main", "--read-file", peer, *pending]
    run(exe, *before_open, "unsigned<63>.of(2)", error="E_TYPE")
    run(exe, *before_open, "option<unsigned<63>>.some(1)",
        error="E_TYPE: 정수 값이 필요한데 option<unsigned<63>> 값입니다.")
    run(exe, *before_open, 2, error="E_FILE_GRANT")

    windows = [(frames, 6), (frames, 1), (raw, 5), (empty, 1), (frames, 0), (raw, 2)]
    jobs = [arg for path, width in windows for arg in
            ("--image", peak, "주함수", "--read-file", path, "--arg", width)]
    rows = json.loads(run(exe, "run-images", "--slice-instructions", 31, *jobs))["images"]
    for (path, width), row in zip(windows, rows, strict=True):
        times = path.read_bytes()
        if not width:
            want = '성공(실패(실행실패("E_CAPACITY")))'
        elif width > len(times):
            want = "성공(성공(없음))"
        else:
            totals = [sum(times[i:i+width]) for i in range(len(times)-width+1)]
            best = max(totals)
            want = f"성공(성공(있음(분석::지연구간(첫프레임: {totals.index(best)+1}, 소요시간: {best}))))"
        assert row["value"] == want, row
    # The same reducer can stream past the task limit without changing
    # its width at build time. Check every candidate on the original bytes.
    long_frames = home/"long.bin"
    source = bytes(192 if 4081 <= i < 4119 else i*7 % 17 for i in range(131072))
    long_frames.write_bytes(source)
    for path, width in [*windows, (empty, -1), (long_frames, 65)]:
        data_in = path.read_bytes()
        p = subprocess.run([exe, "--build-memory", "32MiB", "--run-memory", "4MiB",
                            "fold-file", peak, "분석::시작", "분석::누적", "분석::완료",
                            "--read-file", path, "--arg", str(width), "--require-ok"],
                           capture_output=True, timeout=45)
        assert p.returncode == int(width <= 0) and not p.stderr, p
        doc = json.loads(p.stdout)
        value = doc["root"]
        failed_step = width <= 0 and bool(data_in)
        assert doc["phase"] == ("step" if failed_step else "finish")
        assert doc["bytesRead"] == (min(512, len(data_in)) if failed_step else len(data_in))
        assert doc["chunks"] == (doc["bytesRead"]+511)//512
        if width <= 0:
            assert value["tag"] == "err" and value["payload"]["value"] == "E_CAPACITY"
            continue
        assert value["tag"] == "ok"
        record = value["payload"]
        if width > len(data_in):
            assert record["tag"] == "none"
            continue
        totals = [sum(data_in[i:i+width]) for i in range(len(data_in)-width+1)]
        best = max(totals)
        assert record["tag"] == "some"
        fields = record["payload"]["fields"]
        assert int(fields["첫프레임"]["value"]) == totals.index(best)+1
        assert int(fields["소요시간"]["value"]) == best
    assert long_frames.read_bytes() == source
    assert frames.read_bytes() == payload and peer.read_bytes() == other

    image = build("saved", saved_bytes())
    # No fixed array type in this program. Its first conversion alone
    # requires the array instruction profile.
    profile = json.loads(run(exe, "profile", image, "--why"))
    assert profile["arrays"] and profile["reasons"]["arrays"]["operation"] == "array"
    events, (first, second) = audit(exe, image, 51)
    assert first["state"] == second["state"] == "data" and second["heldBytes"] == 0
    expected = int.from_bytes(b"\1" + data[:3] + b"\x80" + data[1:] + data[:3], "big")
    assert events[-1]["value"] == f"성공(성공({expected}))"

    # Space for the chunk and one materialized list, not both lists.
    # The first must be collectible, while the input is still live.
    full = home/"full.bin"
    block = bytes(range(256))*16
    full.write_bytes(block)
    length = "list.length(array.to_list(item))"
    twice = build("twice", with_reader([match("file.read_chunk(r,0,4096)", ERROR, [
        some("v", f"return ok({length}+{length})")])]))
    jobs = [arg for cap in ("4KiB", "24KiB", "48KiB")
            for arg in ("--image", twice, "main", "--read-file", full, "--image-memory", cap)]
    rows = json.loads(run(exe, "run-images", "--slice-instructions", 1, *jobs))["images"]
    assert [row["value"] for row in rows] == [
        "성공(실패(작업중단(자원중단)))", *[f"성공(성공({len(block)*2}))"]*2]

    # break skips the next iteration. Reclaim the abandoned reference only
    # if the failure branch of the second read no longer needs the first chunk.
    for keep in (False, True):
        events, reads = audit(exe, build(f"break-{keep}", after_break(keep)), 51, parks=int(keep))
        assert [r["state"] for r in reads] == (["data", "park", "error"] if keep else ["data", "data"])
        assert reads[-1]["heldBytes"] == (51 if keep else 0)
        if keep:
            assert reads[-1]["code"] == "chunk_budget"
        assert events[-1]["value"] == ("성공(성공(-3))" if keep else "성공(성공(3))")

    stale = build("moved", revoked())
    events, (read,) = audit(fault, stale, 0)
    move, = [e for e in events if e["event"] == "file-move"]
    close, = [e for e in events if e["event"] == "file-close"]
    assert move["reader"] == read["reader"] and move["nextReader"] == close["reader"] != read["reader"]
    assert move["to"] == close["owner"] and read["code"] == "expired"
    assert read["invalidOffset"] == "-1" and read["maximum"] == "0" and "reservedBytes" not in read
    assert events[-1]["value"] == '성공(성공("expired"))'

    image = build("probe", chunk_request(3))
    for budget in (0, 51):  # No retained byte, or one 48-byte header and three bytes.
        events, (read,) = audit(fault, image, budget)
        assert read["code"] == "read_failed" and read["osCode"] == 87 and read["reservedBytes"] == budget
        assert not events[-1]["chunkRefusals"] and events[-1]["chunkPeakBytes"] == budget
        with patch.dict(os.environ, OMNIS_TEST_HANDLE_EOF="1"):
            events, (read,) = audit(fault, image, budget)
            assert read["state"] == "end" and "osCode" not in read and not events[-1]["chunkRefusals"]
            assert events[-1]["value"] == "성공(성공(-10))"
            # End-of-file injection must have no effect on a production build.
            events, (read,) = audit(exe, image, budget)
            if budget:
                assert read["state"] == "data" and read["readSha256"] == sha256(data[:3]).hexdigest()
            else:
                assert read["code"] == "chunk_budget" and events[-1]["chunkRefusals"] == 1

    for offset, expected in [(0, "error"), (len(data), "end")]:
        image = build(expected, reread(offset))
        events, (first, second) = audit(fault, image, 51)
        assert first["state"] == expected and first["ticket"] == second["ticket"]
        assert first["reservedBytes"] == second["reservedBytes"] == events[-1]["chunkPeakBytes"] == 51
        assert second["heldBytes"] == 0 and second["readSha256"] == sha256(data[1:]).hexdigest()
        assert events[-1]["value"] == "성공(성공(3))"
        # Check immediate release before a later allocation can trigger collection.
        rows = run(fault, "trace-tasks", image, "main", "--read-file", raw, "--chunk-bytes", 51)
        chunks = [e for e in map(json.loads, rows.splitlines()) if e["event"] == "file-read-chunk"]
        assert [(e["state"], e["poolBytes"], e["bytes"]) for e in chunks] == [(expected, 0, 0), ("data", 51, 3)]
    # The first reader opens on dispatch 20. A fault before it opens
    # leaves the injected close failure for the peer. At 20, only the
    # interrupted program may consume it. At 32 the lease has already
    # failed to close, but its task result cannot reach the caller.
    source = ROOT/"examples/files/첫바이트.omni"
    first = build("first", source.read_text(encoding="utf8"))
    package = home/"first.ons"
    run(exe, "pack", package, source)
    summary, report = home/"summary.obc", home/"images.json"
    run(exe, "build", "--inputs", ROOT/"실행진단.omapp", summary)
    read_report = [exe, "fold-file", summary, "진단준비", "JSON::선별조각", "진단완료", "--read-file", report]
    job = ["--image", first, "주함수", "--read-file", raw]
    success = "성공(성공(있음(65)))"
    stopped = "성공(실패(작업중단(하위작업실패)))"
    # Reject a real handle after opening it. Even the rejected grant must
    # be closed once, along with every earlier one, before any dispatch.
    batch = ["run-images", "--slice-instructions", "1", *job, *job]
    for count, args in ((1, ["run", *job[1:]]), (2, batch)):
        with patch.dict(os.environ, OMNIS_TEST_REJECT_GRANT=str(count)):
            p = subprocess.run([fault, *args], capture_output=True, timeout=30)
        assert p.returncode == 2 and not p.stdout, p
        error, *closed = p.stderr.splitlines()
        assert b"E_FILE_GRANT:" in error and sorted(closed) == [
            f"closed grant {i+1}".encode() for i in range(count)], p
    # New-file checks apply before even the temporary build. An NTFS
    # alternate stream could otherwise create an empty base file on failure.
    path = home/"copy.obc"
    lines = ROOT/"src/stream/줄표시.omni"
    existing = set(home.iterdir())
    for suffix in (".", " ", ":extra"):
        run(exe, "build", lines, str(path)+suffix, error="E_IO")
        assert set(home.iterdir()) == existing
    run(exe, "build", lines, path)
    data_path, copy = home/"lines.txt", home/"lines.out"
    data_path.write_bytes(b"A\nB\r\n")
    stream = [path, "준비", "줄표시", "완료", "--read-file", data_path]
    ticket = json.loads(run(exe, "plan-stream", *stream))["ticket"]
    save = [*stream, "--out", copy, "--expect", ticket]
    # Keep the original locked until the rename. If closing that grant
    # then fails, the complete output must remain available for recovery.
    with patch.dict(os.environ, OMNIS_TEST_FAIL_GRANT_CLOSE="1"):
        run(fault, "save-stream", *save, error="E_FILE_GRANT_CLOSE")
    assert copy.read_bytes() == b"LF\nCRLF\n" and data_path.read_bytes() == b"A\nB\r\n"
    run(exe, "verify-stream", *save)
    run(exe, "save-stream", *save, error="E_STREAM_EXISTS")
    assert not list(home.glob(".omnis-*"))

    # The reader closes normally. Only the host's original handle fails.
    # A single run must not publish a result. The batch reports the failed
    # grant against its own image and leaves the other image unaffected.
    with patch.dict(os.environ, OMNIS_TEST_FAIL_GRANT_CLOSE="1"):
        assert run(exe, "run", *job[1:]) == success
        for command, program in (("run", source), ("run", package), ("run", first), ("trace-tasks", first)):
            p = subprocess.run([fault, command, program, *job[2:]], capture_output=True, timeout=30)
            assert p.returncode == 2 and p.stderr.count(b"E_FILE_GRANT_CLOSE") == 1 and b"Win32 5)" in p.stderr, p
            if command == "run":
                assert not p.stdout, p
            else:
                events = [json.loads(line)["event"] for line in p.stdout.splitlines()]
                assert events and "result" not in events, p
        parallel = [*batch[:3], "--workers", "2", *([*job, "--image-memory", "256KiB"] * 2)]
        for command in (batch, parallel):
            p = subprocess.run([fault, *command], capture_output=True, timeout=30)
            assert p.returncode == 1 and not p.stderr, p
            left, right = json.loads(p.stdout)["images"]
            assert left["value"] == right["value"] == success
            assert left["fileCleanup"] == {"leaseError": 0, "grantError": 5} and "fileCleanup" not in right
    assert raw.read_bytes() == data
    # While the reader retains its result, a second OS thread collects the
    # suspended program. It still needs the input list and its own fault site.
    items = list(range(1, 102))
    body = ["var total type:integer value:0", "loop mode:each items:xs name:x\n@-1 set target:total value:total+x",
            "return total%n"]
    other = fn(1, "other", [("xs", "list<integer>"), ("n", "integer")], "integer", body)
    worker = build("worker", pin(other, "worker", 0, True))
    for n in (13, 0):
        cmd = [fault, "run-images", "--slice-instructions", "20", *job, "--image-memory", "128KiB",
               "--image", worker, "other", "--arg", str(items), "--arg", str(n), "--image-memory", "128KiB"]
        for overlap in (False, True):
            with patch.dict(os.environ, OMNIS_TEST_HANDLE_EOF="1", OMNIS_TEST_WORKER_GC="1" if overlap else ""):
                p = subprocess.run(cmd, capture_output=True, timeout=30)
            assert p.returncode == int(n == 0) and not p.stderr, p
            left, right = json.loads(p.stdout)["images"]
            assert left["value"] == "성공(성공(없음))"
            if n:
                assert right["value"] == str(sum(items) % n)
            else:
                assert (right["code"], right["file"], right["path"], right["id"]) == (
                    "E_ZERO_DIVIDE", "worker.omni", "1-6", fixed_id("worker/0/1-6"))
            if not overlap:
                control = left, right
            else:
                assert left == control[0] and right == dict(control[1], collections=control[1]["collections"] + 1)
        # Both OS workers must enter before either is allowed to continue.
        with patch.dict(os.environ, OMNIS_TEST_HANDLE_EOF="1", OMNIS_TEST_WORKER_PAIR="1"):
            p = subprocess.run([*cmd[:4], "--workers", "2", *cmd[4:]], capture_output=True, timeout=30)
        assert p.returncode == int(n == 0) and not p.stderr, p
        assert json.loads(p.stdout)["images"] == list(control)
    # Refuse the second CreateThread. The waiting worker may not begin,
    # and the host must finish joining it before reporting the refusal.
    with patch.dict(os.environ, OMNIS_TEST_PARTIAL_START="1"):
        p = subprocess.run([fault, "--memory-stats", *cmd[1:4], "--workers", "3", *cmd[4:],
                            *job, "--image-memory", "128KiB"],
                           capture_output=True, timeout=30)
    assert p.returncode == 3 and not p.stdout and b"E_RESOURCE" in p.stderr and b"--workers" in p.stderr, p
    stats = json.loads(p.stderr.splitlines()[-1])
    assert stats["runsStarted"] == stats["runPeakBytes"] == 0
    budget_job = ["--image", worker, "other", "--arg", str(items), "--arg", "13", "--image-memory", "64KiB"]
    # The same two peaks must count once each only while they overlap.
    for workers, peak in ((1, 192), (2, 256)):
        with patch.dict(os.environ, OMNIS_TEST_WORKER_PEAK="1"):
            if workers == 2:
                os.environ["OMNIS_TEST_WORKER_PAIR"] = "1"
            p = subprocess.run([fault, "--memory-stats", "--run-memory", "256KiB", "run-images",
                                "--slice-instructions", "100000", "--workers", str(workers),
                                *budget_job[:-1], "192KiB", *budget_job], capture_output=True, timeout=30)
        assert p.returncode == 0 and json.loads(p.stderr)["runPeakBytes"] == peak * 1024, p
        rows = json.loads(p.stdout)["images"]
        assert [r["memoryPeakBytes"] for r in rows] == [192 * 1024, 64 * 1024]
        assert all(r["value"] == str(sum(items) % 13) for r in rows)
    # The second program pauses within calloc/realloc. A separate worker
    # tries to spend the same shared bytes for the still-live first one.
    with patch.dict(os.environ, OMNIS_TEST_RESERVATION="1"):
        for q in (1, 20):
            p = subprocess.run([fault, "--memory-stats", "--run-memory", "32KiB", "run-images",
                                "--slice-instructions", str(q), *budget_job, *budget_job],
                               capture_output=True, timeout=30)
            assert p.returncode == 0 and json.loads(p.stderr)["runPeakBytes"] == 32768, p
            left, right = json.loads(p.stdout)["images"]
            assert left["value"] == right["value"] == str(sum(items) % 13)
            assert left["memoryPeakBytes"] > right["memoryPeakBytes"] > 16384
    # Only the fault runner adds 16 KiB to the first suspended reader
    # while the second rolls back a failed lease. Both readers must finish.
    with patch.dict(os.environ, OMNIS_TEST_PEER_ALLOCATION="1"):
        for slice_size in (1, 20):
            cmd = ["run-images", "--slice-instructions", str(slice_size),
                   *job, "--image-memory", "32KiB", *job, "--image-memory", "4KiB"]
            normal, peer = json.loads(run(exe, *cmd))["images"]
            assert normal["value"] == peer["value"] == success
            left, right = json.loads(run(fault, *cmd))["images"]
            assert left["value"] == success and left["instructions"] == normal["instructions"]
            assert right["value"] == "성공(실패(실행실패(읽기열기실패(Win32 4))))"
            # Both own a closer at the instant of refusal. Only the first
            # also owns the additional buffer and its 48-byte header.
            assert normal["memoryPeakBytes"] < 16384
            assert right["memoryPeakBytes"] + 16384 + 48 <= left["memoryPeakBytes"] <= 32768
            assert right["memoryPeakBytes"] <= 4096 and all("fileCleanup" not in r for r in (left, right))
    # A peer exhausts the shared budget just before/after the suspended
    # reader opens its lease. Even fatal host exit must close it once.
    size = build("count", fn(1, "count", [("xs", "list<integer>")], "integer", ["return list.length(xs)"]))
    peer_job = ["--image", size, "count", "--arg", str([1]*1000)]
    with patch.dict(os.environ, OMNIS_TEST_FAIL_LEASE_CLOSE="1"):
        for slice_size in (19, 20):
            for tool in (exe, fault):
                p = subprocess.run([tool, "--run-memory", "32KiB", "run-images", "--slice-instructions",
                                    str(slice_size), *job, *peer_job], capture_output=True, timeout=30)
                assert p.returncode == 3 and not p.stdout and b"count.obc:1 [-] E_RESOURCE" in p.stderr, p
                expected = int(tool == fault and slice_size == 20)
                assert p.stderr.count(b"E_FILE_CLOSE (Win32 31)") == expected, p
        # Stop a worker before acquisition, with a live lease, and after
        # a failed close. No partial result or premature host cleanup.
        with patch.dict(os.environ, OMNIS_TEST_WORKER_STOP="1"):
            for q in (19, 20, 32):
                p = subprocess.run([fault, "--run-memory", "32KiB", "run-images", "--slice-instructions",
                                    str(q), *job, *peer_job], capture_output=True, timeout=30)
                assert p.returncode == 3 and not p.stdout, p
                lines = p.stderr.splitlines()
                assert b"count.obc:1 [-] E_RESOURCE" in lines[0], p
                assert lines[1] == f"joined worker, live leases={int(q == 20)}".encode(), p
                assert lines[2:] == ([b"E_FILE_CLOSE (Win32 31)"] if q != 19 else []), p
        # Both a stopped and a completed reader already revoked their
        # grants. A fatal exit suppresses the report, not the close error.
        for limit in (32, 33):
            p = subprocess.run([fault, "--run-memory", "32KiB", "run-images", "--slice-instructions",
                                "33", *job, "--limit", str(limit), *peer_job], capture_output=True, timeout=30)
            assert p.returncode == 3 and not p.stdout and b"count.obc:1 [-] E_RESOURCE" in p.stderr, p
            assert p.stderr.splitlines()[1:] == [b"E_FILE_CLOSE (Win32 31)"], p
        for limit in (19, 20, 32, 33):
            cmd = ["run-images", "--slice-instructions", "1", *job, "--limit", str(limit), *job]
            for tool in (exe, fault):
                p = subprocess.run([tool, *cmd], capture_output=True, timeout=30)
                assert p.returncode == int(limit < 33) and not p.stderr, p
                left, right = json.loads(p.stdout)["images"]
                assert left["instructions"] == limit and right["instructions"] == 33
                assert right["value"] == (stopped if tool == fault and limit == 19 else success)
                assert "fileCleanup" not in right
                if tool == fault and limit in (20, 32):
                    assert left["fileCleanup"] == {"leaseError": 31, "grantError": 0}
                else:
                    assert "fileCleanup" not in left
                if limit < 33:
                    site = "2-4" if limit == 32 else "1-3"
                    assert (left["code"], left["file"], left["path"]) == ("E_RESOURCE", "first.omni", site)
                else:
                    assert left["value"] == (stopped if tool == fault else success)
                if tool == fault and limit in (32, 33):
                    report.write_bytes(p.stdout)
                    notes = json.loads(run(*read_report, "--require-ok"))["root"]["payload"]["list"]
                    if limit == 33:  # A returned task failure is not a host fault.
                        assert not notes
                    else:
                        note, = (entry["fields"] for entry in notes)
                        location = note["위치"]["payload"]["fields"]
                        cleanup = note["정리"]["payload"]["fields"]
                        assert note["순번"]["value"] == "1" and location["식별"]["tag"] == "none"
                        assert (location["문장"]["value"], location["사유"]["value"]) == ("2-4", "E_RESOURCE")
                        assert (cleanup["읽기"]["value"], cleanup["허가"]["value"]) == ("31", "0")
    report.write_bytes(b'{"format":"omnis-image-runs/1","images":[{"index":1,"status":"unknown"}]}')
    problem = json.loads(run(*read_report))["root"]
    assert problem["tag"] == "err" and problem["payload"]["fields"]["이유"]["value"] == "E_STATUS"
    # A child running out of image memory keeps the typed stop result.
    # Closing its lease consumes the one injected failure before the peer.
    busy = build("busy", with_reader([
        "var xs type:list<integer> value:[]",
        "loop mode:times count:4096\n@-1 set target:xs value:list.append(xs,1)",
        "return ok(list.length(xs))"]))
    cmd = ["run-images", "--slice-instructions", 16000000, "--image", busy, "main",
           "--read-file", raw, "--image-memory"]
    with patch.dict(os.environ, OMNIS_TEST_FAIL_LEASE_CLOSE="1"):
        for tool in (exe, fault):
            for cap in ("4KiB", "128KiB"):
                left, right = json.loads(run(tool, *cmd, cap, *job))["images"]
                expected = stopped if tool == fault else "성공(성공(4096))"
                assert left["value"] == ("성공(실패(작업중단(자원중단)))" if cap == "4KiB" else expected)
                assert right["value"] == success and "fileCleanup" not in right
    assert raw.read_bytes() == data
    print("읽기 경계 · 조각 순회와 중단 후 수명, 만료·예산·운영체제 실패, 두 파일 끝 경로와 51바이트 회수 후 재사용 확인")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--fault-exe", type=Path, required=True)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        check(args.exe.resolve(strict=True), args.fault_exe.resolve(strict=True), Path(tmp))
