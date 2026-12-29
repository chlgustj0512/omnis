"""Compare compiler entry contracts with the runner, then exercise the editor."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_fold_refactor import reject
from check_linked_inputs import package
from check_refactor import Suite, digest, named, read, refactor, run, sub
from check_reorder import compare, counters, siblings
from source_fixture import fixed_id, pin
from test_channels import fn, match
from test_fold_file import GENERIC, SIMPLE


def inspect(exe, path, *args):
    row = json.loads(run(exe, "entry-contract", path, *args, "--json"))
    assert row["format"] == "omnis-entry-contract/1"
    return row


def routes(suite, path):
    image = path.with_suffix(".obc")
    run(suite.exe, "build", path, image)
    return [(path.with_suffix(".omni"), "go"), (path, "run"), (image, "run")]


def shapes(suite):
    prefix = """1 record Job0
1-1 field ticket type:task<integer,text>
2 record Maybe0
2-1 field ticket type:option<task<integer,text>>
3 record Grant0
3-1 field ticket type:file.source
4 record Closed0
4-1 field chain type:result<file.source,Closed0>
5 record Open0
5-1 field chain type:option<Open0>
"""
    # A rejected sample alone cannot establish that all values are impossible.
    # Exercise every way a type with a live component can still accept data.
    cases = [
        ("Job0", "Job0(ticket:none)", None),
        ("Maybe0", "Maybe0(ticket:none)", "Maybe0(ticket: 없음)"),
        ("option<Job0>", "none", "없음"),
        ("observation<Job0>", 'unknown_value("why")', '미확인("why")'),
        ("result<Job0,integer>", "err(1)", "실패(1)"),
        ("result<integer,Job0>", "ok(2)", "성공(2)"),
        ("result<file.source,Job0>", "err(1)", None),
        ("task_reason<integer>", "execution_failed(1)", "실행실패(1)"),
        ("task_reason<file.error>", "execution_failed(1)", None),
        ("list<Job0>", "[]", "[]"),
        ("array<Job0,0>", "array<Job0,0>.of()", "배열[]"),
        ("array<Job0,2>", "[]", None),
        ("array<integer,2>", "array<integer,2>.of(1,2)", "배열[1, 2]"),
        ("file.source", "1", None),
        ("Grant0", "Grant0(ticket:1)", None),
        ("Closed0", "Closed0(chain:ok(1))", None),
        ("Open0", "Open0(chain:none)", "Open0(chain: 없음)"),
    ]
    code = prefix + "".join(fn(i+6, f"proc{i}", [("a", typ), ("n", "integer")], typ, ["return a"])
                            for i, (typ, _, _) in enumerate(cases))
    code += fn(len(cases)+6, "main", [], "integer", ["return 1"])
    p = package(suite, code, "data")
    doc = read(p)
    exe = suite.exe
    for path, verb in routes(suite, p):
        for i, (typ, value, expected) in enumerate(cases):
            name = f"proc{i}"
            desc = inspect(exe, path, name)
            grant = typ == "file.source"
            mode = "read-file" if grant else "argument" if expected else "runtime"
            assert desc["status"] == ("runtime-required" if mode == "runtime" else "positional"), desc
            live = typ in ("Job0", "array<Job0,2>")
            assert desc["requiresLiveInput"] == live, desc
            assert desc["accessAllowed"] and desc["protectPosition"] != live
            entry = named(doc, name)
            assert desc["functionId"] == entry["id"]
            assert [s["type"] for s in desc["inputs"]] == [typ, "integer"]
            assert [s["mode"] for s in desc["inputs"]] == [mode, "argument"]
            assert [s["slot"] for s in desc["inputs"]] == [0, 1]
            if path.suffix == ".obc":
                assert all("name" not in s and "id" not in s for s in desc["inputs"])
            else:
                assert [s["id"] for s in desc["inputs"]] == [n["id"] for n in sub(doc, entry)[:2]]
            if path == p:
                assert (desc["packageId"], desc["revision"]) == (doc["packageId"], doc["revision"])
            else:
                assert "revision" not in desc and "packageId" not in desc
            call = [exe, verb, path, name]
            actual = run(*call, "--arg", value, "--arg", 2, error=None if expected else "E_TYPE")
            if expected:
                assert expected == actual, (path, name, actual)
            if grant:
                assert run(*call, "--read-file", p, "--arg", 2) == "파일읽기권한"
            elif typ == "Grant0":
                run(*call, "--read-file", p, "--arg", 2, error="E_ENTRY")
    run(exe, "entry-contract", p, "--id", "bad", error="E_ID")
    run(exe, "entry-contract", p, "--id", doc["packageId"], error="E_NAME")
    run(exe, "entry-contract", p, "proc0", "proc1", error="E_ARGUMENT")
    run(exe, "entry-contract", p, "proc1", "--library", p, error="E_ARGUMENT")
    run(exe, "entry-contract", p, "proc1", "--json", "--json", error="E_ARGUMENT")
    for i in (1, 2, 4, 6, 10, 13, 14):
        suite.edit(f"blocked{i}", p, "reorder", f"proc{i}", "--order", "n", "a",
                   "--task-case", "main", error="E_ENTRY")


def construction(suite):
    # Receiving a checked value is independent of naming its type or reading its fields.
    code = """1 묶음 표 모듈:금고 범위:공개 생성:모듈
