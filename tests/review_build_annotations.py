"""Replay precise edits with the prior type tree or a native path lookup. No model calls."""
from pathlib import Path
from statistics import median
from time import perf_counter
import argparse
import json
import tempfile
from zipfile import ZipFile

from review_build_types import sample,wire,Counts,compare_builds
from test_build_annotations import (EXAMPLE,EXPECTED,FILES,OUT,ROOT,STAGE,PRIOR,TOOL,previous,digest,
        fixed_id,pin,ok,program)
from review_input_types import fixture,SIZES

def nested(folder,size):
    folder.mkdir()
    src=folder/"source.omni"
    text=EXAMPLE.read_text(encoding="utf8")
    for i in range(5,size+3):
        text+=f"\n{i} 함수 f{i}\n{i}-1 입력 p 종류:선택<오류::정보>\n{i}-2 출력 선택<오류::정보>\n{i}-3 반환 p\n"
    src.write_bytes(pin(text,"nested-"+str(size),0,True).encode())
    pkg=folder/"source.ons"
    ok(TOOL,"pack",pkg,src)
    assert sum(n["kind"]=="function" for n in json.loads(pkg.read_bytes())["nodes"])==size
    return pkg

def baseline(source,invoke,func,module,via):
    # Prefilter even by module before calling the previous tool. The caller
    # already has the package, so no full-text transfer is charged here.
    base=json.loads(source.read_bytes())
    nodes={n["id"]:n for n in base["nodes"]}
    ids=[edge["id"] for f in nodes.values() if f["kind"]=="function" and f["attributes"]["name"]==func
         and (module is None or f["attributes"].get("module")==module) for edge in f["children"]
         if nodes[edge["id"]]["kind"]=="input"]
    assert ids
    data=json.loads(invoke("locate",source,"--type",*ids,"--expect-sha256",digest(source)))
    assert data["revision"]==base["revision"]
    hits={}
    def visit(parts,idx,path):
        node=parts[idx-1]
        k=node["key"]
        if k=="record":
            if not via or path==via:
                target=node["declaration"]
                hits[target["id"]]=target
            return
        keys={"result":["ok","err"],"option":["some"],"observation":["confirmed"]}[k]
        for key,c in zip(keys,node["children"],strict=True):
            visit(parts,c,("/".join((path,key)) if path else key))
    for row in data["statements"]:
        t=row["type"]
        visit(t["parts"],t["root"],"")
    return (data["revision"],next(iter(hits)) if len(hits)==1 else None,len(hits))

def attempt(root,exe,source,size,kind,task,mode,counts):
    root.mkdir()
    module=via=None
    if kind=="nested":
        func="표시"
        via=("ok/confirmed/some","err",None)[task]
        expected=fixed_id(f"nested-{size}/0/{3+task}") if task<2 else None
        name="선택정보"
        value=EXPECTED
    else:
        func="가로"
        module=SIZES[size][task] if task<2 else None
        expected=fixed_id(f"type-window-{size}/0/{4+task}") if task<2 else None
        name="위치"
        value=EXPECTED_DIRECT
    events=[{"function":func,"module":module,"via":via,"rename":name}]
    samples=[]
    def invoke(*args):
        rc,stdout,stderr,cost=sample([exe,*args])
        assert rc==0 and not stderr,(rc,stderr)
        reply=stdout.decode().strip()
        samples.append(cost)
        events.append({"args":[exe.name,*[a.name if isinstance(a,Path) else a for a in args]],"reply":reply})
        return reply
    original=source.read_bytes()
    start=perf_counter()
    if mode=="prior":
        revision,uid,n=baseline(source,invoke,func,module,via)
    else:
        flags=["--module",module] if module else ["--via",via] if via else []
        if mode=="guarded":
            flags.extend(["--expect-revision",json.loads(original)["revision"]])
        view=json.loads(invoke("inputs",source,func,*flags))
        revision,uid,n=view["revision"],view.get("target",{}).get("id"),view["candidates"]
        assert view["status"]==("unique" if expected else "ambiguous")
    assert uid==expected and n==(1 if expected else 2)
    candidate=root/"candidate.ons"
    image=root/"candidate.obc"
    if uid:
        new=invoke("patch",source,revision,candidate,uid,"name",name)
        a,b=map(json.loads,(original,candidate.read_bytes()))
        node,=[x for x in a["nodes"] if x["id"]==uid]
        node["attributes"]["name"]=name
        a["revision"]=new
        assert a==b and revision!=new
        invoke("build",candidate,image)
        invoke("check",image)
        assert invoke("run",image)==value
    else:
        assert not candidate.exists() and not image.exists()
    assert source.read_bytes()==original
    events.append({"verified":"edited" if uid else "stopped"})
    elapsed=round((perf_counter()-start)*1000,3)
    return {"events":events,"tokens":counts(wire(events)),"lookup":counts(wire(events[1])),
            "patch":counts(wire(events[2]["args"])) if uid else None,"ms":elapsed,"calls":samples,
            "target":uid,"candidate":digest(candidate) if uid else None,"obc":digest(image) if uid else None}

EXPECTED_DIRECT="[있음(0), 없음, 있음(7)]"

