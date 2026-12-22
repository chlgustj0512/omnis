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


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("assertions required")
    parser = argparse.ArgumentParser()
    parser.add_argument("--exe", type=Path, required=True)
    exe = parser.parse_args().exe.resolve(strict=True)
    with TemporaryDirectory() as tmp:
        views(exe, Path(tmp))
        limits(exe, Path(tmp))
    print("목록 저장 · 고정 폭 수와 비트열, 배열 읽기, 이전 목록 보존, 한도 내 큰 정수 전환 확인")
