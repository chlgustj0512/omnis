"""Measure the cost of recording and querying real reached writes with a fixed-size answer."""
import argparse
import io
import json
from pathlib import Path
import random
import statistics
import tempfile
import time
import zipfile

from test_value_watch import ROOT,PRIOR,FILES,call,forms,sha
from test_files import fn,entry,OPEN
from source_fixture import fixed_id
from value_history import history
from benchmark import Counts,measure
from compare import wire


def program(repeats):
    body=["var pos type:integer value:8","var total type:integer value:0",
          f"loop mode:times count:{repeats}\n@-1 loop mode:each items:[false,true,false] name:f"
          "\n@-1-1 if value:f\n@-1-1-1 then\n@-1-1-1-1 set target:pos value:0"
          "\n@-1-1-2 else\n@-1-1-2-1 set target:pos value:8"
          "\n@-1-2 const found value:propagate(file.byte_at(r,pos))"
          "\n@-1-3 match found\n@-1-3-1 case pattern:없음\n@-1-3-1-1 set target:total value:total+1"
          "\n@-1-3-2 case pattern:있음(b)\n@-1-3-2-1 set target:total value:total+b",
          "return ok(total)"]
    return fn(1,"body",[("inputFile","file.source")],"result<integer,file.error>",[OPEN,*body])+entry("integer")


def bench(out,work):
    exe=ROOT/"build/omnis.exe"
    old=work/"prior.exe"
    with zipfile.ZipFile(PRIOR/"trial-runtime.zip") as z: old.write_bytes(z.read("build/omnis.exe"))
    count=Counts()
    report={"executable":sha(exe.read_bytes()),"previous":sha(old.read_bytes()),"fixtures":{}}
    for repeats in (1,11,171):
        name=f"watch-cost-{repeats}"
        ids=lambda row:fixed_id(f"{name}/0/{row}")
        _,pkg,image=forms(exe,work,name,program(repeats))
        watched=ids("1-4")
        site=ids("1-6-1-2")
        full=call(exe,"trace-value",pkg,watched,*FILES)
        (packet,lookup)=measure(lambda:history(io.BytesIO(full),at=site,file_state="end"))
        ref=call(exe,"value-flow",pkg,"--file-offset",site)
        static=json.loads(ref)["bindings"][0]
        # Two condition arms and an initializer are possible at source level.
        assert len(static["origins"])==3
        assert packet["matched"]==2*repeats and len(packet["groups"])==1
        assert packet["groups"][0]["first"]["writer"]["id"]==ids("1-6-1-1-2-1")
        value=f"성공(성공({81*repeats}))"
        assert json.loads(full.splitlines()[-1])["value"]==value
        timings={}
        jobs=list(range(3))*5
        random.Random(17).shuffle(jobs)
        for j in jobs:
            label=("prior-run","current-run","current-watch")[j]
            start=time.perf_counter_ns()
            if j==2:
                assert call(exe,"trace-value",pkg,watched,*FILES)==full
            else:
                assert call(old if j==0 else exe,"run",pkg,*FILES).decode().strip()==value
            timings.setdefault(label,[]).append((time.perf_counter_ns()-start)/1e6)
        stats={"reads":repeats*3,"endReads":packet["matched"],"staticOrigins":len(static["origins"]),"observedWriters":1,
               "value":value,"imageBytes":image.stat().st_size,"captureBytes":len(full),"captureSha256":sha(full),
               "rawCaptureTokens":count(full.decode()),"answerTokens":count(wire(packet)),
               "query":lookup,"processMilliseconds":timings,"medianMilliseconds":{k:statistics.median(v) for k,v in timings.items()}}
        report["fixtures"][name]=stats
        if repeats==171:
            (out/"scale.ons").write_bytes(pkg.read_bytes())
            (out/"scale.watch.jsonl").write_bytes(full)
            (out/"scale.answer.json").write_bytes(wire(packet).encode())
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__); p.add_argument("--out",type=Path,required=True)
    out=p.parse_args().out
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp: record=bench(out,Path(tmp))
    (out/"costs.json").write_text(json.dumps(record,indent=2,ensure_ascii=False),encoding="utf8")
    print("Verified exact origins in 3, 33 and 513 reads and timed 45 processes.")
