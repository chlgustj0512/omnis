"""Measure equivalent file-order requests and execute both candidate revisions at three sizes."""
import json
from pathlib import Path
from statistics import median
import tempfile

from benchmark import Counts, measure
from check_file_order import check
from compare import wire
from file_effect_costs import read_sources, forms
from file_effect_trials import common_ops, located, python_run, python_version, scoreboard
from file_order_trials import EXE, ROOT, OUT
from review_member_edit import file_hash, review, run, file_verdict, overview


def main():
    count=Counts()
    sizes={}
    for n in (3,17,97):
        source,py=read_sources(n)
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
            work=Path(tmp)
            _,base,_=forms(EXE,work,f"reads-{n}",source)
            data=work/"file.bin"
            data.write_bytes(bytes(range(n)))
            args=["--read-file",data]
            capture=work/"operands.jsonl"
            capture.write_bytes(run(EXE,"trace-operands",base,"--members","--call-sites",*args))
            opts={"arguments":[("file",data)],"call_adapter":"apply"}
            def inspect(**kw):
                return review(capture,base,["0"],9,**opts,**kw)
            def make(guards,order):
                return {"format":"omnis-file-order/1","baseRevision":json.loads(base.read_bytes())["revision"],
                        "primary":[{"at":2,"before":guards,"order":order}]}
            specs={"explicit":make([{"event":"file-read","grant":1,"offset":i} for i in range(n)],list(range(n,0,-1))),
                   "range":make({"event":"file-read","grant":1,"offsetRange":[0,n-1]},"reverse")}
            files={}
            for key,spec in specs.items():
                files[key]=work/(key+".json")
                files[key].write_text(wire(spec),encoding="utf8")
            samples=[]
            for i in range(3):
                costs={}
                # Rotate the starting condition to reduce warm-cache ordering effects.
                order=("preserve","explicit","range")
                reports={}
                for key in order[i:]+order[:i]:
                    kwargs={} if key=="preserve" else {"file_order":files[key]}
                    reports[key],costs[key]=measure(lambda:inspect(**kwargs))
                    eligible=[s for s,v in reports[key]["choices"].items() if v["available"]]
                    assert eligible==(["single"] if key=="preserve" else ["shared"])
                hashes={reports[k]["choices"]["shared"]["fileOrder"]["expectedSha256"] for k in files}
                assert len(hashes)==1
                dest=work/f"saved-{i}.ons"
                result,costs["recheckAndSave"]=measure(lambda:inspect(file_order=files["range"],publish="shared",
                                                             ticket=reports["range"]["review"],out=dest))
                trace=run(EXE,"trace-files",dest,"--effects",*args).splitlines()
                root=json.loads(trace[-1])["root"]
                expected=work/"result.json"
                # Construct the expected result from the original and the requested integer.
                wanted=json.loads(run(EXE,"result-tree",base,*args))["root"]
                wanted["payload"]["payload"]["array"][0]["value"]="9"
                expected.write_text(wire(wanted),encoding="utf8")
                assert root==wanted
                general,costs["standaloneCheck"]=measure(lambda:check(base,dest,file_order=files["range"],
                                                                      expected=expected,arguments=opts["arguments"]))
                assert general["available"] and general["fileOrder"]["expectedSha256"] in hashes
                oracle=python_run(python_version("read","shared",py),"read",data)
                ops=common_ops([r["operation"] for r in located(trace)])
                assert oracle==(scoreboard(root),ops)
                assert [e["offset"] for e in ops if e["event"]=="file-read"]==list(range(n-1,-1,-1))
                samples.append(costs)
            transport={}
            for key in files:
                r=reports[key]
                issued = result if key=="range" else inspect(file_order=files[key],publish="shared",
                                                            ticket=r["review"],out=work/"explicit.ons")
                assert issued["choices"]["shared"]["revision"]==result["choices"]["shared"]["revision"]
                # Both forms send the same task and receive a verified verdict and receipt.
                packet={"request":{"member":"0","new":9,"order":specs[key]},
                        "verdict":file_verdict(r,"shared"),"publish":{"scope":"shared","review":r["review"]},
                        "receipt":overview(issued)}
                transport[key]={"contract":count(wire(specs[key])),"exchange":count(wire(packet))}
            assert (work/"explicit.ons").read_bytes()==dest.read_bytes()
            sizes[str(n)]={"events":n+2,"samples":samples,"transport":transport,"candidateSha256":file_hash(dest),
                           "medianMs":{k:median(s[k]["wall_ms"] for s in samples) for k in samples[0]},
                           "rangeSampledRSSMiB":median(s["range"]["sampled_process_tree_rss_max"] for s in samples)/2**20,
                           "semantics":next(iter(hashes)),"nativeValue":root}
    OUT.mkdir(exist_ok=True)
    (OUT/"costs.json").write_text(json.dumps({"runtime":file_hash(EXE),"modelCalls":0,"sizes":sizes},
                                         ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS 3/17/97 native and Python read sequences, 9 saves and 9 general candidate checks")


if __name__=="__main__":
    main()
