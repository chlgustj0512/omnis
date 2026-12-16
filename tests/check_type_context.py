"""Separate language-level type errors from unsupported target representations."""
import argparse
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from check_common_semantics import ICOUNT, TARGET, TRACE, guest, host, ok, preview
from check_refactor import digest, read, run
from source_fixture import pin
from test_channels import fn, match


COUNT = fn(1, "count0", [("xs", "list<integer>")], "integer", ["반환 목록.길이(xs)"])


def entry(*lines):
    return fn(2, "main", [], "integer", list(lines))


def fixed(value):
    return entry(f"const word value:signed<13>.of({value})", "return integer.widen(word)")


def siblings(seq):
    return entry("const pairs value:" + seq, "return list.length(pairs)")


def suite(exe, work, qemu):
    inner = fn(1, "inner", [], "result<result<list<integer>,text>,text>", ["return ok(ok([]))"])
    branch = match("v", ["return -1"], ["return list.length(seq)"], ok="seq", err="second")
    supported = [
        ("empty-call", COUNT + entry("return count0(xs:[])"), 0),
        ("nested-ok", inner + entry(match("inner()", ["return -2"], [branch])), 0),
        ("lower", fixed(-4096), -4096),
        ("upper", fixed(4095), 4095),
    ]
    flags = (TARGET, "--task", "main", TRACE)
    for name, program, expected in supported:
        doc = host(exe, work, name, program, str(expected))
        image = doc.with_suffix(".elf")
        report = preview(exe, doc, *flags)
        run(exe, "build", doc, image, *flags)
        assert report["sha256"] == digest(image)
        if qemu:
            result, _ = guest(qemu, image, ICOUNT)
            assert result == ok(0, expected), (name, result)

    # In either order, the nonempty sibling supplies the inner list type.
    # A target rejection must identify the nested list and preserve its source ID.
    for name, seq in (("left", "[[],[11,22]]"), ("right", "[[11,22],[]]")):
        doc = host(exe, work, name, siblings(seq), "2")
        image = doc.with_suffix(".elf")
        code = "E_VIRT_CHANNEL"
        refusal = preview(exe, doc, *flags, error=code)
        error = refusal["error"]
        binding, = [n for n in read(doc)["nodes"] if n["attributes"].get("name") == "pairs"]
        assert refusal["phase"] == "target" and error["path"] == "1-2", error
        assert error["id"] == binding["id"] and "목록 안에 목록" in error["message"], error
        assert "list<list<integer>>" in error["message"], error
        build = subprocess.run([exe, "build", doc, image, *flags], capture_output=True, timeout=90)
        diagnostic = build.stderr.decode("utf8")
        assert build.returncode == 2 and not build.stdout and not image.exists(), build
        assert code in diagnostic and error["message"] in diagnostic and error["id"] in diagnostic, diagnostic
        assert f':{error["line"]} [{error["path"]}]' in diagnostic, diagnostic

    invalid = [
        ("no-basis", siblings("[[],[]]"), "E_TYPE"),
        ("mixed-left", siblings("[[1],[참]]"), "E_TYPE"),
        ("mixed-right", siblings("[[참],[1]]"), "E_TYPE"),
        ("no-item", entry("return list.length([])"), "E_TYPE"),
        ("wrong-call", COUNT + entry("return count0(xs:[참])"), "E_TYPE"),
        ("below", fixed(-4097), "E_RANGE"),
        ("above", fixed(4096), "E_RANGE"),
    ]
    for name, program, code in invalid:
        source = work / (name + ".omni")
        source.write_bytes(pin(program, name, 0, True).encode())
        before = digest(source)
        run(exe, "run", source, error=code)
        for suffix, options in ((".obc", ()), (".elf", flags)):
            target = source.with_suffix(suffix)
            run(exe, "build", source, target, *options, error=code)
            assert not target.exists()
        package = source.with_suffix(".ons")
        run(exe, "pack", package, source, error=code)
        assert not package.exists() and digest(source) == before

    print(f"자료형 문맥 · 공통 {len(supported)}건, 기기 제약 2건, 언어 오류 {len(invalid)}건 · "
          + (f"QEMU 부팅 {len(supported)}건" if qemu else "기기 실행 미검증"))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--qemu", type=Path)
    args = cli.parse_args()
    with TemporaryDirectory() as folder:
        suite(args.exe.resolve(strict=True), Path(folder), args.qemu.resolve(strict=True) if args.qemu else None)
