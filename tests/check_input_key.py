"""Check candidate inputs at the build boundary using real source, locks and packages."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from check_common_semantics import ICOUNT, TARGET, TRACE, boot, guest, ok
from check_linked_units import FULL, libraries, main
from check_refactor import digest, group, run
from check_target import inspect
from source_fixture import fixed_id, pin
from check_upgrade_contracts import CURRENT, INPUT, consumer, lock, package, review
from test_channels import fn


def rejected(exe, src, args, code, filename=None):
    out = src.parent / "refused.obc"
    before = group(src.parent)
    report = inspect(exe, src, *args, error=code)
    run(exe, "build", src, out, *args, error=code)
    assert group(src.parent) == before
    if filename:
        assert Path(report["error"]["file"]) == filename
        assert "review-upgrade" in report["error"]["hint"]


def observe_reads(exe, probe, src, manifest, lib, guard):
    # A separate test binary logs successful file reads. Use new paths with
    # the same contents and ASCII basenames, independent of the checkout.
    files = []
    for item in (manifest, lib, src):
        name = "fixture.input-probe" + item.suffix
        (src.parent / name).write_bytes(item.read_bytes())
        files.append(name)
    flags = ["--lock", files[0], "--library", files[1], *guard]
    for i, extra in enumerate(([], FULL)):
        out = f"probe{i}.obc"
        for cmd in (["check-target", files[2], "--json"], ["build", files[2], out]):
            p = subprocess.run([probe, *cmd, *flags, *extra], cwd=src.parent, capture_output=True, timeout=60)
            assert p.returncode == 0, p
            assert Counter(p.stderr.decode().splitlines()) == Counter("input-read " + f for f in files), p
            if cmd[0] == "check-target":
                expected = json.loads(p.stdout)["sha256"]
            else:
                assert digest(src.parent / out) == expected
        assert run(exe, "run", src.parent / out) == "7"


def targets(exe, src, flags, guard, qemu, previous):
    outputs = {}
    modes = {"host": (), "board": ("--rv64", "main"), "virt": (TARGET, "main"),
             "task": (TARGET, "--task", "main", TRACE), "circuit": ("--circuit", "calc")}
    for name, mode in modes.items():
        ext = {"host": ".obc", "circuit": ".v"}.get(name, ".elf")
        image = src.parent / (name + ext)
        report = inspect(exe, src, *flags, *mode)
        assert inspect(exe, src, *guard, *mode, *flags) == report
        assert inspect(exe, src, *FULL, *flags, *guard, *mode) == report
        run(exe, "build", src, image, *mode, *flags, *guard)
        assert digest(image) == report["sha256"]
        outputs[name] = digest(image)
        if previous:
            prior = src.parent / ("prior-" + name + ext)
            run(previous, "build", src, prior, *flags, *mode)
            assert image.read_bytes() == prior.read_bytes()
        if name == "host":
            assert run(exe, "run", image) == "7"
        elif name == "board":
            assert run(exe, "run-rv64", image) == "7"
        elif qemu and name == "virt":
            assert boot(qemu, image, b"", 0, options=ICOUNT, max_output=32768).decode().strip() == "OMNIS " + ok(0, 7)
        elif qemu and name == "task":
            value, _ = guest(qemu, image, ICOUNT)
            assert value == ok(0, 7)
    return outputs, modes


def mixed_words(exe, root, previous):
    home = root / "혼용"
    home.mkdir()
    # A and B export the same name. Subtraction exposes swapped bindings.
    left = CURRENT.replace("return 7", "return 2")
    _, base, _, b, _, a = libraries(exe, home, [left, CURRENT])
    candidate = package(exe, home, "후보", left.replace("<13>", "<8>"), key="u-0")
    future = home / "후보.lock"
    run(exe, "lock", future, candidate, "M", "A", b, "M", "B")
    spellings = [("function", "함수"), ("output", "출력"), ("integer", "정수"), ("return", "반환")]
    apps = []
    for i, words in enumerate(product(*spellings)):
        text = main("A::처리(8) - B::처리(7)")
        for (english, _), word in zip(spellings, words):
            text = text.replace(english, word)
        path = home / f"앱{i}.omni"
        path.write_bytes(pin(text, "mixed", 0, True).encode())
        apps.append(["--consumer", str(i), base, path, a, b])
    focus = fixed_id("u-0/0/1")
    expected = ["contract-changed"] * len(apps)
    rows = review(exe, candidate, *apps, expected=expected, focus=focus)
    flipped = [[*app[:4], b, a] for app in apps]
    assert review(exe, candidate, *flipped, expected=expected, focus=focus) == rows
    assert len({row["candidateInputKey"] for row in rows}) == len(apps)
    for row, app in zip(rows, apps, strict=True):
        src = app[3]
        for side in ("before", "after"):
            assert row[side]["selected"]["id"] == focus
            use, = row[side]["directUses"]
            assert use["id"] == fixed_id("mixed/0/1-2")
        guard = ["--expect-inputs", row["candidateInputKey"]]
        for libs in ((candidate, b), (b, candidate)):
            flags = ["--lock", future, "--library", libs[0], "--library", libs[1]]
            image = home / f"{app[1]}-{libs[0].stem}.obc"
            run(exe, "build", src, image, *guard, *flags)
            assert run(exe, "run", image) == "-5"
            if previous:
                old = home / ("이전-" + image.name)
                run(previous, "build", src, old, *flags)
                assert old.read_bytes() == image.read_bytes()
        if row != rows[0]:
            inspect(exe, src, *flags, "--expect-inputs", rows[0]["candidateInputKey"], error="E_INPUT_SOURCE")
    print(f"낱말과 판본 · 한영 혼용 {len(apps)}가지, 두 패키지 정순·역순, 고정 ID와 계산값 -5 유지")


def suite(exe, home, probe, qemu, previous):
    mixed_words(exe, home, previous)
    old = package(exe, home, "old", CURRENT)
    candidate = package(exe, home, "candidate", CURRENT + fn(2, "추가", [], "integer", ["return 10"]))
    other = package(exe, home, "other", CURRENT.replace("return 7", "return 8"))
    base, future, changed = [lock(exe, lib) for lib in (old, candidate, other)]
    chip = fn(2, "calc", [("a", "signed<64>"), ("b", "signed<64>")], "result<signed<64>,text>", ["return a + b"])
    original = main("A::처리(7)") + chip
    entry = consumer(home, "앱", original, base, old)
    src = entry[3]
    row, = review(exe, candidate, entry, expected=["checked"])
    key = row["candidateInputKey"]
    assert key == f"v1.{digest(src)}.{digest(future)}"
    focused, = review(exe, candidate, entry, expected=["checked"], focus=INPUT)
    assert focused["candidateInputKey"] == key
    guard = ["--expect-inputs", key]
    flags = ["--lock", future, "--library", candidate]
    outputs, modes = targets(exe, src, flags, guard, qemu, previous)
    if probe:
        observe_reads(exe, probe, src, future, candidate, guard)

    # Neither the original lock nor another internally valid pair is the
    # reviewed candidate. Passing the key cannot replace package validation.
    rejected(exe, src, [*guard, "--lock", base, "--library", old], "E_INPUT_LOCK", base)
    rejected(exe, src, [*guard, "--lock", future, "--library", other], "E_REVISION")
    other_flags = ["--lock", changed, "--library", other]
    reviewed, = review(exe, other, entry, expected=["implementation-changed"])
    alternate = home / "alternate.obc"
    run(exe, "build", src, alternate, *other_flags, "--expect-inputs", reviewed["candidateInputKey"])
    assert run(exe, "run", alternate) == "8"
    for mode in modes.values():
        rejected(exe, src, [*guard, *other_flags, *mode], "E_INPUT_LOCK", changed)

    # The lock also fixes aliases even when package bytes stay identical.
    alias = home / "alias.lock"
    run(exe, "lock", alias, candidate, "M", "B")
    rejected(exe, src, ["--lock", alias, "--library", candidate, *guard], "E_INPUT_LOCK", alias)
    for malformed in ("v2" + key[2:], key[:-1], key + "0", key.replace(".", "_", 1),
                      key[:67] + "_" + key[68:], key[:3] + "z" + key[4:], key[:-1] + "Z"):
        rejected(exe, src, [*flags, "--expect-inputs", malformed], "E_ARGUMENT")
    for args in (guard, [*flags, "--expect-inputs"], [*flags, *guard, *guard]):
        rejected(exe, src, args, "E_ARGUMENT")

    # The review hashes source text after BOM handling. Unlike a path, an
    # otherwise harmless change to text must invalidate the original key.
    saved = src.read_bytes()
    src.write_bytes(b"\xef\xbb\xbf" + saved)
    assert inspect(exe, src, *flags, *guard)["sha256"] == outputs["host"]
    src.write_bytes(saved + b"\n")
    assert run(exe, "run", src, *flags) == "7"
    rejected(exe, src, [*flags, *guard], "E_INPUT_SOURCE", src)
    same_path = consumer(home, "앱", main("A::처리(7) + 2") + chip, base, old)
    assert entry == same_path
    for mode in modes.values():
        rejected(exe, src, [*mode, *flags, *guard], "E_INPUT_SOURCE", src)
    prior = home / "host.obc"
    run(exe, "build", src, prior, *flags, *guard, error="E_INPUT_SOURCE")
    assert digest(prior) == outputs["host"]
    updated, = review(exe, candidate, entry, expected=["checked"])
    assert updated["candidateInputKey"] != key
    new = home / "edited.obc"
    run(exe, "build", src, new, *flags, "--expect-inputs", updated["candidateInputKey"])
    assert run(exe, "run", new) == "9"
    print(f"빌드 입력 · {len(modes)}개 경로에서 앱 교체와 다른 판본 쌍 거절, 재검토 후 7·8·9 구분")
    if probe:
        print("한 번 읽기 · 사전 검사와 제작, 재사용과 전체 검사에서 앱·잠금·패키지 각 1회")
    if qemu:
        print("기기 입력 대조 · 일반 부팅과 작업 부팅에서 각각 7 확인")
    if previous:
        print(f"직전판 대조 · 일반 제작과 입력 지정 제작의 출력 {len(outputs)}개 일치")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--fault-exe", type=Path)
    parser.add_argument("--qemu", type=Path)
    parser.add_argument("--previous", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as folder:
        suite(args.exe.resolve(strict=True), Path(folder),
              args.fault_exe.resolve(strict=True) if args.fault_exe else None,
              args.qemu.resolve(strict=True) if args.qemu else None,
              args.previous.resolve(strict=True) if args.previous else None)