def exchanges(work,old):
    counts=Counts()
    data={}
    for kind in ("direct","nested"):
        results={}
        for size in SIZES:
            folder=work/f"{kind}-{size}"
            p=fixture(folder,size)[0] if kind=="direct" else nested(folder,size)
            cases=[]
            for task in range(3):
                variants={"prior":[],"native":[]}
                for j in range(3):
                    for mode in (variants if (task+j)%2==0 else reversed(variants)):
                        root=folder/f"{task}-{j}-{mode}"
                        record=attempt(root,old if mode=="prior" else TOOL,p,size,kind,task,mode,counts)
                        runs=variants[mode]
                        if runs:
                            assert record.pop("events")==runs[0]["events"]
                        runs.append(record)
                flat=[r for group in variants.values() for r in group]
                for k in ("target","candidate","obc"):
                    assert len({v[k] for v in flat})==1
                assert variants["prior"][0]["events"][2:]==variants["native"][0]["events"][2:]
                cases.append(variants)
            results[size]={"source":digest(p),"tokens":counts(p.read_text(encoding="utf8")),"cases":cases}
            print("PASS",kind,size,flush=True)
        data[kind]=results
    return data

def summarize(data):
    summary={}
    for kind,sizes in data.items():
        summary[kind]={}
        for mode in ("prior","native"):
            runs=[r for case in sizes.values() for task in case["cases"] for r in task[mode]]
            assert len(runs)==27
            summary[kind][mode]={"completed":len(runs),"edits":sum(r["target"] is not None for r in runs),
                "stops":sum(r["target"] is None for r in runs),"retries":0,
                "meanTokens":{k:round(sum(r["tokens"][k] for r in runs)/len(runs),2) for k in runs[0]["tokens"]},
                "medianMs":median(r["ms"] for r in runs),"peakChild":max(x["peakWorkingSet"] for r in runs for x in r["calls"])}
    return summary

def guarded(out):
    """Repeat the same requests with the package revision supplied before reading."""
    baseline=json.loads((out/"input-cost.json").read_bytes())
    assert baseline["toolSha256"]=={n:digest(STAGE/n) for n in FILES}
    result={"toolSha256":baseline["toolSha256"],"baseline":digest(out/"input-cost.json"),"modelCalls":0,
            "tasks":{},"summary":{}}
    count=Counts()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        root=Path(d)
        for kind in ("direct","nested"):
            cases=[]
            for size in SIZES:
                folder=root/f"{kind}-{size}"
                source=fixture(folder,size)[0] if kind=="direct" else nested(folder,size)
                base=baseline["tasks"][kind][str(size)]
                assert base["source"]==digest(source)
                rev=json.loads(source.read_bytes())["revision"]
                for i,task in enumerate(base["cases"]):
                    record=attempt(folder/str(i),TOOL,source,size,kind,i,"guarded",count)
                    native=task["native"][0]
                    before=task["prior"][0]
                    comparable=json.loads(wire(record["events"]))
                    assert comparable[1]["args"][-2:]==["--expect-revision",rev]
                    del comparable[1]["args"][-2:]
                    assert comparable==native["events"]
                    for field in ("target","candidate","obc"):
                        assert record[field]==before[field]==native[field]
                    cases.append({"size":size,"index":i,"source":digest(source),**record})
            result["tasks"][kind]=cases
            result["summary"][kind]={"completed":len(cases),"meanTokens":{
                key:round(sum(row["tokens"][key] for row in cases)/len(cases),2) for key in cases[0]["tokens"]}}
    (out/"guarded-cost.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf8")
    print(result["summary"])

def main(out):
    out.mkdir(exist_ok=True,parents=True)
    result={"toolSha256":{n:digest(STAGE/n) for n in FILES},"priorArchive":digest(PRIOR),"modelCalls":0}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        work=Path(d)
        old=previous(work)
        archive=OUT/"before-reuse/OMNIS_연락처조회와입력경로_Windows-x64.zip"
        control=work/"double"
        control.mkdir()
        assert digest(archive)==json.loads((archive.parent/"archive.json").read_bytes())["sha256"]
        with ZipFile(archive) as z:
            for name in FILES: (control/name).write_bytes(z.read(name))
        result["doubleArchive"]=digest(archive)
        dense=work/"표기96.omni"
        dense.write_bytes(program("list<option<integer>>","["+",".join(f"option<integer>.some({i})" for i in range(96))+"]").encode())
        result["builds"]=compare_builds(work,old,EXAMPLE,(dense,),control/FILES[0])
        (out/"build-cost.json").write_text(json.dumps(result,indent=2,ensure_ascii=False),encoding="utf8")
        costs=exchanges(work,old)
        totals=summarize(costs)
        print(totals,flush=True)
        (out/"input-cost.json").write_text(json.dumps({"toolSha256":result["toolSha256"],"priorArchive":result["priorArchive"],
              "modelCalls":0,"summary":totals,"tasks":costs},indent=2,ensure_ascii=False),encoding="utf8")
if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,default=OUT)
    parser.add_argument("--guarded",action="store_true")
    options=parser.parse_args()
    (guarded if options.guarded else main)(options.out)
