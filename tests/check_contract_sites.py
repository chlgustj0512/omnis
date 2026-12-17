"""Compare source and target refusals with the intended declarations, then with actual builds."""
import argparse
from itertools import product
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from check_linked_units import FULL, PUBLIC, libraries, main
from check_refactor import digest, run
from check_state_identity import source
from check_target import inspect
from check_common_semantics import ICOUNT, TARGET, boot, ok
from check_virt_file import NO_SCOPE
from source_fixture import fixed_id, pin
from test_channels import fn

LIB = fn(1, "검사" + PUBLIC, [("수치", "signed<13>"), ("other", "integer")],
         "integer", ["return integer.widen(수치)+other"]).replace(" input ", " 입력 ")
TARGETS = ([], ["--rv64"], [TARGET])


def refusal(exe, src, opts, code, phase):
    original = digest(src)
    report = inspect(exe, src, *opts, error=code)
    assert report["phase"] == phase, report
    error = report["error"]
    image = src.with_suffix(".obc" if report["target"] == "obc" else ".elf")
    result = subprocess.run([exe, "build", src, image, *opts], capture_output=True, timeout=90)
    lines = [s for s in result.stderr.decode().splitlines() if s]
    assert result.returncode == 2 and not result.stdout and not image.exists(), result
    assert digest(src) == original and error["file"] == str(src), error
    assert f':{error["line"]} [{error["path"]}] {code}: {error["message"]}' in lines[0], lines
    assert (" [id=" in lines[0]) == ("id" in error)
    if "id" in error:
        assert f'[id={error["id"]}]' in lines[0], lines
    ref = error.get("contract")
    if ref:
        assert len(lines) == 2 and ref["declaredType"] in lines[1], lines
        assert f'{ref["file"]}:{ref["line"]} [{ref["path"]}]' in lines[1], lines
        if "id" in ref:
            assert f'[contract-id={ref["id"]}]' in lines[1], lines
        else:
            assert "contract-id=" not in lines[1]
        if "alias" in ref:
            assert ref["alias"] + "::" + ref["owner"] in lines[1], lines
    else:
        assert len(lines) == 1, lines
    return error


def device_cases():
    other = fn(2, "other", [], "integer", ["return 5"])
    entry = fn(1, "수신", [("b", "integer")], "integer", ["return b"]) + other
    empty = fn(1, "수신", [], "integer", ["return 3"]) + other
    for flag in ("--file-in", "--disk-in"):
        # Previously the last return of 'other' could be blamed for '수신'.
        args = [TARGET, flag, "수신", "--task", "other"]
        yield entry, args, "E_VIRT_FILE", "1-1", "정수"
        yield empty, args, "E_VIRT_FILE", "1", None
    uart = "E_VIRT_UART"
    for flag in ("--uart-in", "--uart-out"):
        yield entry, [TARGET, flag, "수신", "--task", "other"], uart, "1-1", "정수"
    io = [TARGET, "--uart-io", "수신"]
    endpoints = [("rx", "channel.receive_end<unsigned<8>>"), ("tx", "integer")]
    yield fn(1, "수신", endpoints, "integer", ["return 1"]), io, uart, "1-2", "정수"
    yield entry, io, uart, "1", None
    block = [TARGET, "수신", "--uart-block", "1"]
    byte = [("v", "unsigned<8>")]
    yield entry, block, uart, "1-1", "정수"
    yield fn(1, "수신", byte + [("w", "integer")], "unsigned<8>", ["return v"]), block, uart, "1-2", "정수"
    yield fn(1, "수신", byte, "integer", ["return 0"]), block, uart, "1-2", "정수"
    yield empty, block, uart, "1", None
    yield entry, ["--rv64", "수신"], "E_ENTRY", "1", None
    yield entry, [TARGET, "--task", "수신"], "E_ENTRY", "1", None


def devices(exe, folder, previous):
    total = old_hits = 0
    for index, (body, flags, code, path, subject) in enumerate(device_cases()):
        text = pin(body, "device", 0, True)
        src = source(folder, text)
        package = folder / f"device{index}.ons"
        run(exe, "pack", package, src)
        line = next(i for i, row in enumerate(text.splitlines(), 1) if row.startswith(path + " "))
        expected = (path, line, fixed_id("device/0/" + path))
        for item in (src, package):
            now = refusal(exe, item, flags, code, "target")
            assert (now["path"], now["line"], now["id"]) == expected, now
            assert now.get("declaredType") == subject and "contract" not in now, now
            if previous:
                old = refusal(previous, item, flags, code, "target")
                assert old["message"] == now["message"]
                old_hits += (old["path"], old["line"], old.get("id")) == expected
            total += 1
    if previous:
        print(f"기기 선언 위치 · 이전 {old_hits}/{total}, 현재 {total}/{total}")
    return total


def second(text):
    return re.sub(r"^1(?=[- ])", "2", text, flags=re.M)


