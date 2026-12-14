"""Compare the embedded writer, the standalone module and the previous C emitter."""
import json
from pathlib import Path
import re
import sys
import tempfile
from unittest.mock import patch

import assembly_board
import check_board as previous
from check_board import BOARD, PROFILE, CLOCK, COMB, LINK, PACKAGE, LOCK, cli, read, digest, prepare
from regress_logic import ROOT, BUILD, OUT, EXE, driver
from regress_goals import copy_same

OLD = ROOT / "output/board-0.23"
PARENT = OLD / "release/omnis.exe"
WRITER = ROOT / "src/bootstrap/회로출력.omni"
IMAGE = BUILD / "logic.obc"
SECOND = BUILD / "independent"
FIXED = {"constant", "ports", "end", "clk", "rst", "edge", "ifReset", "otherwise", "endIf", "endEdge"}


def run_writer(w):
    def command(form, idx=0, x=0, y=0, sel=0, pins=()):
        return f'회로출력::항목(form:"{form}",idx:{idx},x:{x},y:{y},sel:{sel},pins:{list(pins)})'

    def invoke(*items):
        raw = cli(w, "run", IMAGE, "회로출력::쓰기", "--arg", "[" + ",".join(items) + "]")
        return raw

    rejected = {}
    for error, rows in {
        "OP": [command("unknown", 4), command("moduleSuffix", 4)],
        "PIN": [command("and", -1), command("drive", 3, 16384), command("reset", 1, 1, pins=[2])],
        "CONSTANT": [command("constant", 2)],
        "WIDTH": [command("port", 0, 0), command("port", 0, 65), command("drive", 64),
                  command("state", 9, 1, 64), command("next", 0, 2, pins=[3])],
        "VECTOR": [command("end", pins=[1])],
        "ORDER": [command("xor", 3, 3, 1), command("and", 3, 1, 5), command("mux", 3, 1, 2, 3)],
        "CLOCK": [command("edge", 0, 2), command("edge", 0, 0, 3)],
    }.items():
        for row in rows:
            assert invoke(command("module"), row) == f'실패("E_HDL_{error}")', (error, row)
        rejected[error] = len(rows)

    def verify(items, expected):
        raw = invoke(*items)
        assert raw.startswith("성공(") and json.loads(raw[3:-1]) == expected, raw[:120]

    verify([command("drive", j, pin) for j, pin in enumerate([0, 1, 9, 10, 100, 1000, 10000, 16383])],
           [f"assign out[{j}] = n{pin};" for j, pin in enumerate([0, 1, 9, 10, 100, 1000, 10000, 16383])])
    verify([command("next", 2, 64, pins=range(16320, 16384))],
           ["    q2 <= {" + ",".join(f"n{i}" for i in reversed(range(16320, 16384))) + "};"])
    verify([command("reset", 5, 64, pins=[1] + [0]*62 + [1])], ["    q5 <= 64'b1" + "0"*62 + "1;"])
    return rejected


def trace(w, kind, source, target, link, artifact):
    args = ["trace-"+kind, source, target, *link]
    report = json.loads(cli(w, *args))
    assert report["format"] == "omnis-hdl-trace/1" and report["kind"] == kind
    assert report["writerSha256"] == digest(IMAGE)
    rows = report["lines"]
    assert report["batches"] >= (len(rows)+31)//32
    assert [r["line"] for r in rows] == list(range(1, len(rows)+1))
    assert rows[0]["text"] == "module omnis(" and rows[-1]["text"] == "endmodule"
    assert report["sha256"] == digest(w/artifact)
    assert "".join(r["text"]+"\n" for r in rows).encode("ascii") == (w/artifact).read_bytes()
    for r in rows:
        assert "\n" not in r["text"] and "\r" not in r["text"]
        origin = r["origin"]
        assert (origin is None) == (r["form"] in FIXED)
        if origin is not None:
            assert origin["path"] and origin["line"] >= 1 and origin["file"]
    return report


def boards(w):
    prepare(w, EXE)
    charts = {}
    for kind, target, file in (("circuit", "한쪽", COMB), ("clock", PROFILE, CLOCK)):
        report = trace(w, kind, BOARD, target, LINK, file)
        assert report == json.loads(cli(w, "trace-"+kind, BOARD, target, *LINK))
        assert cli(w, "verify-"+kind, BOARD, target, file, *LINK, exe=PARENT) == "OK"
        source = [(w/name).read_text("utf8").splitlines() for name in (BOARD, "득점규칙.omni")]
        origins = [r["origin"] for r in report["lines"] if r["origin"]]
        assert {o["unit"] for o in origins} == {0, 1}
        for o in origins:
            original = source[o["unit"]][o["line"]-1]
            assert original.split()[0] == o["path"], (original, o)
            if o["unit"]:
                assert o["id"] in original and o["file"] == read(w/PACKAGE)["packageId"] + ".ons"
            else:
                assert "id" not in o and o["file"] == BOARD
        charts[kind] = report
        cli(w, "trace-"+kind, BOARD, target, "--lock", LOCK, fail="E_ARGUMENT")
        cli(w, "trace-"+kind, BOARD, target, *LINK, "--library", fail="E_ARGUMENT")
        cli(w, "trace-"+kind, fail="E_ARGUMENT")
    # Original netlist is an independent source of truth for the gate origins.
    old = json.loads(cli(w, "netlist", BOARD, "한쪽", *LINK, exe=PARENT))
    gates = {int(re.match(r"wire n(\d+)", r["text"])[1]): r["origin"]
             for r in charts["circuit"]["lines"] if r["form"] in ["and", "or", "xor"]}
    assert set(gates) == {g["pin"] for g in old["logic"]}
    for g in old["logic"]:
        assert all(gates[g["pin"]].get(k) == g.get(k) for k in ("line", "path", "unit", "id"))
    original = (w/"득점규칙.omni").read_text("utf8")
    changed = original.replace("기존,1", "기존,2")
    assert changed != original
    (w/"changed.omni").write_text(changed, "utf8")
    cli(w, "pack", "changed.ons", "changed.omni")
    for kind, target in (("circuit", "한쪽"), ("clock", PROFILE)):
        cli(w, "trace-"+kind, BOARD, target, *LINK[:-1], "changed.ons", fail="E_REVISION")
    return charts


