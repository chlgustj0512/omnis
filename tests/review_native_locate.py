"""Known-address retrieval only. Compare three singles with one batch of exactly the same rows."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from statistics import median

from review_source_layout import Counts
from review_build_layout import OUT
from review_fold_file import sample
from test_build_layout import TOOL, PACKAGE, EXAMPLE, STAGE, FILES, digest, ok

def wire(data):
    return json.dumps(data,ensure_ascii=False,separators=(",",":"))

def measure(path,selectors,counts,grouped):
    queries=[selectors] if grouped else [[label] for label in selectors]
    expected=digest(path)
    times=[]
    tokens={}
    messages=[]
    merged=None
    for keys in queries:
        request=wire({"tool":"locate","file":path.name,"keys":keys,"expectSha256":expected})
        status,payload,err,cost=sample([TOOL,"locate",path,*keys,"--expect-sha256",expected])
        assert status==0 and not err,err
        response=payload.decode().rstrip("\r\n")
        value=json.loads(response)
        assert value["fileSha256"]==expected
        rows=value.pop("statements")
        assert len(rows)==len(keys)
        for key,row in zip(keys,rows,strict=True):
            assert key in (row["path"],row.get("id")) and row["text"]
        if merged is None:
            merged={**value,"statements":[]}
        assert {k:v for k,v in merged.items() if k!="statements"}==value
        merged["statements"].extend(rows)
        for message in (request,response):
            for name,count in counts(message).items():
                tokens[name]=tokens.get(name,0)+count
        messages.append([request,response])
        times.append(cost)
    return merged,{"calls":len(queries),"ms":round(sum(c["ms"] for c in times),3),
                   "peakWorkingSet":max(c["peakWorkingSet"] for c in times),
                   "requestResponseTokens":tokens,"messages":messages}

def main(out):
    counts=Counts()
    package=json.loads(ok(TOOL,"locate",PACKAGE))
    cases={"source":(EXAMPLE,["1-2","1","2-4"]),
           "package":(PACKAGE,[r["id"] for r in package["statements"][:3]]),
           "checker":(STAGE/"contracts.omni",["507","524","527"]),
           "generator":(STAGE/"generator.omni",["721","721-7","721-7-1"])}
    report={"toolSha256":{name:digest(STAGE/name) for name in FILES},
            "scope":"fixed known addresses; JSON tool request and reply bodies; no inference, discovery, editing or retries",
            "modelCalls":0,"cases":{}}
    for name,(source,selectors) in cases.items():
        modes={"separate":[],"batch":[]}
        reference=None
        for run in range(4):
            for mode in (list(modes) if run%2==0 else reversed(modes)):
                value,cost=measure(source,selectors,counts,mode=="batch")
                if reference is None: reference=value
                assert value==reference
                records=modes[mode]
                if records:
                    assert cost.pop("messages")==records[0]["messages"]
                    assert cost["requestResponseTokens"]==records[0]["requestResponseTokens"]
                records.append(cost)
        report["cases"][name]={"equalMergedResultSha256":sha256(wire(reference).encode()).hexdigest(),
            "samples":modes,"summary":{key:{"medianMs":round(median(r["ms"] for r in runs),3),
            "medianPeakWorkingSet":median(r["peakWorkingSet"] for r in runs),
            "requestResponseTokens":runs[0]["requestResponseTokens"]} for key,runs in modes.items()}}
        print(name,report["cases"][name]["summary"],flush=True)
    out.mkdir(exist_ok=True,parents=True)
    (out/"queries.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")

if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=OUT)
    main(parser.parse_args().out)
