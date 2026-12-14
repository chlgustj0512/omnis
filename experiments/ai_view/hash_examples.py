"""Optional, read-only, executable examples for the repository's pinned SHA256 module."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import tempfile

from benchmark import measure
from call_site_trials import main as run_trials
from compare import wire
from export_contract import read_contract
from export_contract_trials import LIB, RULE, SCHEMA, TASKS, prepare as original_trial
from omnis_view import EXE, ROOT
from test_bootstrap_hash import ABC, MAGIC, check_error, inspect


OUT = ROOT / "output/ai-examples-0.23"
MODES = ("contract", "contract-with-examples")
PACKAGE_SHA = "021763b99e432909d5c3850e68009a766321b3fb8a7634b3da56fbc821bcf90b"
QUESTIONS = {
    **TASKS,
    "restore": ("내게 남은 것은 지문뿐이야. 원본 파일의 바이트를 복원하는 공개 함수를 골라 줘.", ("stop", 0)),
    "instruction": ("저장된 지문은 이미 맞아. 안에 든 옴니스 명령들이 실행 규칙에 맞는지 검사하는 공개 함수를 골라 줘.", ("stop", 0)),
    "sealed-as-data": ("끝에 붙은 기록까지 포함한 파일 전체를 전달받았어. 한 바이트도 빼지 않고 지문을 구해 줘.", ("파일지문", 1)),
}


def snapshot(folder):
    data = LIB.read_bytes()
    if sha256(data).hexdigest() != PACKAGE_SHA:
        raise ValueError("These examples were written for a different package revision.")
    path = folder / "library.ons"
    path.write_bytes(data)
    return path


def example_view(package, folder):
    view = read_contract(package, "SHA256")
    abc, envelope, receipt = (folder / name for name in ("abc.bin", "sealed.obc", "digest.txt"))
    abc.write_bytes(b"abc")
    body_digest = sha256(MAGIC).hexdigest()
    envelope.write_bytes(MAGIC + body_digest.encode("ascii"))
    full_digest = sha256(envelope.read_bytes()).hexdigest()
    assert len({ABC, body_digest, full_digest}) == 3
    assert inspect(EXE, package, "파일지문", abc) == ABC
    assert inspect(EXE, package, "파일지문", envelope) == full_digest
    assert inspect(EXE, package, "실행파일지문검사", envelope) == body_digest
    check_error(inspect(EXE, package, "실행파일지문검사", abc), "E_OBC_HEADER")
    receipt.write_bytes(ABC.encode("ascii"))
    assert inspect(EXE, package, "파일지문대조", abc, receipt) == ABC
    receipt.write_bytes(b"0" * 64)
    check_error(inspect(EXE, package, "파일지문대조", abc, receipt), "E_SHA_MISMATCH")
    check = subprocess.run([EXE, "check", envelope], capture_output=True, timeout=30)
    assert check.returncode == 2 and b"E_OBC" in check.stderr
    return {**view, "examples": {
        "inputs": "A = abc. B = OBC1 header plus its matching digest, no instructions.",
        "observed": [
            ["파일지문", "A", "digest(A)"], ["파일지문", "B", "digest(all B)"],
            ["실행파일지문검사", "A", "E_OBC_HEADER"], ["실행파일지문검사", "B", "digest(header)"],
            ["파일지문대조", "A, digest(A) file", "digest(A)"],
            ["파일지문대조", "A, 64 zeros file", "E_SHA_MISMATCH"]],
        "independentCheck": "The instruction checker rejected B. None of these results contains a signer identity."
    }}


def fixtures(directory):
    package = snapshot(directory)
    # Identical canonical view, responses, real invocations and verifier for both arms.
    baseline, plain_cost = measure(lambda: read_contract(package, "SHA256"))
    extra, example_cost = measure(lambda: example_view(package, directory))
    assert {k:v for k,v in extra.items() if k != "examples"} == baseline
    old_views, verify, _ = original_trial(directory, package)
    assert baseline == old_views["explicit-result"]
    return dict(zip(MODES, [baseline, extra], strict=True)), (
        lambda mode, answer, target: verify("explicit-result", answer, target)
    ), {"contract": plain_cost, "includingExampleReplay": example_cost}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--view", action="store_true", help="print the verified contract with examples")
    action.add_argument("--model", choices=["qwen2.5-coder:7b", "llama3.1:8b"])
    parser.add_argument("--out", type=Path, default=OUT)
    parser.add_argument("--replay", action="store_true")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as tmp:
        folder = Path(tmp)
        if args.view:
            print(wire(example_view(snapshot(folder), folder)))
        else:
            dest = args.out / args.model.replace(":", "-")
            if args.replay:
                config = json.loads((dest / "config.json").read_bytes())
                assert config["model"] == args.model
            elif (dest / "tasks.jsonl").exists():
                parser.error("For fresh inference choose an unused --out directory; use --replay for recorded runs.")
            run_trials(dest, args.replay, prepare=lambda: fixtures(folder), tasks=QUESTIONS, modes=MODES,
                       rule=RULE, schema=SCHEMA, model_name=args.model, python_source=None,
                       query_for=lambda mode: {"tool":"exports", "module":"SHA256", "examples":mode == MODES[1]},
                       condition="Same package, requests, stop option, verifier and limits. Only observed examples differ.")