def edges(w):
    # 64-bit reset with asymmetric bits and four-state muxes. No integer narrowing.
    reset = "10010000" * 7 + "01100001"
    src = f"""1 record Memory
1-1 field bitsValue type:bits<64>
2 function init
2-1 output Memory
2-2 return Memory(bitsValue:0b{reset})
3 function step
3-1 input old type:Memory
3-2 input enabled type:boolean
3-3 input word type:bits<64>
3-4 output Memory
3-5 if value:enabled
3-5-1 then
3-5-1-1 return Memory(bitsValue:word)
3-5-2 else
3-5-2-1 return old
"""
    (w/"wide.omni").write_text(src, "utf8")
    from test_clock import profile
    profiles = []
    for edge in (False, True):
        for mode in ("sync", "async", "none"):
            profile(w/"timing.clock", "step", edge, mode)
            args = ["wide.omni", "timing.clock"]
            v = f"r{len(profiles)}.v"
            cli(w, "build-clock", *args, v)
            cli(w, "build-clock", *args, "old"+v, exe=PARENT)
            assert (w/v).read_bytes() == (w/("old"+v)).read_bytes()
            report = trace(w, "clock", *args, [], v)
            assert sum(r["form"] == "mux" for r in report["lines"]) == 64
            hdl = (w/v).read_text("ascii")
            assert ("64'b"+reset in hdl) == (mode != "none")
            assert ("or posedge rst" in hdl) == (mode == "async")
            assert ("posedge clk" in hdl) == edge
            profiles.append(report["sha256"])
    assert len(set(profiles)) == 6
    from test_circuits import fn
    (w/"add.omni").write_text(fn(["signed<64>"]*2, "result<signed<64>,text>", "a + b"), "utf8")
    cli(w, "build", "add.omni", "sum.v", "--circuit", "calc")
    cli(w, "build-circuit", "add.omni", "calc", "old.v", exe=PARENT)
    assert (w/"sum.v").read_bytes() == (w/"old.v").read_bytes()
    report = trace(w, "circuit", "add.omni", "calc", [], "sum.v")
    assert report["batches"] > 10 and sum(r["form"] == "failure" for r in report["lines"]) == 1
    return dict(clocks=profiles, sum=report["sha256"], lines=len(report["lines"]), batches=report["batches"])


def assemble(w):
    with patch.multiple(assembly_board, BUILD=BUILD, SECOND=SECOND, RELEASE=EXE):
        proof = assembly_board.self_build(w)
    cli(w, "build", WRITER, "own/logic.obc")
    proof["files"]["logic.obc"] = digest(w/"own/logic.obc")
    for folder in BUILD, SECOND:
        assert (folder/"omnis.exe").read_bytes() == EXE.read_bytes()
        for f, h in proof["files"].items():
            assert digest(folder/f) == h
    return dict(proof, binary=digest(EXE), size=EXE.stat().st_size, parent=digest(PARENT))


def check(action, record=False):
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        w = Path(d)
        if action == "traces":
            value = boards(w)
        elif action == "edges":
            copy_same(EXE, w/"omnis.exe")
            value = dict(rejected=run_writer(w), **edges(w))
        elif action == "assembly":
            value = assemble(w)
        elif action == "distribution":
            value = previous.run(w, EXE)
            assert value == dict(read(OLD/"distribution.json"), binary=digest(EXE))
        elif action == "external":
            import prove_board
            with patch.multiple(prove_board, RELEASE=EXE, OUT=OUT):
                value = prove_board.proof(w)
            assert value == dict(read(OLD/"external.json"), compiler=digest(EXE))
        else:
            raise ValueError(action)
    path = OUT/(action+".json")
    if record:
        driver.sealed(path, value)
    assert read(path) == value
    print("PASS", action, digest(path), flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Assertions required")
    OUT.mkdir(exist_ok=True)
    for arg in sys.argv[1:]:
        if not arg.startswith("--"):
            check(arg, "--record" in sys.argv)
