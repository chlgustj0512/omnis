"""Alternate old/new compilers, then compare spelling and resolved type requests."""
import argparse
import json
from pathlib import Path
from statistics import median
import tempfile

from review_fold_file import sample
from review_source_layout import Counts
from test_build_types import OUT,PRIOR,previous,EXAMPLE,STAGE,TOOL,EXE,FILES,ROOT,ok,digest

def wire(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":"))

def compare_builds(work,old,example,extra=(),control=None):
    repeated=work/"반복97.omni"
    repeated.write_bytes("".join(f"{i} function f{i}\n{i}-1 input a type:integer\n{i}-2 output integer\n{i}-3 return a\n"
                                 for i in range(1,98)).encode())
    binaries={"previous":old,"current":TOOL}
    if control is not None:
        binaries["double"]=control
    orders=[list(binaries),list(reversed(binaries))]*2
    if len(binaries)==3:
        from itertools import permutations
        orders=list(permutations(binaries))
    result={}
    for src in (example,repeated,*extra,STAGE/"contracts.omni",STAGE/"generator.omni"):
        ref=work/(src.stem+"-seed.obc")
        ok(EXE,"build",src,ref)
        stats=json.loads(ok(TOOL,"build",src,work/(src.stem+"-stats.obc"),"--stats"))
        runs={k:[] for k in binaries}
        for i,order in enumerate(orders):
            for key in order:
                dst=work/f"{src.stem}-{key}-{i}.obc"
                rc,reply,err,measurement=sample([binaries[key],"build",src,dst])
                assert rc==0 and not err and json.loads(reply)["bytes"]==ref.stat().st_size,(key,src,err[-260:])
                assert dst.read_bytes()==ref.read_bytes()
                runs[key].append(measurement)
        info={"sourceSha256":digest(src),"sourceBytes":src.stat().st_size,"obcSha256":digest(ref),"stats":stats,
              "orders":orders,"samples":runs,"medians":{k:{field:round(median(v[field] for v in series),3)
                    for field in ("ms","peakWorkingSet")} for k,series in runs.items()}}
        result[src.name]=info
        print(src.name,info["medians"],stats,flush=True)
    return result

def builds(work):
    return compare_builds(work,previous(work),EXAMPLE)

def queries():
    counts=Counts()
    result={}
    for case,paths in (("nested",["1-1"]),("modules",["2-1","3-1"])):
        runs={"spelling":[],"resolved":[]}
        info={}
        for i in range(4):
            for key in (runs if i%2==0 else reversed(runs)):
                flags=["--type"] if key=="resolved" else ["--field","type"]
                args=["locate",EXAMPLE.name,*flags,*paths]
                code,reply,err,measurement=sample([TOOL,"locate",EXAMPLE,*flags,*paths])
                assert not code and not err
                body=reply.decode().rstrip("\r\n")
                data=json.loads(body)
                assert [row["path"] for row in data["statements"]]==paths
                if case=="modules":
                    if key=="resolved":
                        assert [r["type"]["parts"][0]["declaration"]["path"] for r in data["statements"]]==["4","5"]
                    else:
                        assert [r["fields"][0]["text"] for r in data["statements"]]==["좌표","좌표"]
                if not i:
                    request=wire({"tool":"omnis-build","args":args})
                    info[key]={"request":request,"reply":body,"requestTokens":counts(request),"replyTokens":counts(body)}
                assert body==info[key]["reply"]
                runs[key].append(measurement)
        for key,v in info.items():
            v["bothTokens"]={n:t+v["requestTokens"][n] for n,t in v["replyTokens"].items()}
            v["samples"]=runs[key]
            v["medians"]={f:median(x[f] for x in runs[key]) for f in ("ms","peakWorkingSet")}
            print(case,key,v["bothTokens"],flush=True)
        result[case]=info
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out",type=Path,default=OUT)
    out=p.parse_args().out
    out.mkdir(exist_ok=True,parents=True)
    result={"toolSha256":{n:digest(STAGE/n) for n in FILES},"priorArchive":digest(PRIOR),
            "queries":queries(),"modelCalls":0,"scope":"Known paths, one logical JSON call and stdout. The two responses carry different information."}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        result["builds"]=builds(Path(d))
    (out/"build-cost.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
