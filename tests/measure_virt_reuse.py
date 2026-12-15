"""Alternate two checked virt workloads. Times include starting and stopping QEMU."""
import argparse
import json
from pathlib import Path
from statistics import median
from subprocess import run as launch
from tempfile import TemporaryDirectory
from time import perf_counter_ns

from check_refactor import digest, run
from check_virt_channels import KEEP, REUSE, TARGET, TRACE, machine, ok
from check_virt_tasks import ICOUNT


def measure(exe, qemu, home, count, rounds):
    checksum = 0
    for i in range(count):
        checksum = (checksum * 257 + i % 256) % 65521
    result = {"runner": digest(exe), "qemu": digest(qemu), "count": count, "checksum": checksum}
    targets = {}
    for kind, src, field in (("renew", REUSE, "횟수"), ("keep", KEEP, "값")):
        template = src.read_text(encoding="utf8")
        assert template.count(f"{field}:256") == 1
        program = home / (kind + ".omni")
        program.write_bytes(template.replace(f"{field}:256", f"{field}:{count}").encode())
        assert run(exe, "run", program) == f"성공({checksum})"
        image = program.with_suffix(".elf")
        report = json.loads(run(exe, "build", program, image, TARGET, "--task", "주함수", TRACE))
        assert report["sha256"] == digest(image)
        lines, events = machine(qemu, image, 0)
        assert lines[0] == "OMNIS TASK 01 " + ok(8, checksum), lines
        assert len(lines) == 3 and lines[-1].startswith("OMNIS CHANNEL ")
        opened, tasks, accepted, hands, reads, parks = (int(s, 16) for s in lines[2].split()[2:])
        assert (accepted, hands, reads) == (0, count, count)
        assert opened == (count if kind == "renew" else 1) and tasks == opened + 1
        result[kind] = {"source": digest(program), "image": digest(image), "bytes": image.stat().st_size,
                        "opened": opened, "tasks": tasks, "parks": parks,
                        "ecalls": sum(not irq and code == 8 for irq, code, _ in events), "ms": []}
        targets[kind] = (image, lines)

    def boot(kind):
        image, expected = targets[kind]
        # No debug-log writes or compilation in the timed runs.
        command = [qemu, "-machine", "virt", "-accel", "tcg", "-m", "64M", "-smp", "1",
                   "-bios", "none", "-kernel", image.name, "-display", "none", "-monitor", "none",
                   "-serial", "stdio", "-nic", "none", "-no-reboot", *ICOUNT]
        start = perf_counter_ns()
        p = launch(command, cwd=home, input=b"", capture_output=True, timeout=30, check=True)
        elapsed = (perf_counter_ns() - start) / 1_000_000
        assert not p.stderr and p.stdout.decode("ascii").splitlines() == expected
        return round(elapsed, 3)

    for kind in targets:
        boot(kind)
    for index in range(rounds):
        for kind in (list(targets) if index % 2 == 0 else list(reversed(targets))):
            result[kind]["ms"].append(boot(kind))
    for kind in targets:
        result[kind]["medianMs"] = round(median(result[kind]["ms"]), 3)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe", required=True, type=Path)
    parser.add_argument("--qemu", required=True, type=Path)
    parser.add_argument("--count", type=int, default=256)
    parser.add_argument("--rounds", type=int, default=10)
    args = parser.parse_args()
    if not 1 <= args.count <= 4096 or args.rounds < 1:
        parser.error("count must be in 1..4096 and rounds positive")
    with TemporaryDirectory() as folder:
        print(json.dumps(measure(args.exe.resolve(strict=True), args.qemu.resolve(strict=True),
                                 Path(folder), args.count, args.rounds)))