def split_package(exe, folder, qemu=None):
    """Keep the caller and input IDs while moving M into package B next to a decoy."""
    words = (("function", "함수"), ("input", "입력"), ("output", "출력"),
             ("integer", "정수"), ("return", "반환"))
    checks = boots = 0
    for index, (fn_word, arg, out, kind, ret) in enumerate(product(*words)):
        work = folder / f"split-{index}"
        work.mkdir()
        helper = (f"1 {fn_word} 계산{PUBLIC}\n"
                  f"1-1 {arg} 수치 type:signed<13>\n"
                  f"1-2 {out} {kind}\n"
                  f"1-3 {ret} integer.widen(수치)+2\n")
        flags = libraries(exe, work, [helper.replace("+2", "+5"), helper])
        local = pin(helper, "u-1", 0, False)
        for layout, opts in (("inline", []), ("reuse", flags), ("full", flags + FULL)):
            def caller(value):
                text = pin(main(f"B::계산(수치:{value})"), "split-app", 0, False)
                if opts:
                    return source(work, text)
                return source(work, local + second(text.replace("B::", "M::")))

            src = caller(4095)
            for name, mode, ext in (("host", [], "obc"), ("board", ["--rv64"], "elf"), ("virt", [TARGET], "elf")):
                image = work / f"{layout}-{name}.{ext}"
                run(exe, "build", src, image, *opts, *mode)
                if name == "virt":
                    if qemu:
                        raw = boot(qemu, image, b"", 0, options=ICOUNT, max_output=32768)
                        assert raw.decode().strip() == "OMNIS " + ok(0, 4097), (image, raw)
                        boots += 1
                else:
                    command = "run" if name == "host" else "run-rv64"
                    assert run(exe, command, image) == "4097", image

            bad = caller(4096)
            contract = dict(kind="input", file=str(bad), module="M", owner="계산", name="수치",
                            ownerId=fixed_id("u-1/0/1"), id=fixed_id("u-1/0/1-1"),
                            declaredType="signed<13>", line=2, path="1-1")
            if opts:
                contract.update(file=fixed_id("u-1") + ".ons", line=3, alias="B")
            for target in TARGETS:
                err = refusal(exe, bad, opts + target, "E_RANGE", "source")
                assert err["id"] == fixed_id("split-app/0/1-2")
                assert (err["line"], err["path"]) == ((3, "1-2") if opts else (7, "2-2"))
                assert err["contract"] == contract, (index, layout, err)
                checks += 1
    assert checks == 32 * 3 * 3 and boots == (96 if qemu else 0)
    print(f"패키지 분리 · 한영 혼용 32가지, 한 파일·분리 후 재사용·전체 재검사, "
          f"일반·보드 실행 192건, 가상 기기 부팅 {boots}건, 호출과 입력 위치 {checks}건")


def inputs(exe, folder, flags, previous):
    total = old_calls = old_refs = 0
    # The first argument in the text is the second parameter in the declaration.
    for values, code, slot, name, kind in (
        ("other:0,수치:4096", "E_RANGE", 1, "수치", "signed<13>"),
        ("other:true,수치:0", "E_TYPE", 2, "other", "정수"),
    ):
        app = pin(main(f"B::검사({values})"), "caller", 0, False)
        inline = app.replace("B::", "M::")
        helper = pin(LIB, "u-1", 0, False)
        for text, options, call, owner, line in (
            (helper + second(inline), [], "2-2", "1", 1),
            (inline + second(helper), [], "1-2", "2", 4),
            (app, flags, "1-2", "1", 2),
            (app, flags + FULL, "1-2", "1", 2),
        ):
            src = source(folder, text)
            origin = fixed_id("u-1") + ".ons" if options else str(src)
            want = dict(kind="input", file=origin, module="M", owner="검사", ownerId=fixed_id("u-1/0/1"),
                        name=name, declaredType=kind, line=line+slot, path=f"{owner}-{slot}",
                        id=fixed_id(f"u-1/0/1-{slot}"))
            if options:
                want["alias"] = "B"
            for target in TARGETS:
                opts = options + target
                now = refusal(exe, src, opts, code, "source")
                assert now["path"] == call and now["id"] == fixed_id("caller/0/1-2"), now
                assert now["line"] == (len(text.splitlines()) if call == "2-2" else 3)
                assert now["contract"] == want, now
                if previous:
                    old = refusal(previous, src, opts, code, "source")
                    assert old["message"] == now["message"]
                    old_calls += all(old.get(k) == now[k] for k in ("path", "id", "line", "file"))
                    old_refs += old.get("contract") == want
                total += 1
    if previous:
        print(f"호출 위치 · 이전 {old_calls}/{total}, 현재 {total}/{total}, 입력 선언 동시 표시 {old_refs} → {total}")
    return total


