"""Compare observed, verified answers for one known member across collection sizes."""
import argparse
import io
import json
from pathlib import Path
import random
import statistics
import tempfile
import time
import zipfile

from test_member_trace import ROOT,PRIOR,save,sha,forms,fn,call,explain
from source_fixture import fixed_id
from benchmark import Counts,measure
from compare import wire


def example(n):
    return fn(1,"main",[],"list<integer>",["const first value:5","const second value:7",
        "var xs type:list<integer> value:[]","var turn type:integer value:0",
        f"loop mode:times count:{n}\n@-1 if value:(turn%2)=0\n@-1-1 then\n@-1-1-1 set target:xs value:list.append(xs,first)"
        "\n@-1-2 else\n@-1-2-1 set target:xs value:list.append(xs,second)\n@-2 set target:turn value:turn+1","return xs"])


def bench(out):
    exe=ROOT/"build/omnis.exe"
    counts=Counts()
    report={"runtime":sha(exe.read_bytes()),"sizes":[]}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        old=work/"prior.exe"
        with zipfile.ZipFile(PRIOR/"trial-runtime.zip") as z: old.write_bytes(z.read("build/omnis.exe"))
        report["previous"]=sha(old.read_bytes())
        for n in (3,65,1025):
            name=f"members-{n}"
            source=example(n)
            _,pkg,image=forms(exe,work,name,source)
            expected=[5 if k%2==0 else 7 for k in range(n)]
            chosen=n-1
            complete=call(old,"run",pkg)
            assert json.loads(complete)==expected and call(exe,"run",pkg)==complete
            value=call(exe,"result-at",pkg,"--member",str(chosen))
            projection=json.loads(value)
            assert projection["value"]==str(expected[chosen-1]) and projection["artifactSha256"]==sha(pkg.read_bytes())
            raw=call(exe,"trace-operands",pkg,"--members")
            old_trace=call(old,"trace-operands",pkg)
            assert not explain(io.BytesIO(old_trace))["allDataOriginsTraced"]
            packet,cost=measure(lambda:explain(io.BytesIO(raw),member_path=[str(chosen)]))
            assert packet["allDataOriginsTraced"] and any(r[1]=="literal" and r[7]=="7" and
                packet["sites"][str(r[2])]["id"]==fixed_id(f"{name}/0/1-3") for r in packet["steps"])
            assert all(r[1]!="literal" or r[7]=="7" for r in packet["steps"])
            times={}
            order=["previousFullOutput","currentFullOutput","currentMember","currentTrace"]*5
            random.Random(45).shuffle(order)
            for mode in order:
                start=time.perf_counter_ns()
                if mode=="currentMember":
                    assert json.loads(call(exe,"result-at",pkg,"--member",str(chosen)))["value"]=="7"
                elif mode=="currentTrace":
                    assert call(exe,"trace-operands",pkg,"--members")==raw
                else:
                    got=call(old if mode=="previousFullOutput" else exe,"run",pkg)
                    assert json.loads(got)[chosen-1]==7
                times.setdefault(mode,[]).append((time.perf_counter_ns()-start)/1e6)
            row={"members":n,"selected":chosen,"selectedValue":"7","imageBytes":image.stat().st_size,
                 "sourceBytes":len(source.encode()),"traceBytes":len(raw),
                 "tokens":{k:counts(v) for k,v in (("wholeOutput",complete.decode()),("nativeMember",value.decode()),
                   ("v1Capture",old_trace.decode()),("memberCapture",raw.decode()),("memberOrigin",wire(packet)))},
                 "queryResources":cost,"milliseconds":times,"medianMs":{k:statistics.median(v) for k,v in times.items()}}
            report["sizes"].append(row)
            if n==1025:
                (out/"scale.ons").write_bytes(pkg.read_bytes())
                (out/"scale-result.json").write_bytes(value)
                (out/"scale-origin.json").write_text(wire(packet),encoding="utf8")
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,required=True)
    args=p.parse_args()
    save(args.out/"costs.json",bench(args.out))
