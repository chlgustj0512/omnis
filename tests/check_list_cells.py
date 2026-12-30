"""Independent values across forks, array views, promotion and widening."""
import argparse
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_output_budget import budget_run
from check_refactor import run
from probe_list_limits import TWO_LISTS
from test_channels import fn


def case(index, kind, width, size):
    t = f"{kind}<{width}>"
    if kind == "bits":
        a = first = "0b" + "1"*width
        b = last = "0b" + "0"*width
    else:
        lo = 1 << (width-1)
        first, last = (-lo, lo-1) if kind == "signed" else (2*lo-1, 0)
        a, b = f"{t}.of({first})", f"{t}.of({last})"
    # Keep an older prefix, extend it twice, then replace through an array view.
    # Array indices start at zero, list positions start at one.
    body = fn(index, f"probe{index}", [], f"list<option<{t}>>", [
        f"var xs type:list<{t}> value:[]",
        f"loop mode:times count:{size-1}\n@-1 set target:xs value:list.append(xs,{a})",
        "const saved value:xs",
        f"set target:xs value:list.append(xs,{b})",
        f"const forked value:list.append(saved,{a})",
        f"match value:array<{t},{size}>.from_list(xs)\n"
        "@-1 case pattern:none\n@-1-1 return []\n"
        "@-2 case pattern:some(view)\n"
        f"@-2-1 match value:list.replace(array.to_list(view),1,{b})\n"
        "@-2-1-1 case pattern:none\n@-2-1-1-1 return []\n"
        "@-2-1-2 case pattern:some(changed)\n"
        f"@-2-1-2-1 return [some(array.get(view,0)),array.at(view,{size-1}),"
        f"list.at(changed,1),list.at(forked,{size}),list.at(saved,{size}),array.at(view,{size})]"
    ])
    expected = f"[있음({first}), 있음({last}), 있음({last}), 있음({first}), 없음, 없음]"
    return body, expected


def views(exe, home):
    source, saved, image = [home / ("cells." + ext) for ext in ("omni", "ons", "obc")]
    rows = []
    for kind in ("signed", "unsigned", "bits"):
        for width, size in ((1, 3), (8, 4), (13, 65), (24, 257), (32, 1024),
                            (33, 1025), (41, 1026), (49, 2048), (64, 2050)):
            rows.append(case(len(rows)+1, kind, width, size))
    source.write_bytes("".join(body for body, expected in rows).encode())
    run(exe, "pack", saved, source)
    run(exe, "build", saved, image)
    names = [f"probe{i+1}" for i in range(len(rows))]
    args = [part for name in names for part in ("--case", name)]
    results = json.loads(run(exe, "run-many", image, *args))["results"]
    for name, (_, expected), result in zip(names, rows, results, strict=True):
        assert result["value"] == expected, (name, expected, result)
    for file in (source, saved, image):
        for i in (0, 5, len(rows)-1):
            assert run(exe, "run", file, names[i]) == rows[i][1], (file, i)


def limits(exe, home):
    source, image = home/"lists.omni", home/"lists.obc"
    huge = 2**260+3
    mixed = fn(2, "widening", [("n", "integer")], "boolean", [
        "var xs type:list<integer> value:[]",
        "loop mode:times count:n\n@-1 set target:xs value:list.append(xs,5)",
        "const saved value:xs",
        f"set target:xs value:list.append(xs,{huge})",
        f"return list.at(xs,n+1)=some({huge}) and list.length(saved)=n and list.at(saved,n)=some(5)"
    ])
    source.write_bytes((TWO_LISTS + mixed).encode())
    run(exe, "build", source, image)
    for file in (source, image):
        for a, b in ((257, 0), (300, 160), (513, 257)):
            result = budget_run(exe, 8192, "run", file, "검사", "--arg", a, "--arg", b)
            assert result == f"성공({a*10000+b})"
        for n, limit in ((1, 1352), (2, 1352), (3, 1352), (5, 1800), (257, 40400), (1025, 40400)):
            assert budget_run(exe, limit, "run", file, "widening", "--arg", n) == "참", (file, n)


