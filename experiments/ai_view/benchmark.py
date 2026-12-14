"""Reproduce structural controls, three tokenizer counts, timing and working-set samples."""
import argparse
import difflib
import hashlib
import json
import platform
import re
import statistics
import subprocess
import tempfile
from pathlib import Path
from threading import Event, Thread
import time

import psutil

from compare import ARMS, SELECTED_ARMS, PythonWindow, Trial, joined, messages, py_revision, run_py, wire
from fixtures import fixtures, held_out, package, untyped
from omnis_view import EXE, PINNED, ROOT, native
from surfaces import SIZES, SURFACES
import review_representation as legacy


class Counts:
    def __init__(self):
        self.openai = {name:legacy.tiktoken.get_encoding(name) for name in ("o200k_base", "cl100k_base")}
        self.qwen = legacy.tokenizers.Tokenizer.from_file(str(legacy.DATA/"qwen-coder.json"))

    def __call__(self, text):
        return {**{k:len(v.encode_ordinary(text)) for k,v in self.openai.items()},
                "qwen":len(self.qwen.encode(text,add_special_tokens=False).ids)}


def measure(operation):
    me, stop, samples = psutil.Process(), Event(), []
    def sample():
        rss = 0
        for proc in [me,*me.children(recursive=True)]:
            try:
                rss += proc.memory_info().rss
            except (psutil.NoSuchProcess,psutil.AccessDenied):
                pass
        samples.append(rss)
    def monitor():
        while not stop.wait(.01):
            sample()
    sample()
    thread = Thread(target=monitor)
    thread.start()
    begin = time.perf_counter_ns()
    try:
        value = operation()
    finally:
        elapsed = (time.perf_counter_ns()-begin)/1e6
        stop.set()
        thread.join()
        sample()
    return value, {"wall_ms":elapsed,"samples":len(samples),"rss_base":samples[0],
                   "sampled_process_tree_rss_max":max(samples)}


def legacy_view(pkg, explicit, style, work):
    # The legacy projector has a restricted keyword dictionary. Only score it after a full ONS roundtrip.
    pinned = work/f"original-{style}.omni"
    native("unpack",pkg,pinned)
    header,*rows = pinned.read_text(encoding="utf8").splitlines()
    identities = [(line.split()[0].split("-")[-1], re.search(r' @id:"([^"]+)"',line)[1]) for line in rows]
    try:
        text = legacy.project(explicit,style)
        restored = work/f"restored-{style}.omni"
        restored.write_bytes((header+"\n"+legacy.expand(text,style,identities)).encode())
        built = work/f"restored-{style}.ons"
        native("pack",built,restored)
        if built.read_bytes() != pkg.read_bytes():
            return None
        return text
    except (KeyError, ValueError, AttributeError):
        return None


def exchange(count, instruction, case, query, view, change, receipt):
    # Offline protocol replay, no claim that a model would produce the reference change.
    fields = {"instruction":instruction,"task":case.task,"query":query,"view":view,
              "change":change,"receipt":receipt}
    return {"fields":{k:count(wire(v)) for k,v in fields.items()},"serialized_total":count(wire(fields)),
            "wire":fields}


