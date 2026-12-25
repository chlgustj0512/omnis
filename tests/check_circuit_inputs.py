"""Cross-check generated logic and observed values, including the bootstrap host."""
import argparse
from hashlib import sha256
from itertools import product
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from check_refactor import ROOT, digest, run
from entry_budget import rule_hash, rule_stage
from gate_oracle import gate, table
from test_circuits import fn


DEMO = ROOT / "examples/gates/같은계산.omni"
# Frozen ROM inputs. build-rom.ps1 seals the entire header, including the
# digest of the table producer. src/rom/구성검사.omni pins the HDL writer.
GATE_HEADER = "790d5be19aa81ea852250d057387a87be499d9cb2942fd7fa6ef3d54376d9529"
GATE_RULES = "6cc5c4a10cd634fab25a6b9a471983b126084c2ee411a5d5161cf1e763e5678f"
WRITER = "9caf279532e137111ac3c6dabbff336677b284f58fdc839f3eb4ab62687a0ac7"


def gate_hash(tool):
    stage, precharged = rule_stage(tool, "gate_words.h")
    image = stage / "rules.obc"
    # Older source builds imported only the sealed header from the ROM stage.
    rules = GATE_RULES
    if not precharged or image.exists():
        rules = rule_hash(image, precharged, 34, GATE_RULES)
    first, body = (stage / "gate_words.h").read_bytes().split(b"\n", 1)
    assert first == f'static const char gate_rules_sha[]="{rules}";'.encode()
    original = f'static const char gate_rules_sha[]="{GATE_RULES}";\n'.encode()
    assert sha256(original + body).hexdigest() == GATE_HEADER, stage
    return rules


def check(tool, home):
    stage, precharged = rule_stage(tool, "logic.obc")
    writer = rule_hash(stage / "logic.obc", precharged, 44, WRITER)
    plan = json.loads(run(tool, "gate-plan"))
    assert plan["format"] == "omnis-gate-plan/1"
    assert plan["rulesSha256"] == gate_hash(tool)
    counts = table(plan["words"])
    run(tool, "gate-plan", "extra", error="E_ARGUMENT")
    reports = {}
    for kind, entry in (("circuit", "겹친값"), ("clock", DEMO.with_suffix(".clock"))):
        args = DEMO, entry
        report = json.loads(run(tool, "explain-" + kind, *args))
        trace = json.loads(run(tool, "trace-" + kind, *args))
        assert report["rulesSha256"] == plan["rulesSha256"]
        assert trace["writerSha256"] == writer
        assert report["states"] == (4 if kind == "clock" else 2)
        assert report["live"] == (2 if kind == "clock" else 0)
        refs = {(row["op"], row["action"]): row["first"] for row in report["groups"]}
        assert refs["and", "create"]["origin"]["path"] == "1-4"
        assert refs["and", "reuse"]["origin"]["path"] == "1-5"
        output = home / (kind + ".v")
        run(tool, "build-" + kind, *args, output)
        assert digest(output) == trace["sha256"] == report["sha256"]
        assert run(tool, "verify-" + kind, *args, output) == "OK"
        reports[kind] = dict(report, rulesSha256=GATE_RULES), dict(trace, writerSha256=WRITER)

    wave = home / "inputs.wave"
    events, expected = ["0 0 0 0b0 0b0"], []
    for i, (a, b) in enumerate(product("01XZ", repeat=2), 1):
        events += [f"{i} 0 0 0b{a} 0b{b}", f"{i} 1 1 0b{a} 0b{b}"]
        term = gate(0, a.lower(), b.lower())
        expected.append("0b" + gate(2, term, term).upper())
        if a in "01" and b in "01":
            assert run(tool, "sim-circuit", DEMO, "겹친값", "0b" + a, "0b" + b) == expected[-1] == "0b0"
    wave.write_text("\n".join(events), "ascii")
    samples = run(tool, "sim-clock", DEMO, DEMO.with_suffix(".clock"), wave)
    assert [r["after"][0] for r in map(json.loads, samples.splitlines()) if r["edge"]] == expected
    arithmetic = 0
    for width in (4, 64):
        t = f"signed<{width}>"
        low, high = -(1 << (width - 1)), (1 << (width - 1)) - 1
        for op in ("+", "-", "<"):
            path = home / "compare.omni"
            result = "boolean" if op == "<" else f"result<{t},text>"
            path.write_text(fn([t, t], result, "a " + op + " b"), "utf8")
            for a, b in ((low, 1), (high, 1), (low, -1), (high, -1), (low, low)):
                if op == "<":
                    answer = "참" if a < b else "거짓"
                else:
                    v = a + b if op == "+" else a - b
                    answer = f"성공({v})" if low <= v <= high else '실패("E_RANGE")'
                pins = [f"0b{x % (1 << width):0{width}b}" for x in (a, b)]
                actual = run(tool, "sim-circuit", path, "calc", *pins)
                assert actual == answer, (tool, t, op, a, b, actual, answer)
                arithmetic += 1
    return dict(plan, rulesSha256=GATE_RULES), reports, samples, counts, arithmetic


if __name__ == "__main__":
    cli = argparse.ArgumentParser()
    cli.add_argument("tools", type=Path, nargs="+")
    args = cli.parse_args()
    reference = None
    for tool in args.tools:
        with TemporaryDirectory() as tmp:
            result = check(tool, Path(tmp))
            if reference is not None:
                assert result == reference, tool
            reference = result
    print(f"회로 대조 · 실행기 {len(args.tools)}개, 규칙 {result[3]}, 두 상태 4건, 네 상태 16건, 산술·비교 {result[4]}건")
