"""Measure verified, preselected source edits with separate and batched source lookups."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import sys
import tempfile

from call_site_trials import main as run_trials
from omnis_view import EXE, ROOT
from review_member_edit import run
from source_statement import locate_many

sys.path.insert(0, str(ROOT / "tests"))
from source_fixture import fixed_id, pin


OUT = ROOT / "output/source-layout-0.23/model"
MODES = ("separate", "batch")
LABELS = ["1-2", "2", "2-4"]
# The fourth field is an independent oracle for the preflight and replay.
CASES = {"small": (0, "left+right", 46, 26),
         "medium": (30, "left-right", 5, 15),
         "large": (95, "left+right*2", 70, 25)}
RULE = ("The editor preselected three source statements. Only the integer supplied to right in the call "
        "in statement 1-2 may change. Use the displayed function expression to meet the requested program "
        "output. Return the required integer as new. All other statements must stay identical.")
SCHEMA = {"type":"object","properties":{"new":{"type":"integer"}},"required":["new"],"additionalProperties":False}


def fixtures(folder):
    views = {mode:{} for mode in MODES}
    events = {}
    files = {}
    base = (ROOT / "examples/files/여러줄원문.omni").read_text(encoding="utf8")
    multiline = "(\n    더하기(left:20,right:22)\n)"
    plain = "더하기(left:20,right:22)"
    assert base.count(multiline) == 1
    for key, (fillers, expression, target, expected) in CASES.items():
        source = folder / f"{key}.omni"
        program = base.replace(multiline, plain).replace("return left+right", "return " + expression)
        for number in range(3, 3 + fillers):
            program += f"\n{number} 함수 보조{number}\n{number}-1 출력 정수\n{number}-2 반환 {number}\n"
        namespace = "ai-layout/" + key
        source.write_bytes(pin(program, namespace, 0, True).replace(plain, multiline).encode())
        pkg = source.with_suffix(".ons")
        run(EXE, "pack", pkg, source)
        package = json.loads(pkg.read_bytes())
        baseline = int(run(EXE,"run",pkg))
        assert baseline == int(run(EXE,"run",source)) and baseline != target
        assert len(package["nodes"]) == 8 + fillers * 3
        assert sum(n["kind"] == "function" for n in package["nodes"]) == 2 + fillers
        stamp = sha256(source.read_bytes()).hexdigest()
        uid = fixed_id(f"{namespace}/0/1-2")
        files[key] = pkg, package, uid
        singles = []
        for mode in MODES:
            records = []
            for group in ([[label] for label in LABELS] if mode == "separate" else [LABELS]):
                response, code = locate_many(source, group)
                assert code == 0 and response["sourceSha256"] == stamp
                request = {"tool":"source_statement", "file":source.name}
                request["path" if len(group) == 1 else "paths"] = group[0] if len(group) == 1 else group
                records.append({"request":request,"response":response})
            replies = [e["response"] for e in records]
            if mode == "separate":
                singles = replies
            else:
                assert [{"sourceSha256":stamp, **r} for r in replies[0]["statements"]] == singles
            views[mode][key] = {"review":stamp,"responses":replies}
            events[mode, key] = records
        assert uid in singles[0]["text"]

    def verify(mode, answer, key):
        if type(answer) is not dict or set(answer) != {"new"} or type(answer["new"]) is not int:
            raise ValueError("Return one integer in new.")
        right = answer["new"]
        if not -1_000_000 <= right <= 1_000_000:
            raise ValueError("The selected small integer edit is out of range.")
        package_path, package, uid = files[key]
        with tempfile.TemporaryDirectory(dir=folder) as temp:
            dest = Path(temp) / "candidate.ons"
            run(EXE, "patch", package_path, package["revision"], dest, uid, "value", f"더하기(left:20,right:{right})")
            candidate = json.loads(dest.read_bytes())
            assert candidate["packageId"] == package["packageId"] and json.loads(package_path.read_bytes()) == package
            old, new = ({n["id"]:n for n in doc["nodes"]} for doc in (package,candidate))
            assert new.keys() == old.keys()
            assert all(new[k] == old[k] for k in new if k != uid)
            actual = int(run(EXE, "run", dest))
            if actual != CASES[key][2]:
                raise ValueError(f"Candidate output {actual} differs from the requested output. Check the selected expression.")
            assert right == CASES[key][3] and new[uid] != old[uid]
            return {"verified":True,"output":actual,"changedIds":[uid],"revision":candidate["revision"]}

    for key, (_,_,target,expected) in CASES.items():
        assert verify("batch", {"new":expected}, key)["output"] == target
    return views, verify, events


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", required=True, choices=["qwen2.5-coder:7b","llama3.1:8b"])
    parser.add_argument("--language", choices=["omnis", "python"], default="omnis")
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--replay", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    args = parser.parse_args()
    dest = args.out / args.model.replace(":", "-")
    if args.language == "python":
        dest = args.out / "python" / dest.name
    if not (args.replay or args.preflight) and (dest / "tasks.jsonl").exists():
        parser.error("Choose a fresh output folder to preserve earlier model results.")
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as tmp:
        if args.language == "python":
            from source_batch_python import fixtures as control
            views, verify, events = control(Path(tmp), CASES, MODES, LABELS)
        else:
            views, verify, events = fixtures(Path(tmp))
        if args.preflight:
            print("PASS 3 real candidate edits, matching context and 2/32/97 functions")
            return
        tasks = {k:(f"1-2 호출의 right에 넣는 정수만 바꿔 주함수가 {v[2]}을 돌려주게 해줘.", k) for k,v in CASES.items()}
        run_trials(dest, args.replay, prepare=lambda:(views,verify,{}), tasks=tasks, modes=MODES,
                   per_task_view=True, protocol_for=lambda mode, view:(RULE, SCHEMA), query_for=lambda mode:{},
                   opening_events_for=lambda mode,key:list(events[mode,key]), model_name=args.model, python_source="",
                   condition="Three known addresses and unchanged code outside one literal. Real tool receipts. Each model sees both arms, with the same two seeds. No model discovery or multi-turn tool selection.")


if __name__ == "__main__":
    main()
