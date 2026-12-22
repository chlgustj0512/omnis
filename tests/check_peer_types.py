"""Check equality and propagation with one type witness, through edits and real execution."""
import argparse
from pathlib import Path
from tempfile import TemporaryDirectory

from check_common_semantics import host
from check_linked_units import FULL, PUBLIC, libraries, main
from check_refactor import Suite, digest, named, read, run
from check_state_identity import TASK, execution
from check_target import inspect
from source_fixture import fixed_id, pin
from test_channels import fn, match
from test_modules import record


def pairs():
    opt = "option<integer>"
    obs = "observation<integer>"
    results = "result<integer,text>"
    single = f"const slot0 type:{opt} value:없음"
    compare = [
        ("left", single, "", "없음=slot0", "option<integer>.none()=slot0", "참"),
        ("right", single, "slot0!=", "none", "option<integer>.none()", "거짓"),
        ("zero", single.replace("없음", "some(0)"), "slot0=", "none", "option<integer>.none()", "거짓"),
        ("nested", "const slot0 type:option<option<integer>> value:some(none)",
         "slot0=", "있음(없음)", "some(option<integer>.none())", "참"),
        ("empty", "상수 slot0 종류:목록<정수> 값:[]", "slot0=", "[]", "list<integer>.of()", "참"),
        ("lookup", single, "slot0=", "list.at([],1)", "list.at(list<integer>.of(),1)", "참"),
        ("nested-list", "const slot0 type:option<list<integer>> value:some([])", "slot0=", "none",
         "option<list<integer>>.none()", "거짓"),
        ("observation", f"const slot0 type:{obs} value:확인(0)", "slot0=", '미확인("x")',
         'observation<integer>.미확인("x")', "모름"),
        ("structural", f'const slot0 type:{obs} value:미확인("x")', "관측.구조같음(slot0,", '미확인("x"))',
         'observation<integer>.미확인("x"))', "참"),
    ]
    for name, decl, prefix, short, full, want in compare:
        yield name, main(prefix+short, "logic" if want == "모름" else "boolean", [decl]), \
            main(prefix+full, "logic" if want == "모름" else "boolean", [decl]), want
    for name, code, typed, want in [
        ("success", "propagate(ok(1))=1", "propagate(result<integer,text>.ok(1))=1", "성공(참)"),
        ("failure", 'propagate(err("x"))=1', 'propagate(result<integer,text>.err("x"))=1', '실패("x")'),
        ("first", '전파(실패("first"))=propagate(result<integer,text>.err("second"))',
         '전파(result<integer,text>.err("first"))=propagate(result<integer,text>.err("second"))', '실패("first")')
    ]:
        yield name, main("ok("+code+")", "result<boolean,text>"), main("ok("+typed+")", "result<boolean,text>"), want
    for name, literal, typed, want in [
        ("siblings", "[전파(성공(0)),1]", "[전파(result<integer,text>.ok(0)),1]", "성공(2)"),
        ("last", '[1,전파(실패("x"))]', '[1,전파(result<integer,text>.err("x"))]', '실패("x")'),
    ]:
        yield name, main("ok(list.length(xs))", results, ["const xs value:"+literal]), \
            main("ok(list.length(xs))", results, ["const xs value:"+typed]), want


def spellings(exe, package, want):
    for lang in ("ko", "en", "both"):
        for style in ("explicit", "compact"):
            src = package.with_name(f"{lang}-{style}.omni")
            run(exe, "unpack", package, src, "--lang", lang, "--"+style)
            restored = src.with_suffix(".ons")
            run(exe, "pack", restored, src)
            assert restored.read_bytes() == package.read_bytes(), (package, lang, style)
            assert run(exe, "run", src) == want