1-1 칸 수 종류:정수
2 함수 발급 모듈:금고 범위:공개
2-1 입력 초기 종류:정수
2-2 출력 표
2-3 반환 표(수:초기)
3 함수 증가 모듈:금고 범위:공개
3-1 입력 이전 종류:표
3-2 출력 표
3-3 반환 묶음.복사(이전,수:이전.수+1)
4 함수 읽기
4-1 입력 현재 종류:금고::표
4-2 출력 정수
4-3 반환 현재.수
5 함수 주함수
5-1 출력 목록<정수>
5-2 상수 이전 값:금고::발급(초기:37)
5-3 상수 이후 값:금고::증가(이전)
5-4 반환 [이전.수,읽기(이후)]
""" + fn(6, "선택입구", [("현재", "option<금고::표>")], "integer", ["return 5"])
    exe = suite.exe
    p = package(suite, code, "construct")
    doc = read(p)
    record, = [n for n in doc["nodes"] if n["kind"] == "record"]
    assert record["attributes"]["construct"] == "module"
    for path, verb in routes(suite, p):
        assert run(exe, verb, path) == "[37, 38]"
        desc = inspect(exe, path, "읽기")
        assert desc["status"] == "runtime-required" and desc["requiresLiveInput"]
        run(exe, verb, path, "읽기", "--arg", "금고::표(수:100)", error="E_CONSTRUCT")
        assert inspect(exe, path, "선택입구")["status"] == "positional"
        assert run(exe, verb, path, "선택입구", "--arg", "none") == "5"
        run(exe, verb, path, "선택입구", "--arg", "some(금고::표(수:100))", error="E_CONSTRUCT")

    dest = suite.home/"renamed.ons"
    run(exe, "patch", p, doc["revision"], dest, record["id"], "name", "새표")
    src = suite.home/"view.omni"
    for lang, style in (("ko", "--compact"), ("en", "--explicit"), ("both", "--compact")):
        src.write_bytes((run(exe, "show", dest, "--lang", lang, style)+"\n").encode())
        assert run(exe, "go", src) == "[37, 38]"
        run(exe, "go", src, "읽기", "--arg", "금고::새표(수:100)", error="E_CONSTRUCT")

    for old, new, error in (
        ("금고::발급(초기:37)", "금고::표(수:37)", "[5-2] E_CONSTRUCT"),
        ("금고::증가(이전)", "묶음.복사(이전,수:38)", "[5-3] E_CONSTRUCT"),
        ("모듈:금고 범위:공개 생성:모듈", "생성:모듈", "E_CONSTRUCT"),
        ("생성:모듈", "생성:공개", "E_CONSTRUCT"),
        ("생성:모듈", "생성:모듈 construct:module", "E_FIELD"),
        ("함수 읽기", "함수 읽기 생성:모듈", "E_FIELD"),
    ):
        src.write_bytes(code.replace(old, new).encode())
        run(exe, "go", src, error=error)


def supplied(suite):
    # A --task-case for start() alone does not exercise a file driver. Even then
    # protect the externally supplied byte chunk from an in-place reorder.
    p = package(suite, SIMPLE, "fold")
    sample = suite.home/"sample.bin"
    sample.write_bytes(bytes(range(256))*3)
    for path, _ in routes(suite, p):
        row = inspect(suite.exe, path, "add")
        assert row["status"] == "runtime-required" and not row["requiresLiveInput"]
        assert row["protectPosition"] and row["inputs"][1]["type"] == "file.chunk"
        folded = json.loads(run(suite.exe, "fold-file", path, *GENERIC, "--read-file", sample))
        assert folded["phase"] == "finish" and folded["bytesRead"] == 768
        assert folded["root"]["payload"]["value"] == "done"
    order = [p, "reorder", "add", "--order", "part", "prev"]
    suite.edit("other-case", *order, "--task-case", "start", error="E_ENTRY")
    suite.edit("fold-case", *order, "--fold-case", *GENERIC, sample, error="E_ENTRY")


def listed(suite):
    exe = suite.exe
    packed = package(suite, fn(1, "main", [], "integer", ["return 7"]), "first")
    first = packed.with_suffix(".omni")
    listing = suite.home/"app.omapp"
    args = ["--inputs", listing]
    single = b"omnis-inputs/1\nsource first.omni\n"
    listing.write_bytes(single)
    sources = [dict(file=first.name, sourceTextSha256=digest(first))]
    run(exe, "entry-contract", *args, "--id", "--json", error="E_ARGUMENT")
    for flag in ("--lock", "--library", "--source", "--expect-inputs"):
        run(exe, "entry-contract", first, "main", flag, "--json", error="E_ARGUMENT")
    direct = inspect(exe, first, "main")
    assert "sources" not in direct and "inputKey" not in direct
    assert inspect(exe, *args, "main") == dict(direct, sources=sources)

    # The list assigns the module. The first file has a different main.
    part = suite.home/"part.omni"
    code = fn(1, "main", [("a", "integer"), ("b", "integer")], "integer", ["return a-b"])
    part.write_bytes(pin(code, "first", 1, False).encode())
    listing.write_bytes(single + b"module M part.omni\n")
    sources.append(dict(file=part.name, module="M", sourceTextSha256=digest(part)))
    key = json.loads(run(exe, "check-target", *args, "--json"))["inputKey"]
    uid = fixed_id("first/1/1")
    row = inspect(exe, *args, "M::main", "--expect-inputs", key)
    assert row == inspect(exe, *args, "--id", uid)
    assert row["sources"] == sources and row["inputKey"] == key and row["functionId"] == uid
    assert (row["module"], row["name"], row["status"]) == ("M", "main", "positional")
    assert row["protectPosition"] and row["accessAllowed"]
    assert row["inputs"] == [dict(slot=i, name=name, id=fixed_id(f"first/1/1-{i+1}"),
                                  type="integer", mode="argument") for i, name in enumerate("ab")]
    assert run(exe, "run", *args, "M::main", "--arg", 8, "--arg", 2) == "6"
    for flag, extra in (("--source", part), ("--library", packed), ("--lock", first.with_suffix(".lock"))):
        run(exe, "entry-contract", *args, "M::main", flag, extra, "--json", error="E_ARGUMENT")
    listing.write_bytes(single + b"module N part.omni\n")
    run(exe, "entry-contract", *args, "--id", uid, "--expect-inputs", key, "--json", error="E_INPUT_SOURCE")
    listing.write_bytes(single)
    first.write_bytes(packed.read_bytes())
    run(exe, "entry-contract", *args, "main", "--json", error="E_INPUT_LIST")


def nested(suite):
    code = ("1 record Job0\n1-1 field ticket type:task<integer,text>\n"
            + fn(2, "make0", [], "result<integer,text>", ["return ok(99)"])
            + fn(3, "receive0", [("data", "Job0"), ("n", "integer")], "result<integer,text>",
                 [match("task.wait(data.ticket)", ['return err("failed")'], ["return ok(v+n)"])])
            + fn(4, "main", [], "result<result<integer,task_reason<text>>,task.start_error>", [
                "const a value:propagate(task.start(make0()))",
                "const b value:propagate(task.start(receive0(data:Job0(ticket:a),n:9)))",
                "return ok(task.wait(b))"]))
    p = package(suite, code, "nested")
    before = digest(p)
    uid = named(read(p), "receive0")["id"]
    args = [p, "reorder", "receive0", "--order", "n", "data", "--task-case", "main", "--no-growth"]
    dest, report = suite.edit("direct", *args)
    compare(p, dest/p.name, "receive0", ["n", "data"], report["change"])
    assert report["change"]["entryContract"] == {
        "status": "runtime-required", "modes": ["runtime", "argument"],
        "requiresLiveInput": True, "protectPosition": False, "deviceBindings": []}
    assert [r["value"] for r in report["results"]] == ["성공(성공(108))"]*2
    assert all(r["tasks"]["outcomes"]["done"] == 2 for r in report["results"])
    counters(report, p.name)
    after = inspect(suite.exe, dest/p.name, "--id", uid)
    assert [s["mode"] for s in after["inputs"]] == ["argument", "runtime"]

    for change in ("revision", "packageId", "functionId", "slot", "id", "status", "accessAllowed", "requiresLiveInput"):
        class Wrong(refactor.Project):
            def run(self, *cmd):
                data = super().run(*cmd)
                if cmd[0] != "entry-contract":
                    return data
                row = json.loads(data)
                if change in ("slot", "id"):
                    row["inputs"][0][change] = row["inputs"][1][change]
                else:
                    row[change] = {"accessAllowed": False, "requiresLiveInput": False,
                                   "status": "positional"}.get(change, "other")
                return json.dumps(row).encode()
        reject(suite, Wrong, args, "E_SCOPE")
    assert digest(p) == before


def access(suite):
    exe = suite.exe
    code = "".join(fn(i+1, f"f{i} module:M visibility:{visibility}", [("a", "integer")], "integer",
                      ["return a"]) for i, visibility in enumerate(("module", "package", "public")))
    code += fn(4, "f3 module:M visibility:public", [("a", "file.reader")], "integer", ["return 1"])
    p = package(suite, code, "access")
    for path, verb in routes(suite, p):
        for i, status in enumerate(("module-only", "positional", "positional", "runtime-required")):
            name = f"M::f{i}"
            row = inspect(exe, path, name)
            assert row["status"] == status and row["accessAllowed"] == (i != 0), row
            assert row["protectPosition"] == (i != 0)
            result = run(exe, verb, path, name, "--arg", "7", error={0: "E_VISIBILITY", 3: "E_TYPE"}.get(i))
            if i in (1, 2):
                assert result == "7"

    root, args = siblings(suite)
    app = args[0]
    opts = ["--lock", app.with_suffix(".lock"), "--library", root/"beta.ons", "--library", root/"alpha.ons"]
    image = app.with_suffix(".obc")
    run(exe, "build", app, image, *opts)
    lib = read(root/"alpha.ons")
    for path, links in ((app, opts), (image, [])):
        assert inspect(exe, path, "main", *links)["status"] == "positional"
        for name in ("serve", "diff"):
            row = inspect(exe, path, "A::"+name, *links)
            assert row == inspect(exe, path, "--id", named(lib, name)["id"], *links)
            assert row["status"] == "library" and row["protectPosition"] and row["unit"] > 0
            assert row["alias"] == "A" and row["accessAllowed"] == (name == "serve")
            assert (row["packageId"], row["revision"]) == (lib["packageId"], lib["revision"])
        assert run(exe, "go" if links else "run", path, "main", *links) == "성공(성공(6))"
        run(exe, "go" if links else "run", path, "A::serve", *links, error="E_NAME")
    alt = suite.home/"changed.omni"
    alt.write_bytes(pin(code, "alpha", 0, True).encode())
    run(exe, "pack", alt.with_suffix(".ons"), alt)
    assert read(alt.with_suffix(".ons"))["packageId"] == lib["packageId"]
    run(exe, "entry-contract", app, "A::serve", *opts[:-1], alt.with_suffix(".ons"), error="E_REVISION")


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", required=True, type=Path)
    with TemporaryDirectory() as folder:
        suite = Suite(Path(folder), parser.parse_args().exe.resolve())
        supplied(suite)
        listed(suite)
        nested(suite)
        access(suite)
        shapes(suite)
        construction(suite)
        print("시작 입력 계약 · 원문·패키지·컴파일 파일·연결 검사, 17가지 입력, 작업표 묶음 재배치, 파일 조각 순서 보호, 잘못된 판본·대상 거절")