def controls(case, pkg, work, count):
    py = case.python
    plain = untyped(py)
    assert run_py(py,case.entry) == run_py(plain,case.entry) == (case.py_before or case.before)
    python = Trial(case,pkg,"python-location")
    updated = python.view.apply(python.correct)
    python.verify(python.correct)
    assert run_py(untyped(updated),case.entry) == (case.py_after or case.after)
    views = {"python-plain":joined(plain),"python-typed":joined(py),
             "python-ast-plain":PythonWindow(plain,case.entry).source,"python-ast-typed":python.view.source,
             "omnis-explicit":native("show",pkg,"--lang","en","--explicit"),
             "omnis-compact":native("show",pkg,"--lang","en","--compact")}
    base = Trial(case,pkg,"omnis-uuid")
    views["omnis-deps-compact"] = base.view.source
    rootuid = next(n["id"] for n in base.view.document["nodes"] if n["attributes"].get("name")==case.entry and n["kind"]=="function")
    views["omnis-deps-explicit"] = native("show",pkg,rootuid,"--deps","--lang","en","--explicit")
    if case.name == "97-functions":
        signature_types = {"main.py":py["main.py"].replace("합: int = 0","합 = 0")}
        assert run_py(signature_types,case.entry) == case.before
        views["python-signatures"] = joined(signature_types)
        views["python-ast-signatures"] = PythonWindow(signature_types,case.entry).source
    for key,style in [("omnis-historical-compact",0),("omnis-historical-minimal",1)]:
        views[key] = legacy_view(pkg,views["omnis-explicit"],style,work)
    native_result = base.view.apply(base.correct)
    applied = work/"native.ons"
    uid,old,prefix = base.view.rows[base.correct["row"]]
    # Native patch can resolve readable names. Verify its result against the pinned reference.
    expression = re.sub(r'@"[a-f0-9-]{36}"', "", prefix)+str(case.new)
    revision = native("patch",pkg,base.view.revision,applied,uid,"value",expression).strip()
    assert applied.read_bytes() == native_result
    assert native("run",applied,case.entry).strip()==case.after
    receipts = {"tool":"verify","result":"verified"}
    data = {"omnis-native-patch":exchange(count,"Edit the selected value attribute using the node ID and base revision.",
             case,{"tool":"focus","entry":case.entry},{"rev":base.view.revision,"code":base.view.text},
             {"tool":"patch","base":base.view.revision,"id":uid,"field":"value","value":expression},
             {**receipts,"revision":revision})}
    for key,src0,src1 in [("plain",plain,untyped(updated)),("typed",py,updated)]:
        patch = "".join("".join(difflib.unified_diff(src0[f].splitlines(True),src1[f].splitlines(True),
                         "a/"+f,"b/"+f)) for f in src0 if src0[f]!=src1[f])
        where = work/("diff-"+key)
        where.mkdir()
        for f,content in src0.items():
            (where/f).write_bytes(content.encode())
        subprocess.run(["git","-c","core.autocrlf=false","-c","apply.whitespace=nowarn","apply","-"],cwd=where,input=patch.encode(),
                       capture_output=True,check=True)
        assert all((where/f).read_bytes()==v.encode() for f,v in src1.items())
        data["python-diff-"+key] = exchange(count,"Return a unified diff against the supplied files and revision.",
             case,{"tool":"read","entry":case.entry},{"rev":py_revision(src0),"files":src0},
             {"tool":"apply","base":py_revision(src0),"diff":patch},
             {**receipts,"revision":py_revision(src1)})
        focus = PythonWindow(src0,case.entry)
        minimal_diff = "".join("".join(difflib.unified_diff(src0[f].splitlines(True),src1[f].splitlines(True),
                            "a/"+f,"b/"+f,n=0)) for f in src0 if src0[f]!=src1[f])
        for f,content in src0.items():
            (where/f).write_bytes(content.encode())
        subprocess.run(["git","-c","core.autocrlf=false","apply","--unidiff-zero","-"],
                       cwd=where,input=minimal_diff.encode(),capture_output=True,check=True)
        assert all((where/f).read_bytes()==v.encode() for f,v in src1.items())
        data["python-focused-diff-"+key] = exchange(count,
             "Return a zero-context unified diff. Labels are file/line/byte-column. Validate base revision.",
             case,{"tool":"focus","entry":case.entry},{"rev":py_revision(src0),"code":focus.text},
             {"tool":"apply","base":py_revision(src0),"diff":minimal_diff},{**receipts,"revision":py_revision(src1)})
    resource = {}
    for arm in ARMS:
        def reference():
            trial = Trial(case,pkg,arm)
            trial.verify(trial.correct)
            return trial
        series = []
        for _ in range(3):
            trial,sample = measure(reference)
            series.append(sample)
        resource[arm] = series
        msgs = messages(trial)
        data[arm] = {"wire":{"messages":msgs,"edit":trial.correct,"receipt":receipts},
                     "serialized_total":count(wire({"messages":msgs,"edit":trial.correct,"receipt":receipts})),
                     "context":count(trial.view.text),"change":count(wire(trial.correct))}
    directory = {n["id"]:n["attributes"].get("name") for n in base.view.document["nodes"] if n["id"] in base.view.document["roots"]}
    direct = data["omnis-short"]["wire"]
    indexed = {"lookup":{"tool":"list-roots"},"directory":directory,"select":{"root":rootuid},"then":direct}
    data["omnis-index-first"] = {"serialized_total":count(wire(indexed)),"wire":indexed}
    return {"entry":case.entry,"task":case.task,"before":case.before,"after":case.after,
            "python_scope":python.view.scope,"root":rootuid,"rev":base.view.revision,
            "views":{k:{"tokens":count(v),"bytes":len(v.encode()),"text":v} if v is not None else None
                     for k,v in views.items()},"reference_transactions":data,"verification_samples":resource}