def witnesses(exe, work, seed, previous, qemu):
    controls = cases = 0
    for name, short, full, want in pairs():
        cases += 1
        folder = work / name
        folder.mkdir()
        pkg = host(exe, folder, name, short, want)
        src = pkg.with_suffix(".omni")
        declared = folder / "declared.omni"
        declared.write_bytes(pin(full, name, 0, True).encode())
        # Same package, declarations, node identifiers and revision. Different
        # input spelling is meaningful only in the original source.
        checks = [(exe, declared)]
        if seed:
            checks.append((seed, src))
        if previous:
            spellings(exe, pkg, want)
            run(previous, "run", src, error="E_TYPE")
            checks.append((previous, declared))
        for j, (tool, text) in enumerate(checks):
            path = folder / f"control{j}.ons"
            run(tool, "pack", path, text)
            assert path.read_bytes() == pkg.read_bytes(), (name, tool)
            assert run(tool, "run", path) == want
            controls += 1
        if name in ("observation", "structural"):
            tag = 2 if want == "모름" else 1
            execution(exe, qemu, pkg, name, tag, tag)
            if previous:
                assert inspect(previous, pkg, *TASK, error="E_RV_OP")["phase"] == "target"
        if name == "nested-list":
            execution(exe, qemu, pkg, name, 0, 1, pad=True)
    return cases, controls


def rejections(exe, work, seed):
    result = "result<boolean,text>"
    bad = [
        (main("없음=none", "boolean"), "E_TYPE"),
        (main("[]=list.append([],none)", "boolean"), "E_TYPE"),
        (main('미확인("x")!=미확인("y")', "logic"), "E_TYPE"),
        (main('ok(1)=err("x")', "boolean"), "E_TYPE"),
        (main("none=0", "boolean"), "E_TYPE"),
        (main("some(true)=some(1)", "boolean"), "E_TYPE"),
        (main("propagate(ok(1))=1", "boolean"), "E_TYPE"),
        (main("ok(propagate(err(1))=1)", result), "E_TYPE"),
        (main("ok(propagate(ok(256))=unsigned<8>.of(0))", result), "E_RANGE"),
        (main('r=ok(0)', "boolean", ['const r type:result<integer,text> value:ok(0)']), "E_UNHANDLED"),
        (main('a=미확인("x")', "boolean", ["const a type:observation<integer> value:확인(0)"]), "E_TYPE"),
    ]
    for i, (code, err) in enumerate(bad):
        name = f"bad{i}"
        src = work / (name+".omni")
        src.write_bytes(pin(code, name, 0, True).encode())
        before = digest(src)
        run(exe, "run", src, error=err)
        if seed:
            run(seed, "run", src, error=err)
        for ext, command, mode in [(".ons", "pack", []), (".obc", "build", []), (".elf", "build", TASK)]:
            out = src.with_suffix(ext)
            args = [out, src] if command == "pack" else [src, out, *mode]
            run(exe, command, *args, error=err)
            assert not out.exists()
        assert digest(src) == before
        if i == 0:
            issue = inspect(exe, src, *TASK, error=err)
            assert issue["phase"] == "source" and issue["error"]["id"] == fixed_id(name+"/0/1-2")
            assert "한쪽" in issue["error"]["message"]
    return len(bad)


def matrix(kind, values, op):
    # The supplied table, independent of either runtime, defines the
    # expected answer for each pair. A mismatch returns its 1-based index.
    structural = op == "structural"
    expr = "관측.구조같음(x,y)" if structural else "x"+op+"y"
    compare = fn(1, "compare0", [("x", kind), ("y", kind)], "boolean" if structural else "logic", ["return "+expr])
    score = fn(2, "score0", [("x", "logic")], "integer", [
        "조건 값:x\n@-1 참일때\n@-1-1 반환 1\n@-2 거짓일때\n@-2-1 반환 0\n@-3 모름일때\n@-3-1 반환 2"])
    lines = [f"const v{i} type:{kind} value:{expr}" for i, (expr, _) in enumerate(values)]
    for i, (_, row) in enumerate(values):
        assert len(row) == len(values)
        for j, ans in enumerate(row):
            want = int(i == j) if structural else (2 if ans == "?" else int(ans) ^ int(op == "!="))
            failure = i*len(row)+j+1
            lines.append(f"조건 값:(score0(compare0(x:v{i},y:v{j}))!={want})\n"
                         f"@-1 참일때\n@-1-1 반환 {failure}\n@-2 거짓일때")
    return compare + score + fn(3, "main", [], "integer", [*lines, "return 0"])


