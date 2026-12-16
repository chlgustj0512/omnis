"""Hold reachable computation fixed while crossing the current document limit."""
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


def measure(exe, path, args, total, expected):
    image = path.with_suffix(".obc")
    preview = subprocess.run([exe, "check-target", path, *args, "--json"], capture_output=True, timeout=120)
    assert not preview.stderr and not image.exists(), preview
    report = json.loads(preview.stdout)
    actual = subprocess.run([exe, "--memory-stats", "build", path, image, *args], capture_output=True, timeout=120)
    lines = actual.stderr.decode().splitlines()
    memory = json.loads(lines.pop())
    assert memory["format"] == "omnis-memory/1" and memory["runsStarted"] == 0
    assert preview.returncode == actual.returncode, (report, lines)
    if actual.returncode:
        assert total > 4096 and actual.returncode == 3 and not image.exists(), (total, lines)
        assert "E_RESOURCE" in lines[0] and "문장 수" in lines[0] and not actual.stdout
        assert not report["buildable"] and report["error"]["code"] == "E_RESOURCE"
        assert report["error"]["message"] in lines[0]
        value = "E_RESOURCE"
    else:
        assert not lines and report["buildable"] and report["sha256"] == digest(image)
        value = run(exe, "run", image)
        assert value == str(expected)
    return dict(result=value, buildPeakBytes=memory["buildPeakBytes"])


def isolate(exe, home, original, changed):
    # A symmetric sum cannot distinguish a swap. Give Bravo double weight.
    folder = home / (changed or "baseline")
    folder.mkdir()
    entry = fn(1, "main", [], "integer", ["const a value:0", "return Alpha::f1() + 2 * Bravo::f1()"])
    single = "".join(tree(name, 1 + i*SIZE, changed) for i, name in enumerate(MODULES))
    assert len((entry + single).splitlines()) == 4096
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
    measure(exe, path, link, 4096, expected)
    plain = folder / "single.omni"
    plain.write_bytes((entry + single).encode())
    measure(exe, plain, [], 4096, expected)
    print(json.dumps(dict(changed=changed or "neither", single=expected, linked=expected)), flush=True)


def probe(exe, home):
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
            row[name] = measure(exe, path, args, total, len(MODULES) * (SIZE - SIZE//2))
            assert digest(path) == before
        print(json.dumps(row), flush=True)
    for changed in (None, *MODULES):
        isolate(exe, home, link, changed)
    assert all(digest(p) == sha for p, sha in original.items())


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("--exe", type=Path, required=True)
    args = cli.parse_args()
    with TemporaryDirectory() as folder:
        probe(args.exe.resolve(strict=True), Path(folder))