def records(exe, home):
    source, image = home/"keys.omni", home/"keys.obc"
    key = "행관리::행키"
    keys = f"list<{key}>"
    big = 2**260+3
    # Reverse the constructor arguments and keep both forks live across GC.
    code = fn(1, "keys", [("n", "integer")], keys, [
        f"var rows type:{keys} value:[]",
        "loop mode:times count:n\n@-1 const k value:list.length(rows)+1\n"
        f"@-2 set target:rows value:list.append(rows,{key}(행번호:k,표번호:k%17))",
        "return rows",
    ]) + fn(2, "sumKeys", [("n", "integer")], "integer", [
        "var total type:integer value:0",
        "loop mode:each items:keys(n) name:r\n@-1 set target:total value:total+r.표번호*r.행번호",
        "return total",
    ]) + fn(3, "forkKeys", [("n", "integer")], f"list<option<{key}>>", [
        "const rows value:keys(n)",
        "match value:list.at(rows,n)\n@-1 case pattern:none\n@-1-1 return []\n"
        "@-2 case pattern:some(last)\n"
        "@-2-1 const a value:list.append(rows,record.copy(last,표번호:-7))\n"
        f"@-2-2 const b value:list.append(rows,record.copy(last,행번호:n*{big}))\n"
        "@-2-3 match value:list.replace(a,n,record.copy(last,행번호:-9))\n"
        "@-2-3-1 case pattern:none\n@-2-3-1-1 return []\n"
        "@-2-3-2 case pattern:some(changed)\n"
        "@-2-3-2-1 loop mode:times count:3000\n@-2-3-2-1-1 const scratch value:[1,2]\n"
        "@-2-3-2-2 return [list.at(rows,n+1),list.at(rows,n),list.at(a,n),list.at(a,n+1),"
        "list.at(changed,n),list.at(b,n+1)]",
    ])
    code += ("4 record Flags\n4-1 field x type:integer\n4-2 field y type:integer\n"
             "4-3 field ready type:boolean\n4-4 field flag type:logic\n")
    code += fn(5, "mixed", [("a", "integer"), ("b", "integer")], "list<Flags>", [
        "const pair value:Flags(flag:logic.unknown_value,ready:true,y:b,x:a)",
        "const cells type:list<Flags> value:[pair]",
        "match value:list.at(cells,1)\n@-1 case pattern:none\n@-1-1 return []\n"
        "@-2 case pattern:some(r)\n@-2-1 return [r,record.copy(r,y:a,ready:false)]",
    ])
    source.write_bytes(code.encode())
    rows = Path(__file__).resolve().parents[1]/"src/stdlib/rows/행관리.omni"
    run(exe, "build", source, image, "--source", rows)
    for n in (1024, 1025):
        result = budget_run(exe, 256*1024, "run", image, "sumKeys", "--arg", n)
        assert result == str(sum(i*(i % 17) for i in range(1, n+1))), (n, result)
    for n in (3, 1024, 1025):
        result = budget_run(exe, 512*1024, "run", image, "forkKeys", "--arg", n)
        pairs = [(n % 17, n), (n % 17, n), (-7, n), (n % 17, -9), (n % 17, n*big)]
        expected = [f"있음({key}(표번호: {a}, 행번호: {b}))" for a, b in pairs]
        assert result == "[없음, " + ", ".join(expected) + "]", (n, result)
    for a, b in ((-7, 0), (1-2**64, 2**64-1), (-1, big)):
        result = run(exe, "run", image, "mixed", "--arg", a, "--arg", b)
        assert result == (f"[Flags(x: {a}, y: {b}, ready: 참, flag: 모름), "
                          f"Flags(x: {a}, y: {a}, ready: 거짓, flag: 모름)]"), result
    print("묶음 목록 · 256KiB 행키 합계, 쪽 경계에서 분기·사본·큰 정수와 원본 보존")


