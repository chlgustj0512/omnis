"""Compare in-place input order with a forwarding entry, including task identity."""
import argparse
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from check_common_semantics import FILE, ICOUNT, TARGET, TRACE, guest, ok, options, pack
from check_fold_refactor import reject
from check_linked_inputs import channel, child, package
from check_refactor import ROOT, Suite, digest, named, read, refactor, run, sub
from check_target import inspect
from check_task_states import cancel_blocked
from check_virt_file import some
from check_workspace import tree
from source_fixture import pin
from test_channels import choose, fn, match


def compare(original, after, name, order, info):
    # The test does not call the editor's inverse or its slot-mapping logic.
    doc, actual = read(original), read(after)
    target = named(doc, name)
    arguments = sub(doc, target)[:len(order)]
    old = {r["attributes"]["name"]: r["id"] for r in arguments}
    assert len(old) == len(order) and list(old) != order
    assert info["orderedIds"] == [old[n] for n in order]
    for edge, key in zip(target["children"], order):
        edge["id"] = old[key]
    assert doc.pop("revision") != actual.pop("revision")
    assert doc == actual and not info["addedIds"] and info["preservedIds"] == len(doc["nodes"])


def counters(report, name):
    def observed(phase):
        usage = report["usage"][phase][name]
        return [(s["instructions"], s["gcPeakBytes"], s["collections"]) for s in usage["samples"]]
    assert observed("before") == observed("after")
    return observed("before")[0]


def machine(suite, qemu, path, report, phase, answer, *, blob=None, libraries=()):
    entry, mode = ("주함수", FILE) if blob else ("main", "--task")
    # This Windows QEMU build cannot open a non-ASCII kernel basename.
    label = "handoff" if blob else path.name
    image = suite.home/f"{phase}-{label}.elf"
    args = []
    if libraries:
        args = ["--lock", path.with_suffix(".lock")]
        for lib in libraries:
            args.extend(["--library", path.parent/lib])
    run(suite.exe, "build", path, image, TARGET, mode, entry, TRACE, *args)
    assert report["virtBuilds"][phase][path.name][0]["sha256"] == digest(image)
    if qemu:
        value, _ = guest(qemu, image, options(blob) if blob else ICOUNT)
        assert value == answer, (path.name, phase, value)
    return image


def measure(suite):
    """Optional local measurement. No timing threshold in the regression suite."""
    from itertools import permutations
    from statistics import median, quantiles
    folder = ROOT/"examples/files"
    src = package(suite, (folder/"읽기인계.omni").read_text("utf8"), "handoff")
    tail = ["--order", "받을곳", "원본", "--task-case", "주함수", "file:자료",
            "--task-file", "자료", folder/"인사.txt"]
    wrapper, _ = suite.edit("extra", src, "signature", "준비", "내부준비", *tail)
    direct, _ = suite.edit("only", src, "reorder", "준비", *tail)
    images = {}
    for label, path in [("original", src), ("signature", wrapper/src.name), ("reorder", direct/src.name)]:
        image = images[label] = path.with_suffix(".obc")
        run(suite.exe, "build", path, image)
    for quantum in (32, 1):
        times = {key: [] for key in images}
        costs = {key: set() for key in images}
        for order in list(permutations(images))*5:
            for key in order:
                r = json.loads(run(suite.exe, "audit-tasks", images[key], "--usage-files", "주함수",
                                   "--read-file", folder/"인사.txt", "--task-quantum", quantum))
                assert r["value"] == "성공(성공(있음(79)))" and r["quantum"] == quantum
                u = r["usage"]
                times[key].append(1e6*u["ticks"]/u["ticksPerSecond"])
                costs[key].add((u["instructions"], u["gcPeakBytes"], u["collections"]))
        for key, all_times in times.items():
            q1, q2, q3 = quantiles(all_times, n=4, method="inclusive")
            print(quantum, key, images[key].stat().st_size, sorted(costs[key]),
                  f"n={len(all_times)} µs {q1:.2f} / {q2:.2f} / {q3:.2f}")
        delta = [a-b for a, b in zip(times["reorder"], times["signature"], strict=True)]
        print(quantum, "reorder − signature µs", round(median(delta), 2),
              "faster", sum(t < 0 for t in delta), "tied", delta.count(0))


