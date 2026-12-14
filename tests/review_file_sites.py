"""Measure the real serialized lookup and verified model-free edits on identical fixtures."""
import argparse
import json
from pathlib import Path
import statistics
import sys
import tempfile
import time
import zipfile

from test_file_sites import ROOT, PRIOR, call, sha
sys.path.insert(0,str(ROOT/"experiments/ai_view"))
from benchmark import Counts, measure
from compare import wire
from file_site_trials import CASES, LANGS, MODES, expected, input_paths, prepare, python_source, run_python, verify
from repair_file_offset import AmbiguousInput, repair


def direct(out,case,lang):
    om_row,_,_,expected_output,position=expected(case)
    paths=input_paths(out,case)
    if lang=="python":
        events,_=run_python(python_source(case),paths)
        ends={(e["grant"],e["row"]) for e in events if e["state"]=="end"}
        row=next(iter(ends))[1] if len(ends)==1 else "ask"
        assert verify(out,case,lang,wire({"row":row,"new":position}))
        return {"decision":"ask" if row=="ask" else "edit","row":row}
    options=[v for p in paths for v in ("--read-file",p)]
    with tempfile.TemporaryDirectory() as folder:
        dest=Path(folder)/"candidate.ons"
        try:
            info=repair(out/(case+".jsonl"),out/(case+".ons"),dest,None,position,expected_output,options)
        except AmbiguousInput as exc:
            if om_row!="ask" or exc.choices!=[1,2] or dest.exists(): raise
            return {"decision":"ask","inputs":exc.choices}
        assert info["verifiedOutput"]==expected_output and dest.exists()
        return {"decision":"edit","receipt":info}


def review(out):
    counts=Counts()
    captures={}
    for case in CASES:
        costs={}
        requests={}
        automatic={}
        for lang in LANGS:
            for mode in MODES:
                samples=[]
                for _ in range(3):
                    (query,data),stats=measure(lambda:prepare(out,case,lang,mode))
                    samples.append(stats)
                tokens=[counts(wire(item)) for item in (query,data)]
                costs[lang+"-"+mode]={"requestAndReply":{k:sum(x[k] for x in tokens) for k in tokens[0]},
                                      "samples":samples}
            om_row,py_row,_,_,position=expected(case)
            proposal={"row":om_row if lang=="omnis" else py_row,"new":position}
            ok,stats=measure(lambda:verify(out,case,lang,wire(proposal)))
            assert ok
            requests[lang]={"referenceProposal":proposal,"checked":ok,"samples":stats}
            answer,timing=measure(lambda:direct(out,case,lang))
            automatic[lang]={"answer":answer,"samples":timing}
        captures[case]={"lookup":costs,"referenceEdit":requests,"withoutModel":automatic}
    exe=ROOT/"build/omnis.exe"
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        old=Path(folder)/"old.exe"
        with zipfile.ZipFile(PRIOR/"trial-runtime.zip") as z: old.write_bytes(z.read("build/omnis.exe"))
        assert sha(old.read_bytes())==json.loads((PRIOR/"manifest.json").read_bytes())["executable"]
        timing={}
        for case in ("marker","medium","repeated"):
            pkg=out/(case+".ons")
            grants=[a for path in input_paths(out,case) for a in ("--read-file",path)]
            modes=[("previous-run",old,"run"),("current-run",exe,"run"),("current-trace",exe,"trace-files")]
            records={k:{"ms":[]} for k,_,_ in modes}
            result=json.loads((out/(case+".jsonl")).read_bytes().splitlines()[-1])["value"]
            for sample in range(5):
                first=sample%3
                for label,binary,cmd in modes[first:]+modes[:first]:
                    start=time.perf_counter_ns()
                    raw=call(binary,cmd,pkg,*grants)
                    records[label]["ms"].append((time.perf_counter_ns()-start)/1e6)
                    if cmd=="run": assert raw.decode().strip()==result
                    else: assert raw==(out/(case+".jsonl")).read_bytes()
            for values in records.values(): values["medianMs"]=statistics.median(values["ms"])
            timing[case]=records
    return {"executable":sha(exe.read_bytes()),"cases":captures,"timedRuns":timing}


if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--out",type=Path,required=True)
    dest=cli.parse_args().out
    (dest/"lookup.json").write_text(json.dumps(review(dest),ensure_ascii=False,indent=2),encoding="utf8")
    print("Verified five paired controls, three tokenizers, ten reference decisions, 45 timed runs.")
