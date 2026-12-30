"""Separate checker work from execution and bounded display, preserving OBC1 debits."""
import argparse
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from check_common_semantics import ICOUNT, TARGET, boot, guest, ok
from check_linked_units import main
from check_refactor import digest, run
from check_state_identity import TASK, source
from check_target import inspect
from entry_budget import obc_entry
from source_fixture import fixed_id, pin
from test_channels import fn


def program(n, form):
    loop = f"loop mode:times count:{n}"
    if form == "scalar":
        return main("0", setup=[loop])
    xs = "[]" if form == "short" else "list<integer>.of()"
    return main(f"slot0=list.at({xs},1)", "boolean", [
        "const slot0 type:option<integer> value:없음", loop])


def execute(exe, args, expected, *, site=None):
    r = subprocess.run([exe, *args], capture_output=True, timeout=90)
    if expected is None:
        assert r.returncode == 3 and not r.stdout and b"E_RESOURCE" in r.stderr, r
        if site:
            assert fixed_id("limit/0/" + site) in r.stderr.decode(), r
    else:
        assert not r.returncode and not r.stderr and r.stdout.decode().strip() == expected, r


def build(exe, path, image, *flags):
    before = digest(path)
    report = inspect(exe, path, *flags)
    run(exe, "build", path, image, *flags)
    assert digest(path) == before and digest(image) == report["sha256"]


def devices(exe, qemu, path, scalar, passes):
    tag = value = int(not scalar)
    image = path.with_suffix(path.suffix + ".task.elf")
    build(exe, path, image, *TASK)
    if qemu:
        got, _ = guest(qemu, image, ICOUNT, status=0 if passes else 6)
        if passes:
            assert got == ok(tag, value), got
        else:
            assert re.fullmatch(r"ERR 05 [0-9a-f]{16}", got), got
    if not scalar:
        return
    board = path.with_suffix(path.suffix + ".board.elf")
    build(exe, path, board, "--rv64", "main")
    execute(exe, ["run-rv64", board], "0" if passes else None)
    virt = path.with_suffix(path.suffix + ".virt.elf")
    build(exe, path, virt, TARGET, "main")
    if qemu:
        raw = boot(qemu, virt, b"", 0 if passes else 5, options=ICOUNT)
        if passes:
            assert raw.decode().strip() == "OMNIS " + ok(0, 0)
        else:
            assert re.fullmatch(rb"OMNIS ERR 05 [0-9a-f]{16}\n", raw), raw


def boundary(exe, qemu, work, n, scalar, passes):
    # Count the language's instruction ticks independently of compiler work.
    # Scalar: loop statement, count, n+1 tests, return and literal = n+5.
    # Lookup adds two ticks for the constant and four for the larger return.
    expected = ("0" if scalar else "참") if passes else None
    last = "1-3" if scalar else "1-4"
    images = set()
    for form in (["scalar"] if scalar else ["short", "explicit"]):
        home = work / (str(n) + form)
        home.mkdir()
        src = source(home, pin(program(n, form), "limit", 0, True))
        pkg = src.with_suffix(".ons")
        run(exe, "pack", pkg, src)
        for path in (src, pkg):
            image = path.with_suffix(path.suffix + ".obc")
            build(exe, path, image)
            assert obc_entry(image.read_bytes(), 0) == image.read_bytes()
            for item in (path, image):
                execute(exe, ["run", item], expected, site=last)
            execute(exe, ["go", path], expected, site=last)
            if passes:
                rows = run(exe, "run-revisions", "main", path, path).splitlines()
                assert [json.loads(row)["value"] for row in rows] == [expected, expected]
                batch = json.loads(run(exe, "run-many", image, "--case", "main", "--case", "main"))
                assert [row["value"] for row in batch["results"]] == [expected, expected]
            else:
                execute(exe, ["run-revisions", "main", path], None, site=last)
                execute(exe, ["run-many", image, "--case", "main"], None, site=last)
            if path == src:
                images.add((digest(pkg), digest(image)))
            devices(exe, qemu, path, scalar, passes)
    assert len(images) == 1, images


def image_budgets(exe, work):
    # A scalar loop uses n+5 ticks, including the returned literal, and one
    # more to print it. Only historical OBC1 shares its debit with display.
    # Together these entries exceed the single-image 16M instruction limit.
    images = []
    for n, debit, succeeds in ((999995, 0, True), (999994, 1, False),
                               (999996, 0, False), (999993, 1, True)):
        name = f"limit{n}"
        src = work / (name + ".omni")
        src.write_bytes(pin(program(n, "scalar"), name, 0, True).encode())
        image = src.with_suffix(".obc")
        run(exe, "build", src, image)
        if debit:
            image.write_bytes(obc_entry(image.read_bytes(), 0, debit))
        # Each iteration emits three instructions. The excess tick stops
        # before the final literal and return. Display faults follow both.
        instructions = 3*n + 10 - (2 if n+5+debit > 1000000 else 0)
        images.append((image, succeeds, instructions))
    # Repeat the display failure too. Dropping the initial debit when
    # sharing instructions would incorrectly let the second copy succeed.
    images += [images[3], images[0], images[1]]
    for quantum, jobs in ((1, images), (16000000, images[::-1])):
        args = [part for image, _, _ in jobs for part in ("--image", image, "main")]
        p = subprocess.run([exe, "run-images", "--slice-instructions", str(quantum), *args],
                           capture_output=True, timeout=90)
        assert p.returncode == 1 and not p.stderr, p
        rows = json.loads(p.stdout)["images"]
        for row, (image, succeeds, instructions) in zip(rows, jobs, strict=True):
            assert row["imageSha256"] == digest(image) and row["instructions"] == instructions, row
            assert row["turns"] == (instructions+quantum-1)//quantum, row
            if succeeds:
                assert row["status"] == "returned" and row["value"] == "0", row
            else:
                assert row["status"] == "fault" and row["code"] == "E_RESOURCE", row
                assert row["file"] == image.with_suffix(".omni").name and row["path"] == "1-3", row
                assert row["id"] == fixed_id(image.stem + "/0/1-3"), row
    print("계산 소유 · 교대와 역순에서 프로그램별 100만 단계, 출력 차감과 오류 ID, 합계 1,600만 명령 초과")