def example(suite, qemu):
    source = ROOT/"examples/files/읽기인계.omni"
    data = source.parent/"인사.txt"
    blob = suite.home/"file.bin"
    pack(data, blob)
    order = ["받을곳", "원본"]
    args = ["--order", *order, "--task-file", "자료", data, "--task-case", "주함수",
            "file:자료", "--require-virt", "--usage"]
    base = digest(source)
    wrapped = [source, "signature", "준비", "내부준비", *args]
    _, prior = suite.edit("wrapper", *wrapped)
    assert prior["change"]["canReorder"]
    command = [source, "reorder", "준비", *args, "--no-growth"]
    preview = json.loads(run(*suite.tool, *command, "--show"))
    dest, report = suite.edit("direct", *command, "--expect", preview["basis"])
    assert digest(source) == base
    observed = counters(report, source.name)
    assert [r["value"] for r in report["results"]] == ["성공(성공(있음(79)))"] * 2
    assert report["change"]["launchSites"] and not report["change"]["namedSites"]
    for sample in prior["change"]["bindingChecks"][source.name]:
        assert list(sample["accepted"].values()) == [1] and not sample["denied"]
    old = prior["usage"]["after"][source.name]["samples"][0]
    if old["instructions"] > observed[0]:
        suite.edit("cost", *wrapped, "--no-growth", error="reorder")
    for folder, phase in [(source.parent, "before"), (dest, "after")]:
        machine(suite, qemu, folder/source.name, report, phase,
                "OK 12 0000000000000000 000000000000004f", blob=blob)
    print(f'읽기 인계 · 원래 / 새 함수 경유 / 선언만 재배치 · 명령 {observed[0]} / '
          f'{old["instructions"]} / {observed[0]} · 관리 메모리 {observed[1]} / '
          f'{old["gcPeakBytes"]} / {observed[1]}')


def tasks(suite, qemu):
    rx = fn(1, "reader", [("rx", "channel.receive_end<unsigned<8>>"), ("v", "integer")],
            "result<option<unsigned<8>>,channel.error>", [
                "const x value:propagate(channel.receive(rx))", "return ok(some(x))"])
    cancel = rx+"2 function"+cancel_blocked().split("2 function", 1)[1].replace("rx:rx", "rx:rx,v:5")
    order = ["h", "w", "n", *(f"p{i}" for i in range(13))]
    full = child("some(0)", False)
    cases = [
        ("sender", channel(), "deliver", ["tx", *(f"p{i}" for i in range(15))], "성공(참)", ok(1, 1)),
        ("cancel", cancel, "reader", ["v", "rx"], "성공(실패(작업중단(취소)))", "FAIL 12 STOP cancelled"),
        ("normal", full, "take0", order, "성공(성공(423))", ok(8, 423)),
        ("limited", full.replace("10000", "1"), "take0", order,
         "성공(실패(작업중단(자원중단)))", "FAIL 08 STOP resource")]
    for label, program, name, names, value, expected in cases:
        source = package(suite, program, label)
        args = [source, "reorder", name, "--order", *names, "--task-case", "main",
                "--task-quantum", "1", "--task-quantum", "7", "--require-virt", "--no-growth"]
        dest, report = suite.edit(label+"-output", *args)
        compare(source, dest/source.name, name, names, report["change"])
        counters(report, source.name)
        assert [r["quantum"] for r in report["results"]] == [32, 1, 7]
        assert all(r["value"] == value for r in report["results"])
        for check, result in zip(report["change"]["bindingChecks"][source.name], report["results"], strict=True):
            assert check["arguments"] == len(names)
            assert check["rawSha256"] == result["tasks"]["historySha256"] != check["alignedSha256"]
        for path, phase in [(source, "before"), (dest/source.name, "after")]:
            machine(suite, qemu, path, report, phase, expected)
        if label == "sender":
            # Distinguish two equal answers when the closing actor differs.
            suite.edit("closer", source, "signature", name, "worker", *args[3:], error="닫은 작업이 달라졌습니다")
            for path in (source, dest/source.name):
                obc = path.with_suffix(".obc")
                run(suite.exe, "build", path, obc)
                rows = run(suite.exe, "audit-tasks", obc, "--review", "main", "--task-quantum", 1)
                assert [r["actor"] for r in map(json.loads, rows.splitlines()) if r["event"] == "seal"] == [1]
        if label == "normal":
            tamper(suite, args)
    invalid = package(suite, full.replace("10000", "-1"), "denied")
    suite.edit("denied", invalid, "reorder", "take0", "--order", *order,
               "--task-case", "main", error="E_COVERAGE")


