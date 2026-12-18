"""Follow actual declarations through extraction and package changes, without running invalid programs."""
import argparse
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from check_common_semantics import host
from check_contract_sites import TARGETS, refusal
from check_linked_units import FULL, PUBLIC, libraries, main
from check_refactor import Suite, digest, named, read, run
from check_state_identity import source
from check_target import inspect
from check_upgrade_contracts import actual, consumer, lock, package, review
from source_fixture import fixed_id, pin
from test_channels import fn
from test_modules import record


def shift(text, offset):
    return re.sub(r"^(\d+)(?=[- ])", lambda m: str(int(m[1]) + offset), text, flags=re.M)


def compare(exe, work, previous):
    unit = (record(1, "M", "visibility:public") +
            fn(2, "read0"+PUBLIC, [], "option<R>", ["return none"]) +
            fn(3, "take0"+PUBLIC, [("data", "option<R>")], "boolean", ["return data=none"]) +
            fn(4, "make0"+PUBLIC, [], "R", ["return R(v:0)"]))
    flags = libraries(exe, work, [unit, unit])  # reversed --library order
    first = pin(unit, "u-0", 0, False)
    second = shift(pin(unit.replace("module:M", "module:N"), "u-1", 0, False), 4)
    cases = [
        ("A::read0()=B::read0()", [], "comparison"),
        ("B::read0()!=A::read0()", [], "comparison"),
        ("A::read0()=some(B::make0())", [], "comparison"),
        ("A::take0(data:B::read0())", [], "mismatch"),
        ("A::take0(data:val0)", ["const z value:B::read0()", "const val0 value:z"], "mismatch"),
        ("A::take0(data:some(B::make0()))", [], "mismatch"),
    ]
    count = 0
    for expr, setup, kind in cases:
        app = pin(main(expr, "boolean", setup), "caller", 0, False)
        inline = first + second + shift(app.replace("A::", "M::").replace("B::", "N::"), 8)
        for text, options in ((inline, []), (app, flags), (app, flags + FULL)):
            src = source(work, text)
            for target in TARGETS:
                opts = options + target
                err = refusal(exe, src, opts, "E_TYPE", "source")
                if previous:
                    old = inspect(previous, src, *opts, error="E_TYPE")["error"]
                    assert "typeProblem" not in old and err["message"].startswith(old["message"])
                    assert all(err[k] == v for k, v in old.items() if k != "message")
                count += 1
                assert err["id"] == fixed_id(f"caller/0/1-{2+len(setup)}")
                p = err["typeProblem"]
                assert p["kind"] == kind, err
                if kind == "comparison":
                    assert err["contract"]["id"] == fixed_id("caller/0/1-1")
                    a, b = (p["right"], p["left"]) if expr.startswith("B") else (p["left"], p["right"])
                    assert "왼쪽" in err["message"] and "오른쪽" in err["message"]
                    assert a["source"]["id"] == fixed_id("u-0/0/2-1")
                else:
                    assert err["contract"]["id"] == fixed_id("u-0/0/3-1")
                    a, b = p["expected"], p["actual"]
                assert p.get("context", p.get("difference")) == ["some"]
                for i, side in enumerate((a, b)):
                    decl = side["record"]
                    assert decl["id"] == fixed_id(f"u-{i}/0/1")
                    assert decl["name"] == "R" and decl["kind"] == "record"
                    if options:
                        assert decl["file"] == fixed_id(f"u-{i}") + ".ons"
                        assert decl["alias"] == "AB"[i] and decl["module"] == "M"
                    else:
                        assert "alias" not in decl and decl["module"] == "MN"[i]
                if setup:
                    assert b["source"]["id"] == fixed_id("caller/0/1-3")
                    origin = b["inferredFrom"]
                elif "make0" in expr and kind == "comparison":
                    origin = b["partSource"]
                else:
                    origin = b["source"]
                owner = 4 if "make0" in expr else 2
                assert origin["id"] == fixed_id(f"u-1/0/{owner}-1")
                assert origin["ownerId"] == fixed_id(f"u-1/0/{owner}")
                assert origin["owner"] in err["message"]
    return count


def details(exe, work):
    def issue(text, code="E_TYPE", pinned=True):
        src = source(work, pin(text, "nested", 0, True) if pinned else text)
        err = refusal(exe, src, [], code, "source")
        if code != "E_TYPE":
            assert "typeProblem" not in err
            return
        return err["typeProblem"]

    part = "option<observation<list<integer>>>"
    for branch in ("ok", "err"):
        p = issue(main(f"{branch}(있음(확인([1,true])))", f"result<{part},{part}>"))
        assert p == dict(kind="mismatch", expected={"type": "정수"}, actual={"type": "판정"},
                         context=[branch, "some", "confirmed", 2])
    assert issue(main("1", setup=["const x value:[1,true]"]))["context"] == [2]
    for expr, left, right in (("[]=[]", "list", "list"), ("없음=none", "none", "none"),
                              ('ok(1)=err("x")', "ok", "err")):
        assert issue(main(expr, "boolean")) == dict(kind="missing", leftForm=left, rightForm=right)
    for expr, side in (("none=1", "left"), ("1=없음", "right")):
        assert issue(main(expr, "boolean")) == dict(kind="missing", form="none", operand=side)
    for kind, diff in (("integer,text", ["err"]), ("boolean,integer", ["ok"]), ("boolean,text", None)):
        p = issue(main("1", setup=["const v type:result<integer,integer> value:err(3)",
                                   f"const h type:result<{kind}> value:v"]))
        assert p.get("difference") == diff
    for statement in ("var x type:boolean value:true", "const x type:boolean value:true"):
        v = issue(main("x", setup=[statement]), pinned=False)["actual"]
        assert "id" not in v["source"] and "inferredFrom" not in v
    # An inner parameter ends the outer constructor path.
    inside = fn(1, "f", [("x", "integer")], "integer", ["return x"])
    p = issue(inside + shift(main("some(f(true))", "option<integer>"), 1))
    assert "context" not in p and p["expected"]["type"] == "정수"
    issue(main("some(256)", "option<unsigned<8>>"), "E_RANGE")
    issue(main("1", setup=['const r type:result<integer,text> value:ok(1)']), "E_UNHANDLED")


