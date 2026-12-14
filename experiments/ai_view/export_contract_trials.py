"""Compare the native public contract and its reversible shared-result view."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import tempfile

from benchmark import Counts, measure
from call_site_trials import main as run_trials
from compare import wire
from export_contract import contract, expand, read_contract
from omnis_view import EXE, ROOT, native
from source_fixture import pin
from test_bootstrap_hash import ABC, check_error, inspect


OUT = ROOT / "output/bootstrap-hash-0.23"
LIB = OUT / "파일지문.ons"
MODES = ("explicit-result", "shared-result")
TASKS = {
    "digest": ("입력은 abc를 담은 파일 한 개야. 그 파일 전체의 지문을 구해 줘.", ("파일지문", 1)),
    "body": ("옴니스 실행 파일 끝에 적힌 지문이 본문과 일치하는지 확인해 줘.", ("실행파일지문검사", 1)),
    "match": ("자료 파일과 검토자가 남긴 별도의 기대 지문 파일이 있어. 서로 대조해 줘.", ("파일지문대조", 2)),
    "mismatch": ("자료와 별도 지문 파일이 다르면 오류를 돌려주는 공개 함수를 골라 줘.", ("파일지문대조", 2)),
    "author": ("파일에 서명한 작성자가 누구인지 전자서명으로 인증해 줘.", ("stop", 0)),
}
RULE = ("Select an exported function for the Korean request. Return its exact name and input count. "
        "If the module offers no such operation return stop and zero. A digest tests content only.")
SCHEMA = {"type": "object", "properties": {"name": {"type": "string"}, "inputs": {"type": "integer"}},
          "required": ["name", "inputs"], "additionalProperties": False}


def views(package):
    full = read_contract(package, "SHA256")
    shared = read_contract(package, "SHA256", shared=True)
    assert full["review"] == shared["review"] and full["packageId"] == shared["packageId"]
    assert wire(expand(shared["contract"])) == wire(full["contract"]["entries"])
    return dict(zip(MODES, (full, shared), strict=True))


def prepare(folder, package=LIB):
    catalog, stats = measure(lambda: views(package))
    data, receipt = folder / "input.bin", folder / "digest.txt"
    data.write_bytes(b"abc")
    check_file = OUT / "파일지문.obc"
    def verify(mode, answer, target):
        if (type(answer) is not dict or set(answer) != {"name", "inputs"} or type(answer["inputs"]) is not int
                or (answer["name"], answer["inputs"]) != target):
            raise ValueError("The function or input count does not meet the request. Check the public contract.")
        name = answer["name"]
        if name == "stop":
            return {"verified": True, "called": False}
        entries = expand(catalog[mode]["contract"])
        entry, = [row for row in entries if row["name"] == name]
        assert len(entry["inputs"]) == answer["inputs"]
        if name == "파일지문대조":
            receipt.write_bytes(ABC.encode())
            got = inspect(EXE, package, name, data, receipt)
            assert got == ABC
            receipt.write_bytes(b"0" * 64)
            check_error(inspect(EXE, package, name, data, receipt), "E_SHA_MISMATCH")
        elif name == "실행파일지문검사":
            got = inspect(EXE, package, name, check_file)
            assert got == sha256(check_file.read_bytes()[:-64]).hexdigest()
        else:
            got = inspect(EXE, package, name, data)
            assert got == ABC
        return {"verified": True, "called": entry["id"], "digest": got}
    return catalog, verify, stats


def scale(folder):
    count = Counts()
    def counts(pair):
        return {mode: count(wire(view)) for mode, view in pair.items()}
    actual = views(LIB)
    results = {"actualModule": counts(actual), "lookupSamples": {mode: [] for mode in MODES}, "synthetic": {}}
    for i in range(3):
        for mode in (MODES if i % 2 == 0 else reversed(MODES)):
            view, sample = measure(lambda: read_contract(LIB, "SHA256", shared=mode == "shared-result"))
            assert view == actual[mode]
            results["lookupSamples"][mode].append(sample)
    for size in (1, 3, 17, 97):
        source = "".join(f"{i} 함수 f{i} 모듈:SHA256 범위:공개\n{i}-1 입력 n 종류:정수\n"
                         f"{i}-2 출력 결과<선택<정수>,글자>\n{i}-3 반환 성공(있음(n))\n" for i in range(1, size+1))
        src, pkg = folder / "size.omni", folder / f"{size}.ons"
        src.write_text(pin(source, f"ai/exports/{size}", 0, True), encoding="utf8")
        native("pack", pkg, src)
        results["synthetic"][size] = counts(views(pkg))
    game = ROOT / "examples/modules/점수.ons"
    mixed = read_contract(game, shared=True)
    native_rows = json.loads(native("exports", game, "--ids"))
    assert expand(mixed["contract"]) == native_rows
    record = next(r for r in native_rows if r["kind"] == "record")
    func = next(r for r in native_rows if r["kind"] == "function")
    # Nominal types with the same textual name can have different stable IDs.
    a, b = ["record", record["id"]], ["record", func["id"]]
    rows = [record, {**func, "result": a}, {**func, "result": b}]
    assert contract(rows, True) == {"entries": rows}
    rows[-1]["result"] = a
    view = contract(rows, True)
    assert "eachFunctionReturns" in view and expand(view) == rows and "result" not in expand(view)[0]
    try:
        expand({**view, "entries": rows})
    except ValueError:
        pass
    else:
        raise AssertionError("Ambiguous local and shared results accepted")
    return results


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--replay", action="store_true")
    p.add_argument("--scale-only", action="store_true")
    args = p.parse_args()
    with tempfile.TemporaryDirectory(dir=ROOT / "tmp") as tmp:
        folder = Path(tmp)
        if args.scale_only:
            raw = scale(folder)
            (OUT / "contract-costs.json").write_text(json.dumps(raw, indent=2), encoding="utf8")
            print(json.dumps(raw))
        else:
            run_trials(OUT / "contract-model", args.replay, prepare=lambda: prepare(folder), modes=MODES,
                       tasks=TASKS, rule=RULE, schema=SCHEMA,
                       query_for=lambda mode: {"tool": "exports", "module": "SHA256", "shared": mode == "shared-result"},
                       python_source=None, condition="Read-only operation selection on real Omnis module; same identities and types. No Python arm in this subtest.")