def lookup(suite, qemu):
    # Reuse the same function for a hit, a miss, an error and a hit.
    # The digits must survive propagation, collection and a signature edit.
    source = (ROOT/"examples/collections/득점정정.omni").read_text("utf8")
    kind = "result<option<득점기록>,text>"
    miss = choose("n=2", "return ok(none)", 'return err("실패")')
    source += fn(3, "find0", [("n", "integer"), ("target0", "integer")], kind, [
        choose("n=target0", "return ok(some(주함수()))", miss.replace("@", "@-2-1"))])
    source += fn(4, "pass0", [("x", kind)], kind, ["const y value:propagate(x)", "return ok(y)"])
    hit = choose("(item.원본=[5,7]) and (item.정정=some([5,8]))", "return 1", "return 0")
    source += fn(5, "val0", [("n", "integer")], "integer", [
        "const a value:pass0(x:find0(n:n,target0:1))", "loop mode:times count:150\n@-1 const tmp value:[9,8]",
        match("a", [choose('e="실패"', "return 3", "return -1")], [some("v", hit, none="return 2")])])
    source += fn(6, "main", [], "integer", ["return 1000*val0(n:1)+100*val0(n:2)+10*val0(n:3)+val0(n:1)"])
    path = package(suite, source, "score0")
    saved = digest(path)
    tail = ["--order", "target0", "n", "--task-case", "main", "--require-virt"]
    suite.edit("blocked", path, "reorder", "find0", *tail, error="E_ENTRY")
    dest, report = suite.edit("split", path, "signature", "find0", "lookup0", *tail)
    old, new = read(path), read(dest/path.name)
    assert digest(path) == saved and {r["id"] for r in old["nodes"]} <= {r["id"] for r in new["nodes"]}
    for doc, name, order in ((old, "find0", ["n", "target0"]), (new, "find0", ["n", "target0"]),
                             (new, "lookup0", ["target0", "n"])):
        args = sub(doc, named(doc, name))[:2]
        assert [r["attributes"]["name"] for r in args] == order
    assert named(old, "find0")["id"] == named(new, "find0")["id"]
    for item, phase in [(path, "before"), (dest/path.name, "after")]:
        assert run(suite.exe, "run", item, "main") == "1231"
        machine(suite, qemu, item, report, phase, ok(0, 1231))


def tamper(suite, args):
    class Wrong(refactor.Project):
        def edit_function(self, previous=None):
            self.a.order[:2] = self.a.order[1::-1]
            return super().edit_function(previous)

    class Extra(refactor.Project):
        def write(self, file, doc):
            named(doc, "make0")["attributes"]["name"] = "other"
            return super().write(file, doc)

    reject(suite, Wrong, args, "E_SCOPE")
    reject(suite, Extra, args, "E_SCOPE")

    class Misbound(refactor.Project):
        # Keep the observed answer intact. Mutate only two input slots,
        # their values, or the budget of the same launch on each replay.
        def run(self, *cmd):
            raw = super().run(*cmd)
            if cmd[0] != "audit-tasks" or cmd[2] != "--review" or cmd[1].name != "after.obc":
                return raw
            with raw as stream:
                rows = [json.loads(line) for line in stream]
            inputs = [r for r in rows if r["event"] == "input" and r["ticket"] == 2]
            assert len(inputs) == 17 and inputs[-1]["parameter"] == -1
            if fault == "budget":
                inputs[-1]["dataSha256"] = "0"*64
            elif fault == "duplicate":
                inputs[0]["parameter"] = inputs[1]["parameter"]
            else:
                a, b = inputs[:2]
                assert a[fault] != b[fault]
                a[fault], b[fault] = b[fault], a[fault]
            return b"\n".join(json.dumps(row).encode() for row in rows)
    for fault in ("parameter", "dataSha256", "budget", "duplicate"):
        reject(suite, Misbound, args, "E_TASK_RESULT" if fault == "duplicate" else "E_TASK_CHANGE")


