"""Compare function selection and explicit abstention on two running implementations."""
import argparse
from hashlib import sha256
import inspect
import json
from pathlib import Path
import tempfile

from benchmark import measure
from call_site_trials import main as run_trials
from export_contract import FunctionChoice
from export_contract_trials import ABC, RULE, SCHEMA, prepare
from hash_examples import EXE, LIB, OUT, QUESTIONS, ROOT, snapshot
import hash_python_control as py
from test_bootstrap_hash import inspect as run_omnis


MODES = ("omnis-contract", "omnis-choice", "python-contract", "python-choice")
CHOICE_RULE = ("Select an exported function for the Korean request by choosing call: plus its exact name. "
               "If the module offers no such operation choose skip. A digest tests content only. "
               "The tool fills in the input count from the selected entry.")
FUNCTIONS = (py.파일지문, py.실행파일지문검사, py.파일지문대조)
TRIAL_TASKS = {key:(text,(key,target)) for key,(text,target) in QUESTIONS.items()}


def python_view():
    source = Path(py.__file__).read_bytes()
    rows = []
    for fn in FUNCTIONS:
        signature = inspect.signature(fn)
        rows.append({"kind":"function", "name":fn.__name__, "id":f"{py.__name__}.{fn.__name__}",
                     "inputs":[{"name":p.name, "type":p.annotation.__name__} for p in signature.parameters.values()],
                     "result":signature.return_annotation.__name__})
    return {"packageId":py.__name__, "review":sha256(source).hexdigest(), "contract":{"entries":rows}}


def protocol(mode, view):
    return (CHOICE_RULE, FunctionChoice(view).schema()) if mode.endswith("-choice") else (RULE, SCHEMA)


def fixtures(folder):
    pinned = snapshot(folder)
    views, omnis_verify, host = prepare(folder, pinned)
    py_view, py_host = measure(python_view)
    contracts = {"omnis": views["explicit-result"], "python": py_view}
    menus = {language:FunctionChoice(contract) for language,contract in contracts.items()}
    data, receipt = folder/"py-data", folder/"py-receipt"
    data.write_bytes(b"abc")
    image = LIB.with_suffix(".obc")
    expected_body = sha256(image.read_bytes()[:-64]).hexdigest()
    def verify(mode, answer, job):
        key, target = job
        language = mode.split("-")[0]
        if mode.endswith("-choice"):
            resolved = menus[language].resolve(answer, contracts[language])
            answer = ({"name":"stop","inputs":0} if resolved["kind"] == "skip" else
                      {"name":resolved["name"], "inputs":resolved["inputs"]})
        if language == "omnis":
            result = omnis_verify("explicit-result", answer, target)
            if mode.endswith("-choice") and result["called"]:
                assert result["called"] == resolved["id"]
            if key == "sealed-as-data":
                result["digest"] = run_omnis(EXE, pinned, answer["name"], image)
                assert result["digest"] == sha256(image.read_bytes()).hexdigest() != expected_body
            return result
        if (type(answer) is not dict or set(answer) != {"name","inputs"} or type(answer["inputs"]) is not int
                or (answer["name"],answer["inputs"]) != target):
            raise ValueError("The function or input count does not meet the request. Check the public contract.")
        name = answer["name"]
        if name == "stop":
            return {"verified":True,"called":False}
        fn, = [f for f in FUNCTIONS if f.__name__ == name]
        if fn is py.파일지문대조:
            receipt.write_bytes(ABC.encode())
            digest = fn(data, receipt)
            assert digest == ABC
            receipt.write_bytes(b"0"*64)
            try:
                fn(data, receipt)
            except ValueError as exc:
                assert str(exc) == "E_SHA_MISMATCH"
            else:
                raise AssertionError("Python accepted a mismatched digest")
        elif fn is py.실행파일지문검사:
            digest = fn(image)
            assert digest == expected_body
        else:
            if key == "sealed-as-data":
                digest = fn(image)
                assert digest == sha256(image.read_bytes()).hexdigest() != expected_body
            else:
                digest = fn(data)
                assert digest == ABC
        return {"verified":True,"called":f"{py.__name__}.{name}","digest":digest}
    return {mode:contracts[mode.split("-")[0]] for mode in MODES}, verify, {"omnisPair":host, "python":py_host}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--model", required=True, choices=["qwen2.5-coder:7b","llama3.1:8b"])
    p.add_argument("--replay", action="store_true")
    p.add_argument("--out", type=Path, default=OUT/"choices")
    args = p.parse_args()
    dest = args.out / args.model.replace(":","-")
    if args.replay:
        assert json.loads((dest/"config.json").read_bytes())["model"] == args.model
    elif (dest/"tasks.jsonl").exists():
        p.error("Use a fresh output folder or --replay.")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        run_trials(dest, args.replay, prepare=lambda:fixtures(Path(tmp)), tasks=TRIAL_TASKS, modes=MODES,
                   protocol_for=protocol, model_name=args.model,
                   query_for=lambda mode:{"tool":"exports","module":"SHA256","selection":mode.endswith("-choice")},
                   python_source=Path(py.__file__).read_text(encoding="utf8"),
                   condition="Same eight selection tasks, two seeds, two reply protocols per language. Python raises exceptions and has no nominal ID or nested task result guarantee.")
