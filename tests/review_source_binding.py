"""Measure name-only vs source-root-and-name candidate selection on the same pinned source."""
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
from statistics import median
import tempfile
from time import perf_counter
from unittest.mock import patch

from review_fold_file import sample
from test_source_bindings import ROOT, EXE, SourceIndex, facts, fixed_id, inspect, native, pin
import source_bindings as binding


def measured(source,size,mode):
    binder_calls = []
    def traced(args):
        code,out,err,window = sample(args)
        assert code==0,err
        if args[1]=="result-tree":
            binder_calls.append({**window,"argumentBytes":len(args[-1].encode())})
        return out
    # Both arms use the same transport, checked result, runtime and file. Only
    # the candidate bucket changes. Neither arm receives an oracle answer.
    bucket = patch.object(SourceIndex,"name_candidates",lambda idx,u:idx.by_name.get(u.name,[]))
    with (bucket if mode=="name" else nullcontext()),patch.object(binding,"native",traced):
        start = perf_counter()
        result,code = inspect([source],f"{size}-3")
        elapsed = (perf_counter()-start)*1000
    assert code==0 and result["bindings"][0]["state"]=="found"
    return result,{"ms":round(elapsed,3),"calls":len(binder_calls),"argumentBytes":sum(r["argumentBytes"] for r in binder_calls),
                   "peakBinderProcessBytes":max(r["peakWorkingSet"] for r in binder_calls)}


def main():
    report = {"task":"one preselected local read; identical snapshot and public lookup output",
              "elapsed":"in-process Python client, snapshot, C syntax child, indexing and Omnis resolver children",
              "memory":"largest peak working set of a single Omnis resolver child for this query; excludes Python and syntax child",
              "bytes":"UTF-8 data argument bodies sent to Omnis","modelCalls":0,"sizes":{}}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        path=Path(tmp)/"선택.omni"
        for size in (2,32,97):
            label=f"{size}-3"
            code="".join(f"{i} function f{i}\n{i}-1 input x type:integer\n{i}-2 output integer\n{i}-3 return x\n" for i in range(1,size+1))
            namespace=f"binder/cost/{size}"
            path.write_bytes(pin(code,namespace,0,True).encode())
            uid=fixed_id(f"{namespace}/0/{size}-1")
            assert native([EXE,"run",path,f"f{size}","--arg","17"]).strip()==b"17"
            idx=SourceIndex(facts([path]))
            checks=facts([path],oracle=True)
            site,=[r for r in checks if r[0]=="use" and r[1]==idx.path[0,label].number]
            assert idx.nodes[site[-1]].identity==uid
            runs={"name":[],"tree":[]}
            for repeat in range(3):
                views=[]
                for mode in (runs if repeat%2==0 else reversed(runs)):
                    view,cost=measured(path,size,mode)
                    views.append(view)
                    runs[mode].append(cost)
                assert views[0]==views[1] and views[0]["bindings"][0]["declaration"]["id"]==uid
            report["sizes"][str(size)]={"sourceSha256":sha256(path.read_bytes()).hexdigest(),"target":uid,
                            "runs":runs,"median":{k:{metric:median(r[metric] for r in rows) for metric in rows[0]}
                                                 for k,rows in runs.items()}}
    out=ROOT/"output/source-binding-0.23/costs.json"
    out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS 18 paired lookup observations with matching target IDs and independent execution")


if __name__=="__main__":
    main()