def ordinary(suite):
    args = [("x", "integer"), ("y", "integer")]
    for access in ("public", "package", "module", "standalone"):
        scope = "" if access == "standalone" else " module:Calc visibility:"+access
        worker = fn(1, "delta"+scope, args, "integer", ["return x-y"])
        entry = "" if not scope else " module:Calc visibility:public"
        main = fn(2, "main"+entry, [], "integer", ["return delta(x:12,y:delta(y:3,x:9))"])
        p = package(suite, worker+main, access)
        prefix = "Calc::" if scope else ""
        target = prefix+"delta"
        tail = ["--case", prefix+"main", "--no-growth"]
        command = [p, "reorder", target, "--order", "y", "x", *tail]
        if access != "module":
            # The package can itself be executed, independently of a lock.
            obc = p.with_suffix(".obc")
            run(suite.exe, "build", p, obc)
            for program in (p, obc):
                assert run(suite.exe, "run", program, target, "--arg", "9", "--arg", "3") == "6"
            suite.edit("external"+access, *command, error="E_ENTRY")
            continue
        dest, report = suite.edit("nested", *command)
        compare(p, dest/p.name, "delta", ["y", "x"], report["change"])
        assert report["results"][0]["value"] == "6" and len(report["change"]["namedSites"]) == 2
        counters(report, p.name)
        for i, names in enumerate([["x"], ["x", "x"], ["x", "y"], ["z", "x"]]):
            suite.edit("invalid"+str(i), *command[:4], *names, *tail, error="E_SIGNATURE")
        suite.edit("conflict", *command, "--drop", "x", error="reorder")
        suite.edit("stale", *command, "--expect", "0"*64, error="E_STALE")
        # Another step can rely on the verified intermediate result.
        _, combined = suite.edit("chain", p, "reorder", target, "--order", "y", "x",
                                 "--then", "bundle", target, "Pair0", "--case", prefix+"main")
        assert combined["steps"][0]["after"] == combined["steps"][1]["before"]
        assert combined["results"][0]["value"] == "6"


def failure(suite, qemu):
    # A checked successful example must not conceal a different failure
    # on a separate entry. Identify the operation by ID, not line or PC.
    code = (fn(1, "mod0 module:M visibility:module", [("x", "integer"), ("y", "integer")],
               "integer", ["return x%y"]) +
            fn(2, "good module:M visibility:public", [], "integer", ["return mod0(x:15,y:7)"]) +
            fn(3, "bad module:M visibility:public", [], "integer", ["return mod0(x:15,y:0)"]))
    src = package(suite, code, "fail-mod")
    doc = read(src)
    target = named(doc, "mod0")
    site = sub(doc, target)[-1]["id"]
    dest, report = suite.edit("failure", src, "reorder", "M::mod0", "--order", "y", "x",
                              "--case", "M::good", "--no-growth")
    assert report["results"][0]["value"] == "1"
    flags = [TARGET, "--task", "M::bad", TRACE]
    for p in (src, dest/src.name):
        obc, image = p.with_suffix(".obc"), p.with_suffix(".elf")
        run(suite.exe, "build", p, obc)
        for path in (p, obc):
            trial = subprocess.run([suite.exe, "run", path, "M::bad"], capture_output=True, timeout=30)
            assert trial.returncode and not trial.stdout and b"E_ZERO_DIVIDE" in trial.stderr
            assert f"[id={site}]" in trial.stderr.decode("utf8")
        info = json.loads(run(suite.exe, "build", p, image, *flags))
        if qemu:
            value, _ = guest(qemu, image, ICOUNT, status=6)
            assert value.startswith("ERR 0a ")
            result = inspect(suite.exe, p, *flags, "--fault", info["faultKey"], "OMNIS TASK 01 "+value)
            fault = result["fault"]["site"]
            assert (fault["id"], fault["functionId"], fault["operation"]) == (site, target["id"], "%")