def split(exe, work):
    case = fn(1, "missing0", [("점수", "선택<정수>")], "판정", ["반환 없음=점수"])
    src = host(exe, work, "split", case + fn(2, "main", [], "boolean",
                                            ["return missing0(점수:some(0))"]), "거짓")
    before = digest(src)
    dest, _ = Suite(work, exe).edit("copy", src, "extract", "missing0", "반환", "대조값",
                                    "--case", "main", "--case", "missing0", "none")
    # The freshly extracted function gets a fresh ID. Its sort position
    # and hence the numeric path of the existing function can vary.
    original = read(src)
    output = named(original, "missing0")["children"][1]["id"]
    main_output = named(original, "main")["children"][0]["id"]
    for path in (src, dest/src.name):
        assert run(exe, "run", path) == "거짓"
        view = path.with_suffix(".en.omni")
        run(exe, "unpack", path, view, "--lang", "en")
        text = view.read_text(encoding="utf8")
        rows = text.splitlines()
        pos, = [i for i, row in enumerate(rows) if f'output @id:"{output}"' in row]
        line, = [row for row in rows if f'output @id:"{main_output}"' in row]
        bad = text.replace(line, line.replace("type:boolean", "type:integer"))
        err = refusal(exe, source(work, bad), [], "E_TYPE", "source")
        site = err["typeProblem"]["actual"]["source"]
        assert site["id"] == output and site["path"] == rows[pos].split()[0] and site["line"] == pos+1
        assert site["owner"] == "missing0" and err["contract"]["id"] == main_output
    # The helper and caller both have an input named 점수. Change only
    # the helper's type and its typed literal, keeping all IDs intact.
    helper = named(read(dest/src.name), "대조값")
    root = next(row.split()[0] for row in rows if f'function @id:"{helper["id"]}"' in row)
    bad = "\n".join(row.replace("option<integer>", "option<text>") if row.startswith(root+"-")
                    else row for row in rows) + "\n"
    err = refusal(exe, source(work, bad), [], "E_TYPE", "source")
    assert err["contract"]["id"] == helper["children"][0]["id"]
    assert err["typeProblem"]["actual"]["source"]["id"] == named(original, "missing0")["children"][0]["id"]
    assert digest(src) == before


def consumers(exe, work):
    body = fn(1, "읽기"+PUBLIC, [], "option<integer>", ["return none"])
    old = package(exe, work, "old", body)
    new = package(exe, work, "new", body.replace("integer", "text"))
    manifest = lock(exe, old)
    lock(exe, new)
    wrong = consumer(work, "wrong", main("A::읽기()", "option<integer>"), manifest, old)
    other = consumer(work, "other", main("3"), manifest, old)
    missing = consumer(work, "missing", main("none=none", "boolean"), manifest, old)
    cases = [wrong, other, missing]
    statuses = ["candidate-error", "checked", "baseline-error"]
    rows = review(exe, new, *cases, expected=statuses)
    assert rows == review(exe, new, *reversed(cases), expected=statuses[::-1])[::-1]
    d = rows[0]["diagnostic"]
    assert d["typeProblem"] == actual(exe, wrong, new, None, "E_TYPE")["typeProblem"]
    assert d["typeProblem"]["actual"]["source"]["id"] == fixed_id("lib/0/1-1")
    assert d["typeProblem"]["actual"]["partType"] == "글자"
    assert "diagnostic" not in rows[1]
    assert rows[2]["diagnostic"]["typeProblem"]["kind"] == "missing"


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--exe", required=True, type=Path)
    cli.add_argument("--previous", type=Path, help="compiler from 2146d12")
    args = cli.parse_args()
    exe = args.exe.resolve(strict=True)
    previous = args.previous.resolve(strict=True) if args.previous else None
    with TemporaryDirectory() as folder:
        work = Path(folder)
        total = compare(exe, work, previous)
        details(exe, work)
        split(exe, work)
        consumers(exe, work)
        print(f"자료형 충돌 · 동명 묶음의 선언·출력 {total}건, 중첩 경로, 미결정, 함수 분리와 판본 교체"
              + (f" · 이전판 호출·계약 위치 {total}건 유지" if previous else ""))