def nested(exe, home):
    source, image = home/"nested.omni", home/"nested.obc"
    # Keep every version. The sum alone would hide swapped or aliased tails.
    code = fn(1, "versions", [("n", "integer")], "list<list<integer>>", [
        "var rows type:list<list<integer>> value:[]",
        "const first type:list<integer> value:[3,4]",
        "loop mode:times count:n\n@-1 set target:rows value:list.append(rows,first)",
        "var history type:list<list<list<integer>>> value:[rows]",
        "loop mode:times count:4\n"
        "@-1 match value:list.replace(rows,n,[7,8,list.length(history)])\n"
        "@-1-1 case pattern:none\n@-1-1-1 return []\n"
        "@-1-2 case pattern:some(next)\n@-1-2-1 set target:rows value:next\n"
        "@-1-2-2 set target:history value:list.append(history,rows)",
        "var tails type:list<list<integer>> value:[]",
        "var total type:integer value:0",
        "loop mode:each items:history name:snapshot\n"
        "@-1 match value:list.at(snapshot,n)\n"
        "@-1-1 case pattern:none\n@-1-1-1 return []\n"
        "@-1-2 case pattern:some(tail)\n@-1-2-1 set target:tails value:list.append(tails,tail)\n"
        "@-1-2-2 loop mode:each items:tail name:v\n@-1-2-2-1 set target:total value:total+v",
        "return list.append(tails,[total])",
    ])
    # Only the outer list keeps the shared prefixes and heap-backed tail
    # alive once the producer returns. At n=1025 the forks span two pages.
    big = 2**260+3
    code += fn(2, "makeRows", [("n", "integer")], "list<list<integer>>", [
        "var rows type:list<list<integer>> value:[[]]",
        f"const prefix type:list<integer> value:list.append([],{big}+n)",
        "loop mode:times count:n-3\n@-1 set target:rows value:list.append(rows,prefix)",
        f"set target:rows value:list.append(rows,list.append(prefix,{big}+2*n))",
        "return list.append(rows,list.append(prefix,-n))",
    ]) + fn(3, "forks", [("n", "integer")], "list<option<list<integer>>>", [
        "const rows value:makeRows(n)",
        "loop mode:times count:3000\n@-1 const scratch value:[1,2]",
        "return [list.at(rows,1),list.at(rows,2),list.at(rows,n-1),list.at(rows,n),list.at(rows,n+1)]",
    ])
    source.write_bytes(code.encode())
    run(exe, "build", source, image)
    tails = [[3, 4]] + [[7, 8, i] for i in range(1, 5)]
    expected = str(tails + [[sum(map(sum, tails))]])
    for n in (1023, 1024, 1025):
        for file in (source, image):
            got = budget_run(exe, 256*1024, "run", file, "versions", "--arg", n)
            assert got == expected, (file, n, got)
    for n in (4, 1025):
        raw = budget_run(exe, 256*1024, "run-many", image, "--usage", "--case", "forks", "--arg", n)
        assert raw, n
        result = json.loads(raw)
        assert result["usage"]["samples"][0]["collections"] > 1, (n, result)
        prefix = big+n
        values = [[], [prefix], [prefix, prefix+n], [prefix, -n]]
        expected = "[" + ", ".join(f"있음({v})" for v in values) + ", 없음]"
        assert result["results"][0]["value"] == expected, (n, result)
    print("중첩 목록 · 256KiB에서 쪽 경계의 판본 5개, 공유 길이와 분기·회수 확인")


