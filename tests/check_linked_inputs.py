"""Check input edits across same-named, same-output packages and real tasks."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_call_inputs import channel, child
from check_common_semantics import FILE, ICOUNT, TARGET, TRACE, guest, ok, options, pack
from check_fold_refactor import reject
from check_reader_handoff import DATA
from check_refactor import ROOT, Suite, digest, named, nodes, read, refactor, run, sub
from check_task_file_refactor import program
from check_task_states import symbol
from check_workspace import tree
from source_fixture import fixed_id, pin
from test_channels import fn


def workspace(suite):
    # Both packages export Read::leaf with the very same behavior. Each
    # application imports both of them, under different aliases.
    root = suite.home / "apps"
    root.mkdir()
    args = [(f"p{i}", "unsigned<8>" if i in (0, 13) else "integer") for i in range(14)]
    leaf = fn(1, "leaf module:Read visibility:public",
              args + [("src", "file.source"), ("dst", "file.receiver")],
              "result<file.reader,file.error>", [
                  "const r value:propagate(file.open_read(src))",
                  "const local value:propagate(file.open_read(src))",
                  "const base value:integer.widen(p0) + integer.widen(p13)",
                  "const sample value:propagate(file.byte_at(r,base))",
                  "return file.move_read(r,dst)"])
    for name in ("left", "right"):
        source = suite.home / f"{name}.omni"
        source.write_bytes(pin(leaf, name, 0, True).encode())
        run(suite.exe, "pack", root / f"{name}.ons", source)
    pairs = ",".join(f"p{i}:{2 if i == 13 else i+1}" for i in reversed(range(14)))
    body = "7 function" + program().split("7 function", 1)[1]
    for name, alias in [("main", "A"), ("second", "C")]:
        app = root / f"{name}.omni"
        call = f"{alias}::leaf(dst:dst,{pairs},src:src)"
        app.write_bytes((body.replace("leaf(src:src,dst:dst)", call) +
                         fn(10, "noop", [], "integer", ["return 4"])).encode())
        run(suite.exe, "lock", app.with_suffix(".lock"), root/"left.ons", "Read", alias,
            root/"right.ons", "Read", "B")
    return root


def machine(suite, folder, app, expected, memory, qemu, trial, left="left.ons"):
    # Rebuild from the published copy. The preview itself never runs a guest.
    image = suite.home / f"{trial}-{folder.name}-{app}.elf"
    path = folder/app
    info = json.loads(run(suite.exe, "build", path, image, TARGET, FILE, "main", TRACE,
                          "--lock", path.with_suffix(".lock"), "--library", folder/"right.ons",
                          "--library", folder/left))
    assert expected == [dict(entry="main", mode=FILE, sha256=digest(image), bytes=image.stat().st_size)]
    if qemu:
        answer, _ = guest(qemu, image, options(memory))
        assert answer == ok(13, symbol(info, "stack")), answer


def linked(suite, qemu):
    root = workspace(suite)
    baseline = tree(root)
    original = read(root/"left.ons")
    target = named(original, "leaf")
    entry = target["id"]
    assert entry == fixed_id("left/0/1") and entry != named(read(root/"right.ons"), "leaf")["id"]
    source = root/"main.omni"
    cases = ["--workspace", root, "--task-file", "src", DATA, "--task-case", "main", "file:src",
             "--app-task-case", "second.omni", "main", "file:src", "--usage"]
    order = ["dst", *(f"p{i}" for i in reversed(range(14))), "src"]
    reorder = [source, "signature", "A::leaf", "worker", "--order", *order]
    bundle = [source, "bundle", f"A::{entry}", "Pair0", "worker", "--fields", "p13", "p0"]
    memory = suite.home/"guest.bin"
    pack(DATA, memory)
    for i, command in enumerate([reorder, bundle]):
        args = [*command, *cases, "--require-virt"]
        preview = json.loads(run(*suite.tool, *args))
        dest, report = suite.edit(f"saved{i}", *args, "--expect", preview["basis"])
        assert tree(root) == baseline
        assert set(report["changed"]) == {"left.ons", "main.lock", "second.lock"}
        assert all((root/f).read_bytes() == (dest/f).read_bytes()
                   for f in ("main.omni", "second.omni", "right.ons"))
        change = report["change"]
        assert change["packageId"] == original["packageId"] and change["sourceFile"] == "left.ons"
        assert change["functionId"] == entry and change["sourceRevision"] == original["revision"]
        assert change["taskChecks"] == dict(apps=["main.omni", "second.omni"], functions=[entry])
        doc = read(dest/"left.ons")
        before = sub(original, target)
        wrapper = sub(doc, nodes(doc)[entry])
        helper = named(doc, "worker")
        body = sub(doc, helper)
        assert helper["id"] == change["helperId"] and helper["attributes"]["visibility"] == "package"
        assert before[:17] == wrapper[:17] and wrapper[-1]["attributes"]["value"][:2] == ["call", helper["id"]]
        assert [r["id"] for r in body[-5:]] == [r["id"] for r in before[17:]]
        if i == 0:
            assert [r["attributes"]["name"] for r in body[:16]] == order
        else:
            assert change["fields"] == ["p0", "p13"] and len(body) == 21
        builds = report["virtBuilds"]
        assert not builds["guestExecuted"]
        for name, results in [("main.omni", report["results"]), ("second.omni", report["consumers"]["second.omni"])]:
            assert [r["quantum"] for r in results] == [32, 1]
            for row in results:
                files = row["tasks"]["files"]
                assert (files["reads"], files["moves"], row["value"]) == (2, 1, '성공(성공("stack"))')
            for phase, folder in [("before", root), ("after", dest)]:
                machine(suite, folder, name, builds[phase][name], memory, qemu, i)
        if i == 0:
            suite.edit("removed-gate", *command, *cases, "--expect", preview["basis"], error="E_STALE")

    # The second edit must use the new helper, new lock, sites and guest build.
    dest, sequence = suite.edit("combined", *reorder, "--then", "bundle", "A::worker", "Pair0",
                                "packed", "--fields", "p0", "p13", *cases, "--require-virt")
    first, second = sequence["steps"]
    assert first["after"] == second["before"]
    assert first["virtBuilds"]["after"] == second["virtBuilds"]["before"]
    assert first["change"]["helperId"] == second["change"]["functionId"]
    assert second["change"]["fields"] == ["p13", "p0"]
    assert set(sequence["changed"]) == {"left.ons", "main.lock", "second.lock"}
    for name in ("main.omni", "second.omni"):
        machine(suite, dest, name, second["virtBuilds"]["after"][name], memory, qemu, 2)

    # A retained app exercises its original task, never evidence for the new implementation.
    held, report = suite.edit("held", *reorder, *cases, "--require-virt", "--keep-app", "second.omni")
    assert report["change"]["taskChecks"] == dict(apps=["main.omni"], functions=[entry])
    assert report["virtBuilds"]["before"]["second.omni"] == report["virtBuilds"]["after"]["second.omni"]
    kept = next(link for link in report["appBindings"]["second.omni"]["imports"] if link["alias"] == "C")
    assert kept["revision"] == original["revision"] and kept["file"] != "left.ons"
    assert (held / kept["file"]).read_bytes() == (root / "left.ons").read_bytes()
    for name, file in (("main.omni", "left.ons"), ("second.omni", kept["file"])):
        machine(suite, held, name, report["virtBuilds"]["after"][name], memory, qemu, 3, file)

    # Host support does not imply a portable representation of a file grant.
    grants = [source, "bundle", "A::leaf", "Grants", "--fields", "src", "dst", *cases]
    suite.edit("host-only", *grants)
    suite.edit("device-refusal", *grants, "--require-virt", error="E_VIRT_CHANNEL")
    suite.edit("missing", *reorder, *cases[:8], "--app-case", "second.omni", "noop", error="E_EFFECT")
    assert tree(root) == baseline
    # Deliberately run the other package in the second application. The same
    # value, reads and ownership history in a different unit do not cover A.
    peer = root/"second.omni"
    peer.write_bytes(peer.read_bytes().replace(b"C::leaf", b"B::leaf"))
    wrong = tree(root)
    assert wrong != baseline
    suite.edit("not-exercised", *reorder, *cases, error="E_COVERAGE")
    assert tree(root) == wrong
    standalone_task(suite, source, order, memory, qemu)


def standalone_task(suite, app, order, memory, qemu):
    # The opened file crosses a task boundary both in module 0 (standalone)
    # and in an imported module. Do not borrow coverage from the other run.
    root = suite.home/"dual"
    root.mkdir()
    source = root/app.name
    source.write_bytes(app.read_bytes())
    helper = suite.home/"direct.omni"
    helper.write_bytes((suite.home/"left.omni").read_bytes() + app.read_bytes().replace(b"A::leaf", b"Read::leaf"))
    lib = root/"local.ons"
    run(suite.exe, "pack", lib, helper)
    run(suite.exe, "lock", source.with_suffix(".lock"), lib, "Read", "A")
    before = tree(root)
    args = [source, "signature", "A::leaf", "worker", "--order", *order, "--workspace", root,
            "--task-file", "src", DATA, "--task-case", "main", "file:src", "--app-task-case", lib.name]
    suite.edit("missing-file", *args, "noop", error="E_EFFECT")
    dest, report = suite.edit("dual-task", *args, "main", "file:src", "--require-virt", "--usage")
    checks = report["change"]["taskChecks"]
    assert checks["apps"] == [lib.name, app.name] and named(read(lib), "leaf")["id"] in checks["functions"]
    for rows in (report["results"], report["consumers"][lib.name]):
        assert len(rows) == 2
        for row in rows:
            assert row["value"] == '성공(성공("stack"))' and row["tasks"]["files"]["moves"] == 1
    image = suite.home/"direct.elf"
    info = json.loads(run(suite.exe, "build", dest/lib.name, image, TARGET, FILE, "main", TRACE))
    assert digest(image) == report["virtBuilds"]["after"][lib.name][0]["sha256"]
    if qemu:
        answer, _ = guest(qemu, image, options(memory))
        assert answer == ok(13, symbol(info, "stack")), answer
    assert tree(root) == before


def scope_tests(suite):
    root = suite.home/"twins"
    root.mkdir()
    lib = fn(1, "sum0 module:Read visibility:public", [(n, "integer") for n in "xyz"],
             "integer", ["return x+y+z"])
    for name in ("west", "east"):
        src = suite.home/f"{name}.omni"
        src.write_bytes(pin(lib, name, 0, True).encode())
        run(suite.exe, "pack", root/f"{name}.ons", src)
    src = root/"main.omni"
    src.write_bytes(fn(1, "main", [], "integer",
                       ["return A::sum0(x:7,y:9,z:0)+B::sum0(x:9,y:7,z:0)"]).encode())
    run(suite.exe, "lock", src.with_suffix(".lock"), root/"west.ons", "Read", "A",
        root/"east.ons", "Read", "B")
    cases = ["--workspace", root, "--case", "main"]
    reorder = [src, "signature", "A::sum0", "helper", "--order", "y", "x", "z", *cases]
    group = [src, "bundle", "A::sum0", "Pair0", "helper", "--fields", "x", "y", *cases]
    baseline = tree(root)
    _, report = suite.edit("good", *reorder)
    assert report["results"][0]["value"] == "32" and set(report["changed"]) == {"west.ons", "main.lock"}
    assert not report["consumers"]
    case = ["Read::sum0", 11, 5, 1]
    _, direct = suite.edit("standalone", *reorder, "--app-case", "west.ons", *case)
    assert direct["consumers"]["west.ons"][0]["value"] == "17"
    suite.edit("other-package", *reorder, "--app-case", "east.ons", *case, error="E_CASE")

    # Each injected error produces the correct numerical answer on this case.
    class WrongPackage(refactor.Project):
        def subject(self, value=False):
            self.a.target = "B::sum0"
            try:
                return super().subject(value)
            finally:
                self.a.target = "A::sum0"

    class WrongInputs(refactor.Project):
        def edit_function(self, previous=None):
            self.a.order = ["x", "z", "y"]
            self.a.fields = ["y", "z"]
            return super().edit_function(previous)

    class WrongBody(refactor.Project):
        def write(self, file, doc):
            sub(doc, named(doc, "helper"))[-1]["attributes"]["value"] = ["integer", "16"]
            return super().write(file, doc)

    class WrongLink(refactor.Project):
        def relock(self, name, links):
            return super().relock(name, {"A": dict(links["B"], alias="A"), "B": dict(links["A"], alias="B")})

    for command in (reorder, group):
        for mutant in (WrongPackage, WrongInputs, WrongBody, WrongLink):
            reject(suite, mutant, command, "E_SCOPE")
            assert tree(root) == baseline


def package(suite, code, label):
    src = suite.home/f"{label}.omni"
    src.write_bytes(pin(code, label, 0, True).encode())
    path = src.with_suffix(".ons")
    run(suite.exe, "pack", path, src)
    return path


def tasks(suite, qemu):
    order = ["h", "w", "n", *(f"p{i}" for i in reversed(range(13)))]
    for i, (value, first, result) in enumerate([("none", False, 413), ("some(0)", True, 423),
                                                ("some(33)", True, 456)]):
        label = f"child{i}"
        source = package(suite, child(value, first), label)
        dest, report = suite.edit("out"+label, source, "signature", "take0", "worker",
                                  "--order", *order, "--task-case", "main", "--require-virt")
        entry = fixed_id(f"{label}/0/4-3")
        old, new = read(source), read(dest/source.name)
        change = report["change"]
        assert change["launchSites"] == [entry] and nodes(old)[entry] == nodes(new)[entry]
        assert change["taskChecks"]["functions"] == sorted(named(old, n)["id"] for n in ("take0", "main"))
        assert [r["value"] for r in report["results"]] == [f"성공(성공({result}))"] * 2
        image = source.with_suffix(".elf")
        run(suite.exe, "build", dest/source.name, image, TARGET, "--task", "main", TRACE)
        assert digest(image) == report["virtBuilds"]["after"][source.name][0]["sha256"]
        if qemu:
            answer, _ = guest(qemu, image, ICOUNT)
            assert answer == ok(8, result), answer

    # The child fails before the arithmetic. The outer task still succeeds.
    code = child("some(33)", True).replace("ok(99)", 'err("broken")')
    source = package(suite, code, "failure")
    dest, report = suite.edit("failed-child", source, "signature", "take0", "worker",
                              "--order", *order, "--task-case", "main", "--require-virt")
    assert [r["value"] for r in report["results"]] == ['성공(실패(실행실패("task")))'] * 2
    for phase, path in [("before", source), ("after", dest/source.name)]:
        image = suite.home/f"failed-{phase}.elf"
        info = json.loads(run(suite.exe, "build", path, image, TARGET, "--task", "main", TRACE))
        assert digest(image) == report["virtBuilds"][phase][source.name][0]["sha256"]
        if qemu:
            answer, _ = guest(qemu, image, ICOUNT)
            assert answer == f'FAIL 08 EXEC TEXT {symbol(info, "task"):016x}', answer

    # Same return value, different actor sealing the channel at quantum one.
    source = package(suite, channel(), "sender")
    order = ["tx", *(f"p{i}" for i in range(15))]
    suite.edit("unsafe", source, "signature", "deliver", "worker", "--order", *order,
               "--task-case", "main", error="닫은 작업이 달라졌습니다")
    doc = read(source)
    edit = refactor.Edit(doc, named(doc, "deliver"))
    edit.signature("worker", order=order)
    candidate = suite.home/"unsafe.ons"
    candidate.write_bytes(refactor.serialize(doc))
    for path, closer in [(source, 1), (candidate, 0)]:
        image = path.with_suffix(".obc")
        run(suite.exe, "build", path, image)
        raw = run(suite.exe, "audit-tasks", image, "--review", "main", "--task-quantum", 1)
        events = list(map(json.loads, raw.splitlines()))
        assert events[-1]["value"] == "성공(참)"
        assert [r["actor"] for r in events if r["event"] == "seal"] == [closer]


def example(suite):
    folder = ROOT/"examples/files"
    source = folder/"읽기인계.omni"
    baseline = digest(source)
    args = [source, "signature", "준비", "내부준비", "--order", "받을곳", "원본",
            "--task-case", "주함수", "file:자료", "--task-file", "자료", folder/"인사.txt",
            "--require-virt", "--usage"]
    _, report = suite.edit("handoff", *args)
    assert [r["value"] for r in report["results"]] == ["성공(성공(있음(79)))"] * 2
    assert len(report["change"]["launchSites"]) == 1
    before, after = (report["usage"][phase][source.name]["samples"] for phase in ("before", "after"))
    if any(b["instructions"] < a["instructions"] for b, a in zip(before, after)):
        suite.edit("cost", *args, "--no-growth", error="E_GROWTH")
    assert digest(source) == baseline


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--qemu", type=Path)
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        suite = Suite(Path(tmp), args.exe.resolve())
        example(suite)
        scope_tests(suite)
        tasks(suite, args.qemu)
        linked(suite, args.qemu)
        print("작업 입력 편집 · 동명 패키지·입력·본문·별명 오수정 거절, 앱 2개, 자식 작업과 연결 닫기,",
              "판본 유지·패키지 단독 실행 포함 QEMU 부팅 18건" if args.qemu else "기기 실행 미검증")
