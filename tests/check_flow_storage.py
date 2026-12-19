"""Preserve per-path initialization and compare preparation at identical inputs."""
import argparse
import json
from pathlib import Path
from shutil import copyfile
from tempfile import TemporaryDirectory

from check_document_scale import low_budget
from check_local_scale import device, handled_program, handled_steps
from check_preparation import sample, rejection
from check_refactor import digest, run
from test_bytecode import body, seal, instruction as ins, NUMBER, RETURN, END
from test_channels import fn, prog


def paths(exe, root):
    # Independent of the compiler. The extra jump targets make sparse
    # storage profitable even for a fixture with one-byte operands.
    image = root / "paths.obc"
    start = 32
    prefix = [ins(10, 0, pc + 1) for pc in range(start)]

    def probe(code, valid, iterators=0):
        image.write_bytes(seal(body(*prefix, *code, locals_=[1] * 127, iterators=iterators)))
        if valid:
            run(exe, "check", image)
            assert run(exe, "run", image) == "37"
        else:
            for action in ("check", "run"):
                rejection(exe, action, image, error="E_OBC")

    for slot in (0, 31, 32, 63, 64, 95, 96, 126):
        neighbor = slot - 1 if slot % 32 else slot + 1
        # Each path writes exactly one slot. A store to the neighbor
        # immediately before the load never initializes the requested bit.
        # The worklist can visit the join before it sees the missing store.
        for mask in range(8):
            code = [ins(1, 3, 1), ins(11, 3, start + 2, start + 5, start + 8)]
            for edge in range(3):
                dest = slot if mask & (1 << edge) else neighbor
                code.extend([NUMBER, ins(3, 1, dest), ins(10, 0, start + 11)])
            code.extend([NUMBER, ins(3, 1, neighbor), ins(2, 1, slot), RETURN, END])
            probe(code, mask == 7)
        probe([NUMBER, ins(3, 1, slot), ins(2, 1, slot), RETURN, END], True)

    for initialized in (False, True):
        # The body writes 96 but the loop need not run even once.
        code = [NUMBER, ins(3, 1, 96 if initialized else 97), NUMBER, ins(15, 1, 0),
                ins(0, 0), ins(16, 1, 0, 0, start + 9), NUMBER, ins(3, 1, 96),
                ins(10, 0, start + 4), ins(2, 1, 96), RETURN, END]
        probe(code, initialized, 1)
    probe([ins(16, 1, 0, 0, start + 1), NUMBER, RETURN, END], False, 1)


def channels(exe, root):
    # Both endpoints remain live across many joins. A constrained channel
    # also needs the complete initialization masks while executing the image.
    lines = handled_steps(range(64), failure="return ok(false)")
    lines += ["const permission value:propagate(channel.arm(rx))",
              "const sent value:propagate(channel.send(tx,acc=64))", "return channel.receive(rx)"]
    src, image = root / "live.omni", root / "live.obc"
    src.write_bytes(prog(lines).encode())
    run(exe, "build", src, image)
    for path in (src, image):
        assert run(exe, "run", path, "--channel-bytes", 4096) == "성공(참)"
        assert run(exe, "run", path, "--channel-bytes", 0) == "실패(no_space)"


def divided(count, parts):
    assert count % parts == 0
    code = fn(1, "main", [], "integer", ["return " + "+".join(f"Set{p}::subtotal()" for p in range(parts))])
    for p in range(parts):
        steps = handled_steps(range(p * count // parts, (p + 1) * count // parts))
        code += fn(p + 2, f"subtotal module:Set{p} visibility:public", [], "integer", steps + ["return acc"])
    return code


def scale(exe, root, count, parts, previous, qemu):
    src = root / f"test{count}p{parts}.omni"
    src.write_bytes((handled_program(count) if parts == 1 else divided(count, parts)).encode())
    before = digest(src)
    stats = []
    for tool in ([previous, exe] if previous else [exe]):
        old = tool == previous
        image = src.with_suffix(".obc")
        # Use the very same filenames on both runs, including the image.
        expanded = old and count == 4608 and parts == 1
        if expanded:
            sample(tool, root, "run", src, refuse=True)
            sample(tool, root, "build", src, image, refuse=True)
            assert not image.exists()
        value, direct, process = sample(tool, root, "run", src, expanded=expanded)
        size, build, _ = sample(tool, root, "build", src, image, expanded=expanded)
        loaded, load, _ = sample(tool, root, "run", image)
        assert digest(src) == before and value == loaded == count and size == image.stat().st_size
        assert direct["runPeakBytes"] == load["runPeakBytes"]
        stats.append(dict(direct=direct["buildPeakBytes"], build=build["buildPeakBytes"],
                          load=load["buildPeakBytes"], run=load["runPeakBytes"], process=process))
        if old:
            reference = image.rename(image.with_suffix(".old"))
    if previous:
        assert reference.read_bytes() == image.read_bytes()
        assert stats[0]["run"] == stats[1]["run"]
        for key in ("direct", "build", "load"):
            assert stats[0][key] > stats[1][key], (key, stats)
        print(json.dumps(dict(count=count, parts=parts, sourceBytes=src.stat().st_size,
                              imageBytes=size, previous=stats[0], current=stats[1])))
    if count == 512:
        device(exe, src, qemu, count)
    elif parts == 1:
        low_budget(exe, src, image)
        assert run(exe, "run", image) == str(count)


def media(exe, previous, root):
    # Use the real locked library and independent success and failure oracles.
    from check_binary_stream import APPS, LOCK, LIB, maps, audio, check_case
    from windows_memory import measure

    for name, cases in (("지형", maps), ("녹음", audio)):
        src = APPS / (name + ".omni")
        image = root / (name + ".obc")
        stats, reports = [], []
        for tool in (previous, exe):
            code, _, err, _ = measure(root, tool, ["--memory-stats", "build", src, image,
                                                   "--lock", LOCK, "--library", LIB])
            assert not code, err
            stats.append(json.loads(err)["buildPeakBytes"])
            reports.append([check_case(tool, image, root / "input.bin", raw, expected)
                            for raw, expected in cases()])
            if tool == previous:
                reference = image.rename(image.with_suffix(".old"))
        assert reports[0] == reports[1] and image.read_bytes() == reference.read_bytes()
        print(name, len(reports[0]), image.stat().st_size, stats)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--previous", type=Path, help="8333baa executable for paired comparisons")
    cli.add_argument("--qemu", type=Path)
    args = cli.parse_args()
    device_vm = args.qemu.resolve(strict=True) if args.qemu else None
    with TemporaryDirectory() as folder:
        work = Path(folder)
        runner = args.exe.resolve(strict=True)
        prior = None
        if args.previous:
            prior = copyfile(args.previous, work / "old.exe")
            runner = copyfile(runner, work / "new.exe")
            comparison = work / "previous"
            comparison.mkdir()
            paths(prior, comparison)
            channels(prior, comparison)
            media(runner, prior, work)
        paths(runner, work)
        channels(runner, work)
        for n, parts in ((512, 1), (4608, 1), (4608, 8)):
            scale(runner, work, n, parts, prior, device_vm)
    print("초기화 검사 · 분기·반복과 채널 보존, 기본 예산에서 결과 4,608개와 8개 모듈, " +
          ("가상 기기에서 512개 실행" if device_vm else "기기 변환 확인, 기기 실행 미검증"))
