"""Time exact change verification separately from package I/O and native impact queries."""
import argparse
import copy
import gc
import hashlib
import json
from pathlib import Path
import tempfile
import time
import tracemalloc

import refactor
from omnis_view import EXE, native
from refactor_cases import pin


def sample(fn):
    begin=time.perf_counter_ns()
    fn()
    return (time.perf_counter_ns()-begin)/1e6


def copy_validator(session,candidate,expected):
    """Validation algorithm used before the two full-document copies were removed."""
    actual=copy.deepcopy(candidate)
    original=copy.deepcopy(session.doc)
    if actual["revision"]==original["revision"]:
        raise ValueError("revision did not change")
    original["revision"]=actual["revision"]
    if session.operation=="rename":
        for n in original["nodes"]:
            if n["id"] in expected:
                n["attributes"]["name"]=expected[n["id"]]
    else:
        index={n["id"]:n for n in actual["nodes"]}
        for n in original["nodes"]:
            if n["id"] in expected:
                edges=index[n["id"]]["children"]
                if [e["id"] for e in edges]!=expected[n["id"]]:
                    raise ValueError("unexpected child order")
                n["children"]=edges
    if actual!=original:
        raise ValueError("unexpected change to package or bindings")


def run(work, count, op):
    # Only the selected name or the order of two statements changes at each size.
    case=f"scale-{count}"
    src=("1 function main\n1-1 output integer\n1-2 var x type:integer value:0\n"
         +"1-3 const a0 type:integer value:0\n"
         +"".join(f"1-{i+3} set target:x value:x+0\n" for i in range(1,count))
         +f"1-{count+3} set target:x value:x+1\n1-{count+4} set target:x value:x*2\n"
         +f"1-{count+5} return x\n")
    file=work/"source.omni"
    file.write_bytes(pin(src,case,0,True).encode())
    pkg=work/"base.ons"
    native("pack",pkg,file)
    t=time.perf_counter_ns()
    session=refactor.Refactor(pkg,op,address="path")
    view_ms=(time.perf_counter_ns()-t)/1e6
    cmd=({"row":"1-3","old":"a0","new":"bonus"} if op=="rename" else
         {"rows":[f"1-{count+4}"],"place":"before","anchor":f"1-{count+3}"})
    dest=work/"candidate.ons"
    t=time.perf_counter_ns()
    session.apply(cmd,dest)
    apply_ms=(time.perf_counter_ns()-t)/1e6
    candidate=json.loads(dest.read_bytes())
    expected=session.plan(cmd)[3]
    assert native("run",dest).strip()==("2" if op=="rename" else "1")
    verify=lambda:session.validate(candidate,expected)
    algorithms={"current":verify,"copy":lambda:copy_validator(session,candidate,expected)}
    samples={k:{"ms":[],"peak_bytes":[]} for k in algorithms}
    for i in range(11):
        for k in list(algorithms)[::1 if i%2==0 else -1]:
            samples[k]["ms"].append(sample(algorithms[k]))
    for i in range(3):
        for k in list(algorithms)[::1 if i%2==0 else -1]:
            gc.collect()
            tracemalloc.start()
            try:
                algorithms[k]()
                samples[k]["peak_bytes"].append(tracemalloc.get_traced_memory()[1])
            finally:
                tracemalloc.stop()
    return {"nodes":len(session.nodes),"view_ms":view_ms,"apply_ms":apply_ms,
            "algorithms":samples,
            "source_revision":session.doc["revision"],"candidate_sha256":hashlib.sha256(dest.read_bytes()).hexdigest()}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    result={"native_sha256":hashlib.sha256(EXE.read_bytes()).hexdigest(),
            "client_sha256":hashlib.sha256(Path(refactor.__file__).read_bytes()).hexdigest(),"cases":{}}
    with tempfile.TemporaryDirectory() as tmp:
        for count in (1,96,1000):
            for op in ("rename","move"):
                key=f"{op}-{count}"
                folder=Path(tmp)/key
                folder.mkdir()
                result["cases"][key]=run(folder,count,op)
    args.out.parent.mkdir(parents=True,exist_ok=True)
    args.out.write_text(json.dumps(result,indent=2),encoding="utf8")


if __name__=="__main__":
    main()
