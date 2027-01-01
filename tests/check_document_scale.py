"""Document growth across source, stored revisions, linking and code generation."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from check_common_semantics import ICOUNT, TARGET, TRACE, guest, ok
from check_refactor import digest, nodes, read, run
from check_target import inspect
from source_fixture import fixed_id, pin
from test_channels import fn


def count_program(total, result="return x"):
    # Every statement is reachable. Repeated assignments keep the number of
    # locals fixed while exercising the origin of each generated instruction.
    return fn(1, "main", [], "integer",
              ["var x type:integer value:0"] + ["set target:x value:x + 1"] * (total-4) + [result])


def low_budget(exe, source, image, *args):
    before = digest(source)
    existing = digest(image) if image.exists() else None
    failed = subprocess.run([exe, "--build-memory", "4MiB", "--memory-stats", "build", source, image, *args],
                            capture_output=True, timeout=120)
    assert failed.returncode == 3 and b"E_RESOURCE" in failed.stderr and not failed.stdout, failed
    memory = json.loads(failed.stderr.decode().splitlines()[-1])
    assert memory["buildPeakBytes"] <= memory["buildLimitBytes"] == 4 << 20
    assert memory["runsStarted"] == 0 and digest(source) == before
    assert (digest(image) if image.exists() else None) == existing


def edit_crossing(exe, folder):
    raw, base, piece, changed, restored, image = [folder / n for n in
        ("count.omni", "old.ons", "seven.omni", "added.ons", "removed.ons", "count.obc")]
    raw.write_bytes(pin(count_program(4096), "crossing", 0, True).encode())
    run(exe, "pack", base, raw)
    doc = read(base)
    before = digest(base)
    old = nodes(doc)
    end, = [k for k, v in old.items() if v["kind"] == "return"]
    piece.write_bytes(b"1 set target:x value:x + 7\n")
    run(exe, "edit", base, doc["revision"], changed, "insert", piece, "before", end)
    new = read(changed)
    assert new["packageId"] == doc["packageId"] and new["revision"] != doc["revision"]
    current = nodes(new)
    assert len(old) == 4096 and old.keys() < current.keys()
    extra, = current.keys() - old.keys()
    assert all(current[k] == row for k, row in old.items() if row["kind"] != "function")
    run(exe, "edit", changed, doc["revision"], restored, "remove", extra, error="E_REVISION")
    assert not restored.exists()
    run(exe, "edit", changed, new["revision"], restored, "remove", extra)
    # A removal preserves the surviving position keys, including the gap
    # before return. Compare stable identities, references and sequence.
    recovered = read(restored)
    assert digest(base) == before and recovered["packageId"] == doc["packageId"]
    assert recovered["roots"] == doc["roots"] and recovered["extensions"] == doc["extensions"]
    root, = doc["roots"]
    repaired = nodes(recovered)
    assert repaired.keys() == old.keys()
    assert all(repaired[k] == v for k, v in old.items() if k != root)
    assert repaired[root]["attributes"] == old[root]["attributes"]
    assert [c["id"] for c in repaired[root]["children"]] == [c["id"] for c in old[root]["children"]]
    assert repaired[root]["children"][-1] == {"id": end, "positionKey": "4096"}
    assert run(exe, "run", changed) == "4099"
    revisions = run(exe, "run-revisions", "main", base, changed, changed, restored)
    rows = [json.loads(s) for s in revisions.splitlines() if s.strip()]
    assert [r["value"] for r in rows] == ["4092", "4099", "4099", "4092"]
    assert [r["reused"] for r in rows] == [0, 0, 1, 0]
    assert [r["lowered"] for r in rows] == [1, 1, 0, 1]

    low_budget(exe, changed, image)
    built = json.loads(run(exe, "build", changed, image, "--stats"))
    assert built["keptLocations"] == built["statementChecks"] == 4097
    low_budget(exe, changed, image)
    assert run(exe, "run", image) == "4099"
    selected = json.loads(run(exe, "impact", changed, new["revision"], end, "--summary"))
    assert selected["selected"]["id"] == end and selected["selected"]["kind"] == "return"
    examples = folder / "inputs.json"
    run(exe, "pin-examples", changed, new["revision"], examples, "--case", "main")
    result = json.loads(run(exe, "trace-examples", changed, new["revision"], examples, digest(examples)))
    sites = result["trace"]["statements"]
    assert sites[-1]["id"] == end and sites[-1]["path"] == selected["selected"]["path"] == "1-4096"
    assert len({s["id"] for s in sites}) == 4095 and extra in {s["id"] for s in sites}

    # Duplicate a UUID across the old boundary. Do not publish a partial image.
    duplicate = folder / "duplicate.omni"
    text = pin(count_program(4097), "duplicate", 0, True)
    text = text.replace(fixed_id("duplicate/0/1-4096"), fixed_id("duplicate/0/1-2"))
    duplicate.write_bytes(text.encode())
    refused = folder / "duplicate.obc"
    run(exe, "build", duplicate, refused, error="E_ID")
    assert not refused.exists()
    print("문장 확장 · 4,096→4,097 삽입·제거, 고정 ID와 실행 이력, 이전 판본, 예산 초과와 복구 확인")


def linked(exe, folder):
    # Canonical roots follow stable IDs. Place the unused private helper
    # first so pruning moves the public helper across the window boundary.
    module = folder / "lib.omni"
    library = folder / "lib.ons"
    lock = folder / "app.lock"
    body = ("1 function dead module:Lib\n1-1 output integer\n1-2 return 110\n"
            "2-2 return 7\n2 function live module:Lib visibility:public\n2-1 output integer\n")
    module.write_bytes(pin(body, "library-B", 0, True).encode())
    run(exe, "pack", library, module)
    saved = read(library)
    assert nodes(saved)[saved["roots"][0]]["attributes"]["name"] == "dead"
    run(exe, "lock", lock, library, "Lib", "Lib")
    app = folder / "app.omni"
    app.write_bytes(count_program(4094, "return x + Lib::live()").encode())
    image = folder / "app.obc"
    args = ["--lock", lock, "--library", library]
    originals = digest(library), digest(lock)
    low_budget(exe, app, image, *args)
    report = json.loads(run(exe, "check-target", app, *args, "--json"))
    stats = json.loads(run(exe, "build", app, image, *args, "--stats"))
    assert report["sha256"] == digest(image)
    assert stats["keptLocations"] == 4097 and stats["omittedLocations"] == 3
    assert stats["movedLocations"] == 3 and stats["keptFunctions"] == 2
    assert stats["statementChecks"] == 4106 and stats["functionChecks"] == 5
    assert stats["bodyChecks"] == 3 and stats["reusedBodies"] == 2
    assert stats["reusedUnits"] == 1 and stats["reusedRows"] == 6
    reference = folder / "rechecked.obc"
    run(exe, "build", app, reference, *args, "--recheck-libraries")
    assert reference.read_bytes() == image.read_bytes()
    low_budget(exe, app, image, *args)
    assert (digest(library), digest(lock)) == originals
    assert run(exe, "run", image) == "4097"


def diagnostics(exe, folder):
    source, image = folder / "edge.omni", folder / "edge.obc"
    source.write_bytes(count_program(4097, 'return "bad"').encode())
    error = inspect(exe, source, error="E_TYPE")["error"]
    assert error["line"] == 4097 and error["path"] == "1-4096"
    run(exe, "build", source, image, error=":4097 [1-4096] E_TYPE")
    assert not image.exists()
    # A runtime error must still point to the same statement after serialization.
    text = count_program(4097, "return x / (x-x)").replace("output integer", "output rational")
    source.write_bytes(text.encode())
    run(exe, "build", source, image)
    for path in (source, image):
        run(exe, "run", path, error="edge.omni:4097 [1-4096] E_ZERO_DIVIDE")
    print("문장 확장 · 4,097번째 문장의 형식 오류와 실행 중 나눗셈 오류 위치 대조")


def exercise(exe, folder, label, text, expected):
    raw = folder / (label + ".omni")
    image = raw.with_suffix(".obc")
    raw.write_bytes(text.encode())
    stats = json.loads(run(exe, "build", raw, image, "--stats"))
    assert stats["keptLocations"] == len(text.splitlines())
    assert run(exe, "run", image) == str(expected)


def loop_frames(exe, folder):
    # Crossing 4096 changes source slot numbering. Siblings can share, the
    # enclosing counter and the packed sequence must keep their own state.
    for n in (4094, 4095):
        source = folder / f"wrap{n}.omni"
        saved = source.with_suffix(".obc")
        source.write_bytes((
            "1 function main\n1-1 output integer\n1-2 var x type:integer value:0\n"
            "1-3 loop mode:times count:2\n" +
            "".join(f"1-3-{k} loop mode:times count:0\n" for k in range(1, n+1)) +
            f"1-3-{n+1} loop mode:each items:array<signed<8>,2>.of(10,-4) name:y\n"
            f"1-3-{n+1}-1 set target:x value:x+integer.widen(y)\n1-4 return x\n").encode())
        run(exe, "build", source, saved)
        expected = str(2 * (10 - 4))
        assert run(exe, "run", saved) == expected
        for path, flags in ((source, ()), (saved, ("--from-obc",))):
            image = path.with_suffix(path.suffix + ".elf")
            run(exe, "build", path, image, *flags, "--rv64")
            assert run(exe, "run-rv64", image) == expected


def cross_target(exe, folder, qemu):
    source = folder / "common.omni"
    source.write_bytes(count_program(4097).encode())
    host, device = source.with_suffix(".obc"), source.with_suffix(".elf")
    run(exe, "build", source, host)
    expected = 4097 - 4
    assert run(exe, "run", host) == str(expected)
    flags = [TARGET, "--task", "main", TRACE]
    report = inspect(exe, source, *flags)
    run(exe, "build", source, device, *flags)
    assert report["sha256"] == digest(device)
    if qemu:
        answer, _ = guest(qemu, device, ICOUNT)
        assert answer == ok(0, expected), answer
        print(f"문장 확장 · 4,097문장 Windows와 QEMU 실행값 {expected} 일치")
    else:
        print("문장 확장 · Windows 실행과 가상 기기 변환 검사, 기기 실행 미검증")


def suite(exe, folder, qemu=None):
    edit_crossing(exe, folder)
    diagnostics(exe, folder)
    cross_target(exe, folder, qemu)
    linked(exe, folder)
    loops = ("1 function main\n1-1 output integer\n1-2 var x type:integer value:0\n" +
             "".join(f"1-{k} loop mode:times count:0\n" for k in range(3, 4099)) +
             "1-4099 loop mode:times count:3\n1-4099-1 loop mode:times count:2\n"
             "1-4099-1-1 set target:x value:x + 1\n1-4100 return x\n")
    loop_frames(exe, folder)
    exercise(exe, folder, "loops", loops, 6)
    # Same lexical depth, different iterator types, then reuse the same
    # array type. A depth-only mapping fails the saved image's type proof.
    mixed = loops.rsplit("1-4100", 1)[0] + (
        "1-4100 loop mode:each items:array<signed<8>,2>.of(10,-4) name:y\n"
        "1-4100-1 set target:x value:x+integer.widen(y)\n"
        "1-4101 loop mode:each items:array<signed<8>,2>.of(2,5) name:z\n"
        "1-4101-1 set target:x value:x+integer.widen(z)\n1-4102 return x\n")
    exercise(exe, folder, "mixed", mixed, 19)
    assert run(exe, "run", folder/"mixed.omni") == "19"
    args = [(f"p{i}", "integer") for i in range(16)]
    call = "f257(" + ",".join(f"p{i}:{i+3}" for i in range(16)) + ")"
    many = fn(1, "main", [], "integer", ["return " + call])
    many += "".join(fn(j+2, f"f{j}", args, "integer", ["return p15"]) for j in range(258))
    exercise(exe, folder, "members", many, 18)
    large = count_program(24000).splitlines()
    large.reverse()
    exercise(exe, folder, "reverse", "\n".join(large) + "\n", 23996)
    print("문장 확장 · 연결 후 4,097문장, 중첩 반복, 인자 총 4,128개, 역순 24,000문장 실행 확인")


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--qemu", type=Path)
    args = cli.parse_args()
    with TemporaryDirectory() as work:
        suite(args.exe.resolve(strict=True), Path(work), args.qemu.resolve(strict=True) if args.qemu else None)