def siblings(suite, budget=300):
    root = suite.home/f"both{budget}"
    root.mkdir()
    worker = fn(1, "diff module:Calc visibility:module", [("x", "integer"), ("y", "integer")],
                "result<integer,text>", ["return ok(x-y)"])
    top = fn(2, "serve module:Calc visibility:public", [],
             "result<result<integer,task_reason<text>>,task.start_error>", [
                 f"const h value:propagate(task.start(diff(x:9,y:3),{budget}))",
                 "return ok(task.wait(h))"])
    spare = fn(3, "pair0 module:Calc visibility:module", [("a", "integer"), ("b", "integer")],
               "integer", ["return a+b"])
    for name in ("alpha", "beta"):
        source = suite.home/f"{name}.omni"
        source.write_bytes(pin(worker+top+spare, name, 0, True).encode())
        run(suite.exe, "pack", root/f"{name}.ons", source)
    for name, alias in (("first", "A"), ("second", "Z")):
        app = root/f"{name}.omni"
        app.write_bytes(fn(1, "main", [], "result<result<integer,task_reason<text>>,task.start_error>",
                           [f"return {alias}::serve()"]).encode())
        run(suite.exe, "lock", app.with_suffix(".lock"), root/"alpha.ons", "Calc", alias,
            root/"beta.ons", "Calc", "B")
    args = [root/"first.omni", "reorder", "A::diff", "--order", "y", "x",
            "--workspace", root, "--task-case", "main", "--app-task-case", "second.omni", "main",
            "--no-growth", "--require-virt"]
    return root, args


def linked(suite, qemu):
    root, args = siblings(suite)
    baseline = tree(root)
    dest, report = suite.edit("two-apps", *args)
    assert set(report["changed"]) == {"alpha.ons", "first.lock", "second.lock"}
    assert tree(root) == baseline
    compare(root/"alpha.ons", dest/"alpha.ons", "diff", ["y", "x"], report["change"])
    for app in ("first.omni", "second.omni"):
        counters(report, app)
        assert all(c["arguments"] == 2 for c in report["change"]["bindingChecks"][app])
        for folder, phase in [(root, "before"), (dest, "after")]:
            machine(suite, qemu, folder/app, report, phase, ok(8, 6), libraries=["beta.ons", "alpha.ons"])

    for i, (left, right) in enumerate([(["bundle", "A::pair0", "Pair0"], ["reorder", "A::diff"]),
                                       (["reorder", "A::diff"], ["bundle", "A::pair0", "Pair0"])]):
        _, combined = suite.edit(f"sequence{i}", args[0], *left, "--then", *right, *args[3:])
        start, finish = combined["steps"]
        assert start["after"] == finish["before"]
        assert start["virtBuilds"]["after"] == finish["virtBuilds"]["before"]
        assert set(combined["consumers"]) == {"second.omni"}
        assert finish["results"][0]["value"] == "성공(성공(6))"

    class WrongPackage(refactor.Project):
        def subject(self, value=False):
            self.a.target = "B::diff"
            return super().subject(value)

    reject(suite, WrongPackage, args, "E_SCOPE")
    assert tree(root) == baseline
    # A pure child cannot supply coverage through its caller's rejected start.
    denied, bad = siblings(suite, -1)
    snapshot = tree(denied)
    for verb in (["reorder", "A::diff"], ["signature", "A::diff", "helper"]):
        suite.edit("denied-"+verb[0], bad[0], *verb, *bad[3:-1], error="E_COVERAGE")
    assert tree(denied) == snapshot


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--qemu", type=Path)
    parser.add_argument("--measure", action="store_true", help="추가로 파일 인계 실행 시간을 교차 측정")
    args = parser.parse_args()
    with TemporaryDirectory() as tmp:
        suite = Suite(Path(tmp), args.exe.resolve())
        example(suite, args.qemu)
        tasks(suite, args.qemu)
        lookup(suite, args.qemu)
        ordinary(suite)
        failure(suite, args.qemu)
        linked(suite, args.qemu)
        if args.measure:
            measure(suite)
        print("입력 순서 재배치 · 위치 인자 보호, 오류 위치, 취소·한도·닫기, 오수정 거절, 두 앱 대조,",
              "QEMU 부팅 18건" if args.qemu else "기기 실행 미검증")