def contexts(exe, folder, flags):
    def check(text, opts=(), code="E_TYPE", pinned=True):
        src = source(folder, pin(text, "local", 0, True) if pinned else text)
        return refusal(exe, src, opts, code, "source")

    valid = "A::검사(other:1,수치:0)"
    # Report the inner parameter on its own error. Restore the outer one when
    # the inner result is a valid integer but the outer slot expects signed<13>.
    inner = check(main("B::검사(수치:0,other:A::검사(other:0,수치:-4097))"), flags, "E_RANGE")
    outer = check(main(f"B::검사(수치:{valid},other:1)"), flags)
    assert inner["contract"]["id"] == fixed_id("u-0/0/1-1")
    assert outer["contract"]["id"] == fixed_id("u-1/0/1-1")
    for opts in (flags, flags + FULL):
        issue = check(main(valid, "boolean"), opts)
        ref = issue["contract"]
        assert ref["kind"] == "output" and ref["declaredType"] == "판정"
        assert ref["id"] == fixed_id("local/0/1-1") and ref["owner"] == "main"
        assert "alias" not in ref and "name" not in ref

    record = "2 record 모음\n2-1 field 값 type:integer\n"
    for expr in ("모음(값:true)", "묶음.복사(모음(값:2),값:true)"):
        issue = check(main(expr + ".값") + record)
        ref = issue["contract"]
        assert ref["kind"] == "field" and ref["id"] == fixed_id("local/0/2-1")
        assert ref["name"] == "값" and ref["owner"] == "모음"

    raw = check(main("true"), pinned=False)
    assert "id" not in raw and "id" not in raw["contract"] and "ownerId" not in raw["contract"]
    assert raw["contract"]["path"] == "1-1"
    src = source(folder, main("B::검사(other:0,수치:4096)"))
    human = subprocess.run([exe, "check-target", src, *flags], capture_output=True, timeout=90)
    display = human.stdout.decode()
    assert human.returncode == 2 and not human.stderr and "B::검사" in display, human
    assert "contract-id=" + fixed_id("u-1/0/1-1") in display
    assert "contract" not in check(main("missing()"), code="E_NAME")
    after = check(main("1", setup=["const good value:" + valid, "const bad value:(true+1)"]), flags)
    assert after["path"] == "1-3" and "contract" not in after


def entry_values(exe, folder):
    # An executable keeps the record layout but not an origin for each field.
    text = fn(1, "main", [("item", "모음")], "integer", ["return item.값"])
    text += "2 record 모음\n2-1 field 값 type:integer\n"
    src = source(folder, pin(text, "entry", 0, True))
    package = folder / "entry.ons"
    image = folder / "entry.obc"
    run(exe, "pack", package, src)
    run(exe, "build", package, image)
    for item in (src, package, image):
        assert run(exe, "run", item, "--arg", "모음(값:7)") == "7"
        result = subprocess.run([exe, "run", item, "--arg", "모음(값:true)"], capture_output=True, timeout=90)
        err = result.stderr.decode()
        assert result.returncode == 2 and not result.stdout and "E_TYPE" in err, result
        # run decodes bytecode even when the request starts from source.
        assert "contract-id=" not in err and "칸 선언" not in err, err


def accepted(exe, folder, flags, previous):
    count = 0

    def compare(text, opts, expected=None):
        nonlocal count
        src = source(folder, pin(text, "caller", 0, True))
        report = inspect(exe, src, *opts)
        ext = ".obc" if report["target"] == "obc" else ".elf"
        image = folder / f"now{count}{ext}"
        run(exe, "build", src, image, *opts)
        assert digest(image) == report["sha256"]
        if ext == ".obc":
            assert run(exe, "run", image) == str(expected)
        if previous:
            old = folder / f"old{count}{ext}"
            run(previous, "build", src, old, *opts)
            assert image.read_bytes() == old.read_bytes()
        count += 1

    for n in (-4096, 4095):
        for target in TARGETS:
            compare(main(f"B::검사(other:0,수치:{n})"), flags + target, n)
    for option in ("--file-in", "--disk-in"):
        compare(NO_SCOPE, [TARGET, option, "main"])
    if previous:
        print(f"정상 변환 · 이전판과 결과 파일 전체 일치 {count}/{count}")
    return count


def suite(exe, folder, previous, qemu=None):
    flags = libraries(exe, folder, [LIB, LIB])
    locked = {p: digest(p) for p in flags if isinstance(p, Path)}
    targets = devices(exe, folder, previous)
    split_package(exe, folder, qemu)
    calls = inputs(exe, folder, flags, previous)
    contexts(exe, folder, flags)
    entry_values(exe, folder)
    images = accepted(exe, folder, flags, previous)
    assert all(digest(p) == sha for p, sha in locked.items())
    print(f"선언 위치 · 기기 {targets}건, 호출과 입력 {calls}건, 실행 인자 3경로, 정상 변환 {images}건 확인")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--previous", type=Path)
    parser.add_argument("--qemu", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as home:
        suite(args.exe.resolve(strict=True), Path(home), args.previous.resolve(strict=True) if args.previous else None,
              args.qemu.resolve(strict=True) if args.qemu else None)
