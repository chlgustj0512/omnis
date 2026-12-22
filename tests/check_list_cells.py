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
        image = headroom(exe, Path(tmp))
        if args.prior_exe:
            compare_limits(exe, args.prior_exe.resolve(strict=True), image)
    print("목록 저장 · 고정 폭 수와 비트열, 배열 읽기, 이전 목록 보존, 한도 내 큰 정수 전환 확인")