def summarize_model(out, count):
    records = [json.loads(x) for x in (out/"model-trials.jsonl").read_bytes().splitlines()]
    keys = {(r["case"],r["arm"],r["seed"]) for r in records}
    meta = json.loads((out/"model-config.json").read_bytes())
    cases = held_out() if meta.get("suite")=="duplicate-literal-holdout" else fixtures()
    arms = ARMS
    if meta.get("suite")=="preselected-literals":
        cases = [*fixtures(),*held_out()]
        arms = SELECTED_ARMS
    if meta.get("suite")=="preselected-derived":
        from derived_trials import derived
        cases, arms = derived(), SELECTED_ARMS
    if meta.get("suite")=="representation-controls":
        cases = [c for c in cases if c.name in SIZES]
        arms = ["python-ast","omnis-deps"] if meta.get("rowHints") else SURFACES
    if meta.get("suite")=="focused-duplicate-literals":
        cases, arms = held_out(), ["python-ast","omnis-deps"]
    assert len(keys)==len(records) and keys=={(c.name,a,s) for c in cases for a in arms for s in (17,29)}
    summary = {}
    for arm in arms:
        rows = [x for x in records if x["arm"]==arm]
        attempts = [a for r in rows for a in r["attempts"]]
        successes = sum(r["success"] for r in rows)
        counts = [a["counts"] for a in attempts]
        assert all(0<c["prompt_eval_count"]<8192 and c["eval_count"]>0 for c in counts)
        all_tokens = sum(c["prompt_eval_count"]+c["eval_count"] for c in counts)
        # Traffic at the model/tool boundary: re-sent history on retry, plus each verifier receipt.
        serial = {k:0 for k in count("")}
        receipt_cost = serial.copy()
        for ticket,a in ((row["expected"]["window"],attempt) for row in rows for attempt in row["attempts"]):
            payload = {"messages":a["messages"],"format":a.get("format","json"),"reply":a["reply"],
                       "receipt":a["receipt"]}
            if "dispatch" in a:
                payload["dispatch"] = a["dispatch"]
                # Early diff rejections kept the proposed fields in the trace. Count the
                # revision bound by the channel as well, for every attempted diff.
                if isinstance(a["dispatch"],dict) and "diff" in a["dispatch"]:
                    payload["dispatch"] = {"window":ticket, **a["dispatch"]}
            for k,v in count(wire(payload)).items():
                serial[k] += v
        for r in rows:
            for k,v in count(wire(r["attempts"][-1]["receipt"])).items():
                receipt_cost[k]+=v
        summary[arm] = {"trials":len(rows),"verified":successes,"retry_count":len(attempts)-len(rows),
                        "rejected_attempts":len(attempts)-successes,"model_tokens_all_attempts":all_tokens,
                        "model_tokens_per_verified":all_tokens/successes if successes else None,
                        "serialized_total_tokens":serial,
                        "serialized_per_verified":{k:v/successes if successes else None for k,v in serial.items()},
                        "final_receipt_tokens_including_failed_jobs":receipt_cost,
                        "wall_seconds_median":statistics.median(r["seconds"] for r in rows),
                        "all_wall_seconds_per_verified":sum(r["seconds"] for r in rows)/successes if successes else None}
    (out/"model-summary.json").write_text(json.dumps(summary,ensure_ascii=False,indent=2),encoding="utf8")


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--model-summary",action="store_true")
    args=p.parse_args()
    args.out.mkdir(parents=True,exist_ok=True)
    counts=Counts()
    if args.model_summary:
        summarize_model(args.out,counts)
        return
    report={"platform":platform.platform(),"python":platform.python_version(),"sha256_exe":hashlib.sha256(EXE.read_bytes()).hexdigest(),
            "tokenizer_versions":[legacy.tiktoken.__version__,legacy.tokenizers.__version__],
            "tokenizer_sha256":{f.name:hashlib.sha256(f.read_bytes()).hexdigest() for f in legacy.DATA.iterdir() if f.is_file()},
            "cases":{}}
    with tempfile.TemporaryDirectory() as folder:
        for case in fixtures():
            work=Path(folder)/case.name
            work.mkdir()
            report["cases"][case.name]=controls(case,package(case,work),work,counts)
            print(case.name,"verified",flush=True)
    (args.out/"comparison.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf8")


if __name__=="__main__":
    main()
