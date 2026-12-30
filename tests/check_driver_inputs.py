"""Check the providers a real device or host driver supplies by position."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from check_common_semantics import DISK, FILE, ICOUNT, TARGET, TRACE, device, guest, ok, options, pack, pack_disk
from check_entry_contract import inspect as contract
from check_fold_refactor import reject
from check_linked_inputs import package
from check_refactor import ROOT, Suite, digest, named, read, refactor, run
from check_rows_refactor import CALLS, PROGRAM
from check_target import inspect
from check_virt_file import ERROR, some, with_reader
from check_virt_output import B, IO, ICOUNT as CABLE, boot, copy_bytes, split
from test_channels import fn, match
from test_fold_file import GENERIC, SIMPLE


def driver(exe, path, command, entries, *args, error=None):
    before = set(path.parent.iterdir())
    p = subprocess.run([exe, "check-driver", path, command, *entries, *args, "--json"],
                       capture_output=True, timeout=45, cwd=path.parent)
    assert set(path.parent.iterdir()) == before
    assert not p.stderr and p.returncode == (2 if error else 0), (command, p)
    info = json.loads(p.stdout)
    assert info["format"] == "omnis-driver-contract/1" and info["driver"] == command
    assert info["accepted"] is (not error) and info["executed"] is info["dataOpened"] is False
    if error:
        assert (info["phase"], info["error"]["code"]) == error and "entries" not in info, info
        return
    assert info["programSha256"] == digest(path) and info["phase"] == "ready"
    roots = info["entries"]
    direct = entries[:1] == ["--result"]
    table = entries[:1] in (["--csv"], ["--tsv"])
    assert [r["role"] for r in roots] == (["result"] if direct else ["start", "step", "finish"])
    assert [r["name"] for r in roots] == (entries[1:] if direct or table else entries)
    if table:
        assert info["streamRows"] == entries[0][2:] and "chunkBytes" not in info
    for r in roots:
        assert [s["slot"] for s in r["inputs"]] == list(range(len(r["inputs"])))
        if path.suffix == ".obc":
            assert all("name" not in s and "id" not in s for s in r["inputs"])
    return info


def providers(row):
    return [[s["provider"] for s in r["inputs"]] for r in row["entries"]]


def built(exe, path):
    image = path.with_suffix(".obc")
    run(exe, "build", path, image)
    return image


def cable(suite, qemu):
    # main passes two named arguments and keeps working if the declaration
    # is reversed. The UART supplies those same two arguments by position.
    exe, home = suite.exe, suite.home
    code = copy_bytes(1) + fn(2, "main", [], B, [
        "const a value:propagate(channel.open<unsigned<8>>())",
        "const b value:propagate(channel.open<unsigned<8>>())",
        "const p value:propagate(channel.arm(a))",
        "const q value:propagate(channel.arm(b))",
        "const written value:propagate(channel.send(channel.sender(a),unsigned<8>.of(37)))",
        "const copied value:propagate(exchange(input0:a,output0:channel.sender(b)))",
        "const got value:propagate(channel.receive(b))", "return ok(got=unsigned<8>.of(37))"])
    src = package(suite, code, "serial")
    original = digest(src)
    uid = named(read(src), "exchange")["id"]
    expect = {"mode": "--uart-io", "providers": ["uart-receive", "uart-send"]}
    for path in (src.with_suffix(".omni"), src, built(exe, src)):
        row = contract(exe, path, "--id", uid)
        assert row["protectPosition"] and row["deviceBindings"] == [expect]
        assert row["requiresLiveInput"] and row["status"] == "runtime-required"
        assert run(exe, "run", path, "main") == "성공(참)"
    assert "--uart-io" in run(exe, "entry-contract", src, "exchange")
    flipped = code.splitlines()
    flipped[1], flipped[2] = "1-1 "+flipped[2][4:], "1-2 "+flipped[1][4:]
    wrong = package(suite, "\n".join(flipped)+"\n", "flipped")
    assert run(exe, "run", wrong, "main") == "성공(참)"
    assert inspect(exe, wrong, TARGET, "--task", "main")["buildable"]
    assert inspect(exe, wrong, TARGET, *IO, error="E_VIRT_UART")["error"]["hint"]
    assert contract(exe, wrong, "exchange")["deviceBindings"] == []
    order = ["--order", "output0", "input0", "--task-case", "main"]
    for flag in ([], ["--require-virt"]):
        suite.edit("blocked"+str(len(flag)), src, "reorder", "exchange", *order, *flag, error="E_ENTRY")
    command = [src, "signature", "exchange", "relay0", *order, "--require-virt"]
    dest, report = suite.edit("wrapped", *command)
    assert not report["change"]["canReorder"] and digest(src) == original
    check, = report["change"]["deviceChecks"]
    assert check["binding"] == expect and not check["guestExecuted"]
    for phase, path in (("before", src), ("after", dest/src.name)):
        assert named(read(path), "exchange")["id"] == uid
        assert run(exe, "run", path, "main") == "성공(참)"
        image = home/f"{phase}.elf"
        run(exe, "build", path, image, TARGET, *IO)
        assert check[phase] == {"sha256": digest(image), "bytes": image.stat().st_size}
        entry, = inspect(exe, path, TARGET, *IO)["deviceEntries"]
        assert entry == dict(name="exchange", functionId=uid, slot=1, binding=expect)
        if qemu:
            for n in (0, 37, 255):
                data = bytes([n])
                assert boot(qemu, image, data, 0, options=CABLE, max_output=257) == data

    class Wrong(refactor.Project):
        def run(self, *cmd):
            raw = super().run(*cmd)
            if cmd[0] == "check-target":
                info = json.loads(raw)
                info["deviceEntries"][0]["functionId"] = named(read(src), "main")["id"]
                return json.dumps(info).encode()
            return raw
    reject(suite, Wrong, command, "E_SCOPE")

    # A declaration compatible with the cable can still have an unsupported body.
    blocked = package(suite, copy_bytes(1, ["const n type:integer value:9223372036854775808"]), "huge")
    assert contract(exe, blocked, "exchange")["deviceBindings"] == [expect]
    inspect(exe, blocked, TARGET, *IO, error="E_RV_RANGE")
    pair = package(suite, split(1), "two")
    entries = inspect(exe, pair, TARGET, "--uart-out", "publish", "--uart-in", "collect")["deviceEntries"]
    assert [(e["slot"], e["binding"]["providers"]) for e in entries] == [(1, ["uart-send"]), (2, ["uart-receive"])]
    block = package(suite, fn(1, "sample0", [("b", "unsigned<8>"), ("prev", "unsigned<8>")],
                              "unsigned<8>", ["return b"]), "block")
    row = contract(exe, block, "sample0")
    entry, = inspect(exe, block, TARGET, "sample0", "--uart-block", "2")["deviceEntries"]
    assert row["deviceBindings"] == [entry["binding"]] == [{"mode": "--uart-block", "providers": ["byte", "previous-byte"]}]


def files(suite, qemu):
    exe, home = suite.exe, suite.home
    # The 769 bytes arrive in two 512-byte-bounded calls on the host and
    # one read on the device. Only the accumulated byte count must agree.
    code = SIMPLE.replace("result<text,text>", "result<integer,text>").replace('ok("done")', "ok(prev)")
    take = some("v", "return done(prev:propagate(add(prev:start(),part:c)))", "c", none="return done(prev:start())")
    body = with_reader([match("file.read_chunk(r,0)", ERROR, [take])])
    code += re.sub("^2", "4", body, flags=re.M)
    src = package(suite, code, "cross")
    raw, memory, disk = (home/name for name in ("input.bin", "memory.bin", "disk.raw"))
    raw.write_bytes(bytes(range(256))*3 + b"\xff")
    for path in (src.with_suffix(".omni"), src, built(exe, src)):
        info = driver(exe, path, "fold-file", GENERIC)
        assert providers(info) == [[], ["state", "chunk"], ["state"]] and info["chunkBytes"] == 512
        if path == src:
            assert info["revision"] == read(src)["revision"]
        assert contract(exe, path, "add")["deviceBindings"] == []
        result = json.loads(run(exe, "fold-file", path, *GENERIC, "--read-file", raw))
        assert result["chunks"] == 2 and result["root"]["payload"]["value"] == "769"
        assert run(exe, "run", path, "main", "--read-file", raw) == "성공(성공(769))"
        driver(exe, path, "fold-file", ["start", "done", "add"], error=("signature", "E_FOLD_TYPE"))
        run(exe, "fold-file", path, "start", "done", "add", "--read-file", home/"missing", error="E_FOLD_TYPE")
    assert pack(raw, memory) == pack_disk(raw, disk) == 769
    main = contract(exe, src, "main")
    for mode, key, opts in ((FILE, "file", options(memory)), (DISK, "disk", (*ICOUNT, *device(disk.name)))):
        binding = dict(mode=mode, providers=[key])
        assert binding in main["deviceBindings"]
        wrong = inspect(exe, src, TARGET, mode, "add", error="E_VIRT_FILE")
        assert wrong["error"]["hint"] and wrong["error"]["id"] == named(read(src), "add")["id"]
        flags = [TARGET, mode, "main", TRACE]
        report = inspect(exe, src, *flags)
        assert report["deviceEntries"][0]["binding"] == binding
        image = home/f"{key}.elf"
        run(exe, "build", src, image, *flags)
        assert report["sha256"] == digest(image)
        if qemu:
            assert guest(qemu, image, opts)[0] == ok(8, 769)
    driver(exe, src, "fold-file", GENERIC, "--read-file", raw, error=("arguments", "E_ARGUMENT"))
    driver(exe, src, "fold-file", ["main", "add", "done"], error=("selection", "E_ENTRY"))

    # Opening a channel inside the reducer is an effect even with a valid signature.
    impure = SIMPLE.replace("2-4 return", "2-4 const rx value:channel.open<boolean>()\n"
                            "2-5 match value:rx\n2-5-1 case pattern:err(why)\n2-5-1-1 return err(\"bad\")\n"
                            "2-5-2 case pattern:ok(handle)\n2-5-2-1 return")
    src = package(suite, impure, "impure")
    driver(exe, src, "fold-file", GENERIC, error=("effects", "E_FOLD_EFFECT"))
    run(exe, "fold-file", src, *GENERIC, "--read-file", home/"missing", error="E_FOLD_EFFECT")


def byte_inputs(suite):
    exe, home = suite.exe, suite.home
    raw = home/"input.bin"
    raw.write_bytes(bytes(range(256))*2 + b"x")
    start = fn(1, "start", [("x", "integer"), ("y", "integer"), ("s", "list<text>")], "list<text>",
               ["조건 값:x=3 그리고 y=7\n@-1 참일때\n@-1-1 반환 s\n@-2 거짓일때", "return []"])
    src = package(suite, start + fn(2, "add", [("s", "list<text>"), ("part", "file.chunk")],
                  "result<list<text>,text>", ["return ok(s)"]) +
                  fn(3, "done", [("s", "list<text>")], "result<list<text>,text>", ["return ok(s)"]), "typed")
    args = ["--arg", "3", "--arg", "7", "--arg", '["한글 ok","2"]']
    for path in (src.with_suffix(".omni"), src, built(exe, src)):
        info = driver(exe, path, "fold-file", GENERIC, *args)
        assert providers(info) == [["argument"]*3, ["state", "chunk"], ["state"]]
        cmd = [exe, "fold-file", path, *GENERIC, "--read-file"]
        result = json.loads(run(*cmd, raw, *args, "--require-ok"))
        assert result["chunks"] == 2 and result["root"]["tag"] == "ok"
        assert [el["value"] for el in result["root"]["payload"]["list"]] == ["한글 ok", "2"]
        for values, phase, code in ((args[:-2], "selection", "E_ENTRY"), (args + args, "selection", "E_ENTRY"),
                                    (args[:-1]+["false"], "arguments", "E_TYPE"),
                                    (args[:-1]+["start()"], "arguments", "E_ENTRY_DATA"),
                                    (["--arg", "1"]*17, "arguments", "E_ARGUMENT")):
            driver(exe, path, "fold-file", GENERIC, *values, error=(phase, code))
            run(*cmd, home/"missing", *values, error=code)
    image = src.with_suffix(".obc")
    for flags in ([], ["--unbox-inputs"]):
        report = json.loads(run(exe, "fold-file", image, *GENERIC, "--read-file", raw,
                                "--usage", *args, "--gc-growth-bytes", 1, *flags))
        assert report.pop("usage")["collections"] > 1 and report == result

    last = fn(1, "start", [(f"p{i}", "integer") for i in range(16)], "integer", ["return p0*100+p15"])
    image = built(exe, package(suite, last + SIMPLE[SIMPLE.index("2 function add"):].replace(
        "result<text,text>", "result<integer,text>").replace('ok("done")', "ok(prev)"), "sixteen"))
    args = [part for n in range(1, 17) for part in ("--arg", str(n))]
    assert providers(driver(exe, image, "fold-file", GENERIC, *args))[0] == ["argument"]*16
    report = json.loads(run(exe, "fold-file", image, *GENERIC, "--read-file", raw, *args))
    assert int(report["root"]["payload"]["value"]) == 116 + 513


def other_drivers(suite):
    exe, home = suite.exe, suite.home
    # With inputs 513 and 0 bytes the driver delivers (1, false), (1, true),
    # (2, true). File numbers start at 1 and empty files have a final chunk.
    code = fn(1, "start", [], "integer", ["return 0"])
    code += fn(2, "add", [("s", "integer"), ("part", "file.chunk"), ("which", "integer"), ("last0", "boolean")],
               "result<integer,text>", [
                   "조건 값:last0\n@-1 참일때\n@-1-1 return ok(s*10+which+5)\n@-2 거짓일때",
                   "return ok(s*10+which)"])
    code += fn(3, "done", [("s", "integer")], "result<text,text>", [
        '조건 값:(s=167)\n@-1 참일때\n@-1-1 return ok("done")\n@-2 거짓일때',
        'return err("slots")'])
    src = package(suite, code, "many")
    driver(exe, src, "fold-files", GENERIC, error=("program", "E_ARGUMENT"))
    image = built(exe, src)
    info = driver(exe, image, "fold-files", GENERIC)
    assert providers(info) == [[], ["state", "chunk", "file-number", "last"], ["state"]]
    first, empty, out = (home/n for n in ("513.bin", "empty.bin", "out.txt"))
    first.write_bytes(bytes(513))
    empty.write_bytes(b"")
    result = json.loads(run(exe, "fold-files", image, *GENERIC, "--read-file", first, "--read-file", empty,
                            "--write-text", out))
    assert out.read_bytes() == b"done" and result["chunks"] == 3
    driver(exe, image, "fold-file", GENERIC, error=("signature", "E_FOLD_TYPE"))

    rows = built(exe, package(suite, PROGRAM, "rows"))
    table = home/"table.csv"
    table.write_bytes("이름,가격\nx,A\n".encode())
    row = driver(exe, rows, "fold-rows", CALLS, "--arg", "2")
    assert providers(row) == [["header", "argument"], ["state", "row"], ["state"]]
    assert "chunkBytes" not in row
    live = [exe, "fold-rows", rows, *CALLS, "--read-file", table]
    # Valid calls can still fail on a bad header. Preflight never reads it.
    bad = json.loads(run(*live, "--arg", "2"))
    assert bad["phase"] == "start" and bad["root"]["tag"] == "err"
    table.write_bytes("가격,이름\nA,x\n".encode())
    assert json.loads(run(*live, "--arg", "2"))["root"]["payload"]["value"] == "3"
    for args, phase, err in (([], "signature", "E_FOLD_TYPE"), (["--arg", "false"], "arguments", "E_TYPE"),
                             (["--arg", "1+1"], "arguments", "E_ENTRY_DATA")):
        driver(exe, rows, "fold-rows", CALLS, *args, error=(phase, err))
        run(*live, *args, error=err)

    stream = home/"lines.obc"
    run(exe, "build", ROOT/"src/stream/줄표시.omni", stream)
    args = ["준비", "줄표시", "완료"]
    output = home/"processed.txt"
    tail = []
    for action in ("plan", "save", "verify"):
        name = action+"-stream"
        info = driver(exe, stream, name, args)
        assert providers(info) == [[], ["state", "chunk", "last"], ["state"]]
        result = json.loads(run(exe, name, stream, *args, "--read-file", table, *tail))
        assert result["action"] == action and result["plan"]["imageSha256"] == digest(stream)
        if not tail:
            tail = ["--out", output, "--expect", result["ticket"]]
        assert output.exists() == (action != "plan")
    driver(exe, stream, "plan-stream", args, "--arg", "1", error=("signature", "E_STREAM_TYPE"))
    run(exe, "plan-stream", stream, *args, "--read-file", table, "--arg", "1", error="E_STREAM_TYPE")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--qemu", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        suite = Suite(Path(folder), args.exe.resolve())
        cable(suite, args.qemu)
        files(suite, args.qemu)
        byte_inputs(suite)
        other_drivers(suite)
        print("기기와 파일 처리 입력 · 위치로 받은 입력 보호, 잘못된 입구 차단, 파일·표·변환 대조,",
              "QEMU 직렬 6건과 파일 2건" if args.qemu else "기기 실행 미검증")
