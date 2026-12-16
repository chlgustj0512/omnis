"""Compare single and linked application builds across the former 4096-row boundary."""
import argparse
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from check_refactor import digest, nodes, read, run
from check_target import inspect
from source_fixture import pin
from test_channels import fn

SIZE = 682
MODULES = ("Alpha", "Bravo")


def tree(module, offset, changed=None):
    # All functions are called. A balanced tree keeps call depth independent
    # of the document-size limit and intentionally reuses names across modules.
    lines = []
    for n in range(1, SIZE+1):
        ident = n + offset
        values = [f"f{k}()" for k in (2*n, 2*n+1) if k <= SIZE]
        result = " + ".join(values) or ("2" if module == changed and n == SIZE else "1")
        lines.append(f"{ident} function f{n} module:{module} visibility:public\n"
                     f"{ident}-1 output integer\n{ident}-2 return {result}\n")
    return "".join(lines)


def assemble(exe, home, changed=None):
    lock = home / "prog.lock"
    libraries, bindings = [], []
    for module in MODULES:
        raw = home / (module + ".omni")
        raw.write_bytes(pin(tree(module, 0, changed), module, 0, True).encode())
        library = raw.with_suffix(".ons")
        run(exe, "pack", library, raw)
        bindings.extend([library, module, module])
        libraries.extend(["--library", library])
    run(exe, "lock", lock, *bindings)
    return ["--lock", lock, *libraries]


def measure(exe, path, args, total, expected, previous=None):
    image = path.with_suffix(".obc")
    preview = subprocess.run([exe, "check-target", path, *args, "--json"], capture_output=True, timeout=120)
    assert not preview.stderr and not image.exists(), preview
    report = json.loads(preview.stdout)
    actual = subprocess.run([exe, "--memory-stats", "build", path, image, *args, "--stats"], capture_output=True, timeout=120)
    lines = actual.stderr.decode().splitlines()
    memory = json.loads(lines.pop())
    assert memory["format"] == "omnis-memory/1" and memory["runsStarted"] == 0
    assert preview.returncode == actual.returncode, (report, lines)
    assert not actual.returncode and not lines and report["buildable"], (report, lines)
    assert report["sha256"] == digest(image)
    value = run(exe, "run", image)
    assert value == str(expected)
    stats = json.loads(actual.stdout)
    assert stats["keptLocations"] == total and stats["keptFunctions"] == 2 * SIZE + 1
    row = dict(result=value, buildPeakBytes=memory["buildPeakBytes"],
               statementChecks=stats["statementChecks"], functionChecks=stats["functionChecks"],
               checkPasses=stats["checkPasses"], bodyChecks=stats["bodyChecks"],
               reusedBodies=stats["reusedBodies"], reusedUnits=stats["reusedUnits"],
               reusedRows=stats["reusedRows"])
    assert row["bodyChecks"] == 2 * SIZE + 1
    assert row["reusedBodies"] == (2 * SIZE if args else 0)
    assert row["reusedUnits"] == args.count("--library")
    assert row["reusedRows"] == row["reusedBodies"] * 3
    assert row["statementChecks"] >= total and row["functionChecks"] >= 2*SIZE + 1
    if previous:
        old = path.with_suffix(".prior.obc")
        baseline = subprocess.run([previous, "--memory-stats", "build", path, old, *args, "--stats"],
                                  capture_output=True, timeout=120)
        lines = baseline.stderr.decode().splitlines()
        row["previousPeakBytes"] = json.loads(lines.pop())["buildPeakBytes"]
        if baseline.returncode:
            assert total > 4096 and baseline.returncode == 3 and not old.exists(), (total, lines)
            assert "E_RESOURCE" in lines[0] and "문장 수" in lines[0] and not baseline.stdout
            row["previous"] = "E_RESOURCE"
        else:
            assert not lines and digest(old) == digest(image)
            row["previous"] = "same bytes"
    return row


def isolate(exe, home, original, changed):
    # A symmetric sum cannot distinguish a swap. Give Bravo double weight.
    folder = home / (changed or "baseline")
    folder.mkdir()
    entry = fn(1, "main", [], "integer", ["const a value:0", "const b value:0",
                                          "return Alpha::f1() + 2 * Bravo::f1()"])
    single = "".join(tree(name, 1 + i*SIZE, changed) for i, name in enumerate(MODULES))
    assert len((entry + single).splitlines()) == 4097
    link = assemble(exe, folder, changed) if changed else original
    path = folder / "linked.omni"
    path.write_bytes(entry.encode())
    if changed:
        for module in MODULES:
            before, after = [nodes(read(parent / (module + ".ons"))) for parent in (home, folder)]
            assert before.keys() == after.keys()
            assert sum(before[k] != after[k] for k in before) == int(module == changed)
        stale = [*original[:2], *link[2:]]
        inspect(exe, path, *stale, error="E_REVISION")
        image = folder / "stale.obc"
        run(exe, "build", path, image, *stale, error="E_REVISION")
        assert not image.exists()
    expected = 3 * (SIZE - SIZE//2) + {None: 0, "Alpha": 1, "Bravo": 2}[changed]
    linked = measure(exe, path, link, 4097, expected)
    plain = folder / "single.omni"
    plain.write_bytes((entry + single).encode())
    one = measure(exe, plain, [], 4097, expected)
    print(json.dumps(dict(changed=changed or "neither", single=one, linked=linked)), flush=True)
    return plain, expected


def probe(exe, home, previous=None):
    link = assemble(exe, home)
    single = "".join(tree(name, 1 + i*SIZE) for i, name in enumerate(MODULES))
    original = {p: digest(p) for p in home.iterdir()}
    for extra in range(3):
        padding = ["const a value:0", "const b value:0"][:extra]
        entry = fn(1, "main", [], "integer", padding + ["return Alpha::f1() + Bravo::f1()"])
        total = len((entry + single).splitlines())
        assert total == 4095 + extra
        row = {"statements": total}
        for name, suffix, args in [("single", single, []), ("linked", "", link)]:
            path = home / f"{name}{total}.omni"
            path.write_bytes((entry + suffix).encode())
            before = digest(path)
            row[name] = measure(exe, path, args, total, len(MODULES) * (SIZE - SIZE//2), previous)
            assert digest(path) == before
        print(json.dumps(row), flush=True)
    variants = [isolate(exe, home, link, c) for c in (None, *MODULES)]
    # This path reuses lowering of single-file revisions only. It is separate
    # from the per-process checkPasses counts for locked packages above.
    variants.append(variants[-1])
    rows = run(exe, "run-revisions", "main", *(path for path, _ in variants))
    history = [json.loads(line) for line in rows.splitlines() if line.strip()]
    assert [r["value"] for r in history] == [str(v) for _, v in variants]
    assert all(r["lowered"] + r["reused"] == 2*SIZE + 1 for r in history)
    print(json.dumps({"lowered": [r["lowered"] for r in history],
                      "reused": [r["reused"] for r in history]}), flush=True)
    assert all(digest(p) == sha for p, sha in original.items())


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    cli.add_argument("--previous", type=Path)
    args = cli.parse_args()
    with TemporaryDirectory() as folder:
        probe(args.exe.resolve(strict=True), Path(folder), args.previous.resolve(strict=True) if args.previous else None)