def revision_budget(exe, work):
    # Three calls cost 8,100,033 instructions. Six in one image must still
    # exhaust 16M, but the second revision owns a fresh image allowance.
    counts = (900000, 899999, 899998)
    cases = [arg for n in counts for arg in ("--case", "work", "--arg", str(n))]
    pair = []
    for delta in (1, 2):
        text = fn(1, "work", [("n", "integer")], "integer", [
            "loop mode:times count:n", f"return n+{delta}"])
        text += fn(2, "other", [("n", "integer")], "integer", [
            "loop mode:times count:n", "return n+3"])
        pkg = work / f"version{delta}.ons"
        run(exe, "pack", pkg, source(work, pin(text, "limit", 0, True)))
        pair.extend((pkg, json.loads(pkg.read_bytes())["revision"]))
        image = pkg.with_suffix(".obc")
        run(exe, "build", pkg, image)
        batch = json.loads(run(exe, "run-many", image, "--usage", *cases))
        assert [s["instructions"] for s in batch["usage"]["samples"]] == [3*n+14 for n in counts]
        assert [r["value"] for r in batch["results"]] == [str(n+delta) for n in counts]
        execute(exe, ["run-many", image, *cases, *cases], None, site="1-3")
    # Two functions x four inputs use exactly 16M instructions. The Omnis
    # selector is a distinct image. One extra iteration must fail in the client.
    contrast = ["contrast", image, "--fn", "work", "--fn", "other"]
    for n in (666660, 666661, 666663, 666664):
        contrast.extend(("--case", "--arg", str(n)))
    assert json.loads(run(exe, *contrast))["selected"] == [1]
    execute(exe, [*contrast[:-1], "666665"], None, site="2-4")
    assert pair[1] != pair[3]
    manifest = work / "work.examples"
    run(exe, "pin-examples", *pair[:2], manifest, *cases)
    pinned = [manifest, digest(manifest), "--changed-entries", "1"]
    for command in ("compare-revisions", "compare-examples", "group-examples"):
        args = cases if command == "compare-revisions" else pinned
        result = json.loads(run(exe, command, *pair, *args))
        assert [(r["id"], r["args"], r["before"], r["after"], r["changed"]) for r in result["results"]] == [
            (fixed_id("limit/0/1"), [str(n)], str(n+1), str(n+2), True) for n in counts]


def legacy(exe, previous, work):
    # Non-zero entry charges were part of existing executable contracts.
    # Recreate the exact legacy bytes from a known one-byte entry field.
    packages = set()
    for form in ("short", "explicit"):
        home = work / ("old-" + form)
        home.mkdir()
        src = source(home, pin(program(999984, form), "limit", 0, True))
        pkg = src.with_suffix(".ons")
        run(exe, "pack", pkg, src)
        packages.add(digest(pkg))
        for path, debit in ((src, 4 if form == "short" else 5), (pkg, 77)):
            fresh = path.with_suffix(path.suffix + ".obc")
            build(exe, path, fresh)
            execute(exe, ["run", fresh], "참")
            legacy_image = obc_entry(fresh.read_bytes(), 0, debit)
            old = path.with_suffix(path.suffix + ".old.obc")
            expected = "참" if debit == 4 else None
            if previous:
                build(previous, path, old)
                assert old.read_bytes() == legacy_image, (path, debit)
                execute(previous, ["run", path], expected)
                execute(previous, ["run", old], expected)
            else:
                old.write_bytes(legacy_image)
            execute(exe, ["run", old], expected)
    assert len(packages) == 1


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--qemu", type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    prev = args.previous.resolve(strict=True) if args.previous else None
    qemu = args.qemu.resolve(strict=True) if args.qemu else None
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        revision_budget(exe, root)
        image_budgets(exe, root)
        legacy(exe, prev, root)
        for scalar, at in ((True, 999995), (False, 999989)):
            for extra in (0, 1):
                boundary(exe, qemu, root, at + extra, scalar, extra == 0)
    print("실행 예산 · 원문 두 표기와 저장본, 구판 차감 4·5·77, 실행 100만 단계와 한 단계 초과, "
          "판본·일괄 검산·RV64" + ("·QEMU 단독·작업" if qemu else " · 가상 기기 미실행"))