def observations(exe, work, qemu):
    # An outer none vs some is definitively different. A comparison
    # reaches the inner observation only if both outer values are present.
    typ = "observation<option<observation<logic>>>"
    states = [
        ('미확인("a")', "???????"),
        ('미확인("b")', "???????"),
        ("확인(없음)", "??10000"),
        ('확인(있음(미확인("a")))', "??0????"),
        ("확인(있음(확인(모름)))", "??0????"),
        ("확인(있음(확인(거짓)))", "??0??10"),
        ("확인(있음(확인(참)))", "??0??01"),
    ]
    optional = [("없음", "10000000")] + [(f"some({x})", "0"+row) for x, row in states]
    total = 0
    for n, (kind, values, operator) in enumerate([
        (typ, states, "="), (typ, states, "!="), (typ, states, "structural"),
        ("option<"+typ+">", optional, "="), ("option<"+typ+">", optional, "!=")
    ]):
        code = matrix(kind, values, operator)
        name = f"grid{n}"
        pkg = host(exe, work, name, code, "0")
        execution(exe, qemu, pkg, name, 0)
        total += len(values)**2
    return total


def optional_lists(exe, work, qemu):
    # Rows and columns have the same order. Unknown vs false is unknown,
    # but a different length or a definite mismatch takes precedence.
    values = [
        ("none", "1000000"), ("some([])", "0100000"),
        ("some([참])", "001?000"), ("있음([모름])", "00???00"),
        ("some([거짓])", "000?100"), ("some([모름,참])", "00000?0"),
        ("some([참,거짓])", "0000001"),
    ]
    for op, name in (("=", "equal"), ("!=", "different")):
        code = matrix("option<list<logic>>", values, op)
        pkg = host(exe, work, name, code, "0")
        execution(exe, qemu, pkg, name, 0, pad=True)
    # An absent left operand does not suppress a failing right operand.
    fail = fn(1, "test0", [], "result<boolean,text>", [
        "const x type:option<list<integer>> value:none",
        'return ok(x=some([propagate(result<integer,text>.err("second"))]))'])
    arm = match("test0()", ['return e="second"'], ["return false"])
    pkg = host(exe, work, "rightError", fail+fn(2, "main", [], "boolean", [arm]), "참")
    execution(exe, qemu, pkg, "rightError", 1, 1, pad=True)
    # A well-typed nested list still exceeds the task target's flat storage.
    deep = main("none=x", "boolean", ["const x type:option<list<list<integer>>> value:some([[1]])"])
    pkg = host(exe, work, "deep", deep, "거짓")
    assert inspect(exe, pkg, *TASK, error="E_VIRT_CHANNEL")["phase"] == "target"
    return 2 * len(values)**2