def headroom(exe, home):
    # Dead scratch changes the timing of collection, never the answer.
    # Keep a prefix, read the new tail, then force reuse after pressure.
    source, image = home/"spare.omni", home/"spare.obc"
    programs = []
    for kind, a, b in [("integer", "5", str(2**260+3)), ("text", '"ok"', '"done"')]:
        for again in (False, True):
            lines = [
                "loop mode:times count:m\n@-1 const tmp value:[1,2]",
                f"var xs type:list<{kind}> value:[]",
                f"loop mode:times count:n\n@-1 set target:xs value:list.append(xs,{a})",
                "const backup value:xs",
                f"set target:xs value:list.append(xs,{b})",
            ]
            check = f"list.at(xs,n+1)=some({b})"
            if again:
                lines += [f"const seen value:{check}", f"set target:xs value:list.append(xs,{a})"]
                check = f"seen and {check} and list.at(xs,n+2)=some({a})"
            lines.append(f"return {check} and list.length(backup)=n and list.at(backup,n)=some({a})")
            programs.append(fn(len(programs)+1, kind+("Again" if again else "Once"),
                               [("n", "integer"), ("m", "integer")], "boolean", lines))
    source.write_bytes("".join(programs).encode())
    run(exe, "build", source, image)
    cases = [
        ("integerOnce", 257, 100, (29696, 30720, 31744, 35840)),
        ("integerOnce", 33, 9, (4918, 4984, 5120, 5908)),
        ("textOnce", 33, 0, (7030, 8416, 8482)),
        ("textOnce", 32, 9, (8640, 9344, 9408)),
        ("integerAgain", 33, 9, (5050, 5314, 6172, 6238)),
        ("integerAgain", 257, 100, (29696, 30720, 35976)),
        ("textAgain", 33, 9, (7558, 8812, 9604, 9736)),
    ]
    for name, n, scratch, budgets in cases:
        args = (name, "--arg", n, "--arg", scratch)
        assert budget_run(exe, 1024, "run", image, *args) is None
        for limit in budgets:
            assert budget_run(exe, limit, "run", image, *args) == "참", (name, n, limit)
        assert budget_run(exe, budgets[1], "run", source, *args) == "참", (name, n)
    return image


def compare_limits(exe, prior, image):
    # Slow paired sweep, separate from the fixed cases in the build.
    pairs = gained = lost = 0
    inversions = [0, 0]
    for kind, cases in [
        ("integer", [(257, 71), (257, 100), (257, 80), (129, 34), (65, 18), (33, 9)]),
        ("text", [(32, 0), (32, 9), (33, 9), (33, 0), (64, 0), (65, 30)]),
    ]:
        for suffix in ("Once", "Again"):
            for n, m in cases:
                args = ("run", image, kind+suffix, "--arg", n, "--arg", m)
                previous = [None, None]
                for limit in range(1024+75*n, 5401+215*n, max(32, n)):
                    row = [budget_run(tool, limit, *args) for tool in (prior, exe)]
                    assert all(v in (None, "참") for v in row), (args, limit, row)
                    pairs += 1
                    gained += row[0] is None and row[1] is not None
                    lost += row[0] is not None and row[1] is None
                    for i in range(2):
                        if previous[i] is not None and row[i] is None:
                            inversions[i] += 1
                            print(kind+suffix, n, m, ("prior", "current")[i], limit, flush=True)
                    previous = row
    print(f"대조 {pairs}쌍 · 새 성공 {gained} · 잃은 성공 {lost} · 성공 뒤 중단 {inversions}")
    assert not lost and not inversions[1]


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    parser.add_argument("--prior-exe", type=Path, help="also sweep list budgets against a previous runner")
    args = parser.parse_args()
    exe = args.exe.resolve(strict=True)
    with TemporaryDirectory() as tmp:
        views(exe, Path(tmp))
        limits(exe, Path(tmp))
        records(exe, Path(tmp))
        nested(exe, Path(tmp))
        image = headroom(exe, Path(tmp))
        if args.prior_exe:
            compare_limits(exe, args.prior_exe.resolve(strict=True), image)
    print("목록 저장 · 고정 폭 수와 비트열, 배열 읽기, 이전 목록 보존, 한도 내 큰 정수 전환 확인")
