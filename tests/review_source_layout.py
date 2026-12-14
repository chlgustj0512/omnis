"""Check the one-statement client and measure the cost of reading a full structure map."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
from random import Random
from statistics import median
import subprocess
import sys
import tempfile

from review_fold_file import sample
from test_source_layout import ENTRIES, EXAMPLE, PROBE, ROOT, SOURCE, command, seed_table, unbox

sys.path.insert(0,str(ROOT/"experiments/ai_view"))
from benchmark import Counts
from source_statement import READER


def lookup(path, label, *flags, code=0):
    args = [sys.executable,"-X","utf8",str(ROOT/"experiments/ai_view/source_statement.py"),path,label,*flags]
    p = subprocess.run(args,capture_output=True,timeout=60)
    assert p.returncode==code,(p.stderr,p.stdout[:200])
    return p.stdout


def review(out):
    exe=ROOT/"build/omnis.exe"
    totals=Counts()
    sample_text=EXAMPLE.read_bytes()
    digest=sha256(sample_text).hexdigest()
    selected=lookup(EXAMPLE,"1-2")
    row=json.loads(selected)
    start,end=row["byteRange"]
    assert row["status"]=="found" and row["sourceSha256"]==digest and row["text"].encode()==sample_text[start:end]
    assert row["parent"]=={"kind":"statement","path":"1","numberAt":53}
    assert lookup(EXAMPLE,"1-2","--expect-sha256",digest)==selected
    assert json.loads(lookup(EXAMPLE,"1"))["parent"]=={"kind":"none"}
    assert json.loads(lookup(EXAMPLE,"900000",code=1))["status"]=="missing"
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        temp=Path(folder)/"입력.omni"
        temp.write_bytes(sample_text.replace(b"22",b"23"))
        stale=json.loads(lookup(temp,"1-2","--expect-sha256",digest,code=1))
        assert stale["status"]=="stale" and stale["sourceSha256"]==sha256(temp.read_bytes()).hexdigest() and "text" not in stale
        temp.write_bytes(b"8-2 return 3\n")
        error=json.loads(lookup(temp,"8-2",code=2))
        assert error["status"]=="error" and error["code"]=="E_PATH" and error["byteOffset"]==0
        assert not lookup(temp,"0-1",code=2)
        lines=[f"1-{i} return 0\n" for i in range(1,4096)]+["1 function main\n"]
        Random(93).shuffle(lines)
        temp.write_bytes("".join(lines).encode())
        runs={}
        for key,target in (("example",EXAMPLE),("self",SOURCE),("4096",temp)):
            commands={"seed":[PROBE,target],"omnis":[*command(exe,READER,ENTRIES,target),"--require-ok"]}
            measurements={name:[] for name in commands}
            reply_sizes={}
            for repetition in range(3):
                tables={}
                for name in (commands if repetition%2==0 else reversed(commands)):
                    status,stdout,stderr,stats=sample(commands[name])
                    assert status==0 and not stderr
                    tables[name]=seed_table(stdout) if name=="seed" else unbox(json.loads(stdout)["root"]["payload"])
                    measurements[name].append(stats)
                    reply_sizes[name]=len(stdout)
                assert tables["seed"]==tables["omnis"] and tables["seed"]["bytes"]==target.stat().st_size
            runs[key]={"bytes":target.stat().st_size,"nodes":len(tables["seed"]["rows"]),"paths":{}}
            for name,samples in measurements.items():
                runs[key]["paths"][name]={"fullReplyBytes":reply_sizes[name],"runs":samples,
                    "medianMs":median(r["ms"] for r in samples),
                    "medianPeakWorkingSetBytes":median(r["peakWorkingSet"] for r in samples)}
    # Count the documented read-only request and exact UTF-8 response body. No model was called.
    reply=selected.decode("utf8").rstrip("\r\n")
    request=json.dumps({"tool":"source_statement","file":EXAMPLE.name,"path":"1-2"},ensure_ascii=False,separators=(",",":"))
    result={"engine":sha256(exe.read_bytes()).hexdigest(),"reader":sha256(READER.read_bytes()).hexdigest(),
            "query":{"selector":"1-2","example":row,"statusChecks":["found","missing","stale","error"],
                     "requestTokens":totals(request),"responseTokens":totals(reply),"modelCalls":0},
            "probe":sha256(PROBE.read_bytes()).hexdigest(),"fullRuns":runs}
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS one-statement CLI, revision and absence states, 3 tokenizers, 18 paired full-map processes")


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--output",type=Path,required=True)
    args=p.parse_args()
    if args.output.exists():
        p.error("Use a fresh measurement path to preserve the previous sample.")
    review(args.output)