def record_lists(exe, work, qemu):
    # A later list can settle an unknown comparison. Conversely, a
    # matching list must not hide an unknown at a 64-bit boundary.
    decl = ("4 record Row0\n4-1 field a type:list<logic>\n4-2 field pad0 type:unsigned<63>\n"
            "4-3 field flag0 type:logic\n4-4 field b type:option<list<integer>>\n")

    def row(first, flag, last):
        return f"some(some(Row0(a:[{first}],pad0:0,flag0:{flag},b:{last})))"

    values = [
        ("none", "100000000"), ("some(none)", "010000000"),
        (row("참", "참", "none"), "001?00000"),
        (row("모름", "참", "none"), "00??00000"),
        (row("모름", "참", "some([])"), "0000?0000"),
        (row("모름", "참", "some([7])"), "00000????"),
        (row("참", "모름", "some([7])"), "00000??0?"),
        (row("거짓", "참", "some([7])"), "00000?010"),
        (row("참", "참", "some([7])"), "00000??01"),
    ]
    for op, name in (("=", "rowEqual"), ("!=", "rowDifferent")):
        code = matrix("option<option<Row0>>", values, op) + decl
        pkg = host(exe, work, name, code, "0")
        execution(exe, qemu, pkg, name, 0, pad=True)
    # A differing scalar must not suppress an error in the next field.
    box = "3 record Box0\n3-1 field k type:boolean\n3-2 field items type:list<integer>\n"
    for n, first in enumerate(('propagate(result<integer,text>.err("left"))', '1')):
        fail = fn(1, "test0", [], "result<boolean,text>", [
            f'return ok(Box0(k:true,items:[{first}])=Box0(k:false,items:[propagate(result<integer,text>.err("right"))]))'])
        arm = match("test0()", [f'return e="{("left", "right")[n]}"'], ["return false"])
        name = f"recordError{n}"
        pkg = host(exe, work, name, fail+fn(2, "main", [], "boolean", [arm])+box, "참")
        execution(exe, qemu, pkg, name, 1, 1, pad=True)
    return 2 * len(values)**2


def order_and_names(exe, work, qemu):
    # Checking the right operand before the left must not run it first.
    left = '전파(실패("first"))'
    right = 'propagate(result<integer,text>.err("second"))'
    for index, (a, b) in enumerate(((left, right), (right, left))):
        fail = fn(1, "test0", [], "result<boolean,text>", [f"return ok({a}={b})"])
        arm = match("test0()", ['return e="first"'], ["return false"])
        src = host(exe, work, f"first{index}", fail+fn(2, "main", [], "boolean", [arm]), ("참", "거짓")[index])
        execution(exe, qemu, src, f"order{index}", 1-index, 1)
    # Short forms may also be identifiers. Preserve the actual binding.
    alias = fn(1, "ok", [("x", "integer")], "integer", ["return x+1"])
    code = alias + fn(2, "main", [], "boolean", ["const 없음 value:2", "return 없음=ok(1)"])
    pkg = host(exe, work, "names", code, "참")
    execution(exe, qemu, pkg, "alias", 1, 1)
    # Values of equal type may use all payload bits. Never borrow a bit for absence.
    for index, (kind, a, b, operator, want) in enumerate([
        ("integer", "확인(-9223372036854775808)", "확인(0)", "!=", 1),
        ("unsigned<64>", "확인(18446744073709551615)", "확인(18446744073709551615)", "=", 1),
        ("integer", '미확인("a")', "확인(0)", "!=", 2),
        ("integer", '미확인("a")', '미확인("b")', "=", 2),
        ("integer", "확인(0)", "확인(0)", "!=", 0)
    ]):
        code = main("x"+operator+"y", "logic", [f"const x type:observation<{kind}> value:{a}",
                                                f"const y type:observation<{kind}> value:{b}"])
        name = f"leaf{index}"
        pkg = host(exe, work, name, code, ("거짓", "참", "모름")[want])
        execution(exe, qemu, pkg, name, want, 2)


