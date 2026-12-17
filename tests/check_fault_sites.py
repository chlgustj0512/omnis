"""Identify the emitted failing operation, including two on one statement."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import SHOP, digest, group, named, read, run, sub
from check_target import inspect
from check_virt import CASES, TARGET, boot
from check_virt_tasks import ICOUNT, request
from source_fixture import fixed_id, pin
from test_channels import fn

MAX = (1 << 63) - 1


def lookup(exe, src, flags, info, line, task=None):
    key = info["faultKey"]
    result = inspect(exe, src, *flags, "--fault", key, line)
    assert result["faultKey"] == key and result["sha256"] == info["sha256"]
    assert result["faultMatched"] is True
    fault = result["fault"]
    code, address = line.split()[-2:]
    assert (fault["code"], fault["address"], fault.get("task")) == (code, address, task)
    site = fault["site"]
    pc = int(address, 16)
    row, = (r for r in info["ranges"] if r["start"] <= pc < r["end"])
    assert row["kind"] == "statement"
    for key in ("id", "line", "path", "function", "module"):
        assert site.get(key) == row.get(key), (key, site, row)
    return site


def suite(exe, work, qemu, previous):
    images = boots = matched = rejected = 0

    def build(source, flags):
        nonlocal images
        images += 1
        image = work / f"case-{images}.elf"
        preview = inspect(exe, source, *flags)
        info = json.loads(run(exe, "build", source, image, *flags, "--stats"))
        assert info["faultKey"] == preview["faultKey"]
        assert info["sha256"] == preview["sha256"] == digest(image)
        if previous:
            old = work / f"before-{images}.elf"
            run(previous, "build", source, old, *flags)
            assert old.read_bytes() == image.read_bytes()
        return image, info, preview["runtimeChecks"]

    def refuse(source, flags, key, line, error="E_FAULT_SITE"):
        nonlocal rejected
        result = inspect(exe, source, *flags, "--fault", key, line, error=error)
        assert "fault" not in result and "id" not in result["error"], result
        if error == "E_FAULT_KEY" or result["phase"] == "fault":
            assert result["buildable"] is True and result["faultMatched"] is False, result
            assert not {"line", "file", "path"} & result["error"].keys()
        rejected += 1

    def package(label):
        source, packed = work / (label + ".omni"), work / (label + ".ons")
        program = CASES + fn(14, "add", [("x", "integer")], "integer", [f"return (x + {MAX}) + 1"])
        program += fn(15, "early", [], "integer", ["return add(1)"])
        program += fn(16, "late", [], "integer", ["return add(0)"])
        program += fn(17, "zero", [], "integer", ["return 17 % 0"])
        text = pin(program, "원본", 0, True)
        if label != "원본":
            # Keep the function layout identical. Change just the return statement's ID.
            text = text.replace(fixed_id("원본/0/14-3"), fixed_id("다른번호/0/14-3"))
        source.write_text(text, "utf8")
        run(exe, "pack", packed, source)
        return packed

    original, different = package("원본"), package("다른번호")
    flags = [TARGET, *request(["early", "late", "음수반복", "깊이", "반복초과", "zero"])]
    image, info, checks = build(original, flags)
    other, changed, other_checks = build(different, flags)
    assert image.read_bytes() == other.read_bytes()
    assert named(read(original), "add")["id"] == named(read(different), "add")["id"]
    assert {c["id"] for c in checks if c["function"] == "add"} == {fixed_id("원본/0/14-3")}
    assert {c["id"] for c in other_checks if c["function"] == "add"} == {fixed_id("다른번호/0/14-3")}
    key = info["faultKey"]
    assert key != changed["faultKey"]
    additions = [item for item in checks if item["function"] == "add"]
    assert len(additions) == 2 and additions[0]["id"] == additions[1]["id"]
    assert additions[0]["instruction"] < additions[1]["instruction"]
    # A false line can have the right reason and belong to a valid source
    # statement. The instruction before the jump must never count as a hit.
    made_up = "OMNIS TASK 01 ERR 03 0000000080000000"
    saved = group(work)
    run(exe, "build", original, work / "unexpected.elf", *flags, "--fault", key, made_up, error="E_ARGUMENT")
    refuse(different, flags, key, made_up, "E_FAULT_KEY")
    refuse(original, flags, key, made_up)
    refuse(original, flags, key, "OMNIS TASK 01 ERR 03 0000000180000000")
    refuse(original, flags, key, made_up[:-1] + "1")
    refuse(original, flags, key, made_up + "!", "E_ARGUMENT")
    refuse(original, flags, key, made_up.replace("ERR", "TRAP"), "E_ARGUMENT")
    refuse(original, flags, key[:-1], made_up, "E_ARGUMENT")
    refuse(original, ["--rv64", "early"], key, made_up, "E_ARGUMENT")
    inspect(exe, original, *flags, "--fault", key, made_up, "--fault", key, made_up, error="E_ARGUMENT")
    rejected += 1
    if qemu:
        lines = boot(qemu, image, b"", 6, options=ICOUNT, max_output=1024).decode().splitlines()
        boots += 1
        assert len(lines) == 6
        expected = [("add", "integer-range"), ("add", "integer-range"), ("음수반복", "domain"),
                    ("깊이", "resource-limit"), ("반복초과", "resource-limit"), ("zero", "zero-divisor")]
        for task, (line, (function, reason)) in enumerate(zip(lines, expected, strict=True), 1):
            site = lookup(exe, original, flags, info, line, task)
            assert site["reason"] == reason and site["functionId"] == named(read(original), function)["id"]
            if task <= 2:
                assert site == additions[task - 1]
            elif reason != "resource-limit":
                assert site in checks
            matched += 1
        line = lines[0]
        pc = int(line.split()[-1], 16)
        refuse(original, flags, key, line[:-16] + f"{pc - 4:016x}")
        refuse(original, flags, key, line.replace("ERR 03", "ERR 05"))
        refuse(original, flags, key, line.replace("TASK 01 ", ""))
        refuse(original, flags, key, line.replace("TASK 01", "TASK 03"))
        refuse(original, flags, key, line.replace("TASK 01", "TASK 07"))
        refuse(different, flags, key, line, "E_FAULT_KEY")

    assert group(work) == saved

    # Both packages define 차감. Fail first in one package, then the other.
    libs = [SHOP / "가.ons", SHOP / "나.ons"]
    lock = SHOP / "가게.lock"
    before = [digest(p) for p in (lock, *libs)]
    for k, failing in enumerate(libs):
        app = work / f"연결{k}.omni"
        calls = [f"{alias}::차감(원가:{MAX},할인:-1)" if i == k else f"{alias}::차감(원가:10,할인:4)"
                 for i, alias in enumerate(("가격", "별도"))]
        app.write_text("1 함수 주함수\n1-1 출력 정수\n1-2 반환 " + " + ".join(calls) + "\n", "utf8")
        flags = [TARGET, "--lock", lock, "--library", libs[0], "--library", libs[1]]
        image, info, checks = build(app, flags)
        report = inspect(exe, app, *flags)
        prediction, = report["valueChecks"]["failures"]
        assert "task" not in prediction
        call, = prediction["calls"]
        assert call["calleeId"] == named(read(failing), "차감")["id"]
        assert call["calleeModule"] == checks[prediction["runtimeIndex"]]["module"]
        assert [n["value"] for n in call["integers"]] == [str(MAX), "-1"]
        if qemu:
            line = boot(qemu, image, b"", 3, options=ICOUNT).decode().strip()
            boots += 1
            saved = group(work)
            reverse = [TARGET, "--lock", lock, "--library", libs[1], "--library", libs[0]]
            site = lookup(exe, app, [*reverse, "--recheck-libraries"], info, line)
            doc = read(failing)
            fn_node = named(doc, "차감")
            node, = [n for n in sub(doc, fn_node) if n["kind"] == ("const" if k == 0 else "return")]
            assert site == checks[prediction["runtimeIndex"]] and site["operation"] == "-"
            assert site["id"] == node["id"] and site["functionId"] == fn_node["id"]
            human = run(exe, "check-target", app, *flags, "--fault", info["faultKey"], line)
            assert site["module"] in human and node["id"] in human and fn_node["id"] in human
            refuse(app, flags, info["faultKey"], line.replace("ERR", "TASK 01 ERR"))
            assert group(work) == saved
            if k == 0:
                # Only an unused alias changes. Even with identical instructions
                # a different lock must never silently bind the saved report.
                alternate = work / "alias.lock"
                alternate.write_bytes(lock.read_bytes().replace("기준".encode(), "기준값".encode()))
                alt_flags = [TARGET, "--lock", alternate, *flags[3:]]
                assert inspect(exe, app, *alt_flags)["sha256"] == info["sha256"]
                refuse(app, alt_flags, info["faultKey"], line, "E_FAULT_KEY")
            # A blank line changes source positions but not code.
            app.write_text("\n" + app.read_text("utf8"), "utf8")
            assert inspect(exe, app, *flags)["sha256"] == info["sha256"]
            refuse(app, flags, info["faultKey"], line, "E_FAULT_KEY")
            matched += 1
    assert before == [digest(p) for p in (lock, *libs)]
    print(f"기기 오류 위치 · 실행 파일 {images}개, 거절 {rejected}건, 부팅 {boots}건, 실제 오류 {matched}건 대조"
          + (" · 구판 실행 파일 일치" if previous else ""))


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", required=True, type=Path)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--qemu", type=Path)
    args = cli.parse_args()
    with TemporaryDirectory() as tmp:
        suite(args.exe.resolve(strict=True), Path(tmp), args.qemu.resolve(strict=True) if args.qemu else None,
              args.previous.resolve(strict=True) if args.previous else None)