def transformations(exe, work, qemu):
    case = fn(1, "missing0", [("점수", "선택<정수>")], "판정", ["반환 없음=점수"])
    src = host(exe, work, "split", case+fn(2, "main", [], "boolean", ["return missing0(점수:some(0))"]), "거짓")
    before = digest(src)
    original = read(src)
    dest, report = Suite(work, exe).edit("split-copy", src, "extract", "missing0", "반환", "대조값",
                                        "--case", "main", "--case", "missing0", "none",
                                        "--case", "missing0", "some(0)")
    assert report["change"]["captured"] == ["점수"] and digest(src) == before
    after = dest/src.name
    assert named(read(after), "missing0")["id"] == named(original, "missing0")["id"]
    for path in (src, after):
        assert run(exe, "run", path, "missing0", "--arg", "none") == "참"
        assert run(exe, "run", path, "missing0", "--arg", "some(0)") == "거짓"
    execution(exe, qemu, after, "extracted", 0, 1)

    # Same public spelling, a different declaration and opposite behaviour.
    other = case.replace("missing0", "missing0"+PUBLIC)
    lib = other.replace("없음=점수", "점수!=없음")
    flags = libraries(exe, work, [other, lib])
    app = work / "app.omni"
    app.write_bytes(pin(main("A::missing0(점수:none) and B::missing0(점수:있음(0))", "boolean"),
                        "linked", 0, True).encode())
    normal = execution(exe, qemu, app, "linked", 1, 1, flags=flags)
    assert normal == execution(exe, qemu, app, "rechecked", 1, 1, flags=flags+FULL)
    app.write_bytes(pin(main("A::missing0(점수:some(true))", "boolean"), "wrong", 0, True).encode())
    for mode in ([], FULL):
        error = inspect(exe, app, *flags, *mode, *TASK, error="E_TYPE")["error"]
        assert error["id"] == fixed_id("wrong/0/1-2")
        assert error["contract"]["id"] == fixed_id("u-0/0/1-1")


def nominal(exe, work):
    # Identical names, fields and runtime values cannot erase nominal identity.
    folder = work / "nominal"
    folder.mkdir()
    unit = record(1, "M", "visibility:public") + fn(2, "read0"+PUBLIC, [], "option<R>", ["return none"])
    flags = libraries(exe, folder, [unit, unit])
    app = folder / "call.omni"
    for mode in ([], FULL):
        for i, expr in enumerate(["none=A::read0()", "A::read0()=B::read0()"]):
            app.write_bytes(pin(main(expr, "boolean"), "nominal", 0, True).encode())
            if i:
                error = inspect(exe, app, *flags, *mode, error="E_TYPE")["error"]
                assert error["id"] == fixed_id("nominal/0/1-2")
            else:
                built = folder / ("full.obc" if mode else "reuse.obc")
                run(exe, "build", app, built, *flags, *mode)
                assert run(exe, "run", built) == "참"


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--exe", required=True, type=Path)
    cli.add_argument("--seed", type=Path)
    cli.add_argument("--previous", type=Path, help="compiler from 02c35e1 for the before/after comparison")
    cli.add_argument("--qemu", type=Path)
    args = cli.parse_args()
    exe = args.exe.resolve(strict=True)
    qemu = args.qemu.resolve(strict=True) if args.qemu else None
    seed = args.seed.resolve(strict=True) if args.seed else None
    previous = args.previous.resolve(strict=True) if args.previous else None
    with TemporaryDirectory() as folder:
        work = Path(folder)
        cases, controls = witnesses(exe, work, seed, previous, qemu)
        if previous:
            print(f"이전판과 비교 · 추론 거절 {cases}건, 한영 표기·명시·간결 왕복 {cases*6}건")
        denied = rejections(exe, work, seed)
        total = observations(exe, work, qemu)
        lists = optional_lists(exe, work, qemu)
        rows = record_lists(exe, work, qemu)
        order_and_names(exe, work, qemu)
        transformations(exe, work, qemu)
        nominal(exe, work)
        print(f"비교와 전파 · 추론 {cases}건, 정규 패키지 {controls}쌍 일치, 거절 {denied}건, "
              f"관측 비교 {total}건, 선택 목록 비교 {lists}건, 목록 포함 묶음 비교 {rows}건, "
              f"실패 순서·동명 선언·함수 분리·패키지 재검사, "
              + ("QEMU 단독·작업 실행" if qemu else "기기 실행 미검증"))
