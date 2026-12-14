"""Measure revision-bound edits of a shared calibration constant from a known array offset."""
import argparse
import ast
import hashlib
import io
import json
from pathlib import Path
import random
import statistics
import sys
import tempfile
import time

from omnis_view import ROOT, EXE, parse_reply
sys.path.insert(0,str(ROOT/"tests"))
from benchmark import Counts, measure
from compare import wire
from model_trials import api, MODEL, OPTIONS
from operand_history import explain, constant_origin
from edit_member_constant import edit
from test_file_sites import forms, call
from test_files import fn

MODES=("omnis-source","omnis-trace","omnis-origin","python-source","python-ast")
SIZES=(3,17,97)
SEEDS=(17,29)
RULE=("Edit the whole integer constant supplying the requested zero-based offset. Its other uses "
      "must see the change too. Return the source row as a string, and the old and new integers. "
      "Omnis rows are structural paths such as 1-3. Python rows are line numbers. "
      "The tool binds your reply to the inspected revision and checks the complete candidate.")
SCHEMA={"type":"object","properties":{"row":{"type":"string"},"old":{"type":"integer"},
        "new":{"type":"integer"}},"required":["row","old","new"],"additionalProperties":False}


def sha(raw): return hashlib.sha256(raw).hexdigest()


def make(work,size,count):
    folder=work/str(size)
    folder.mkdir()
    n={3:3,17:5,97:11}[size]
    values=[5+j%2 for j in range(n)]
    order=list(range(n))+[j%n for j in range(size-n)]
    random.Random(73+size).shuffle(order)
    offset={3:2,17:7,97:63}[size]
    names=[f"p{j}" for j in order]
    body=[f"const p{j} value:{v}" for j,v in enumerate(values)]
    t=f"array<integer,{size}>"
    source=fn(1,"main",[],t,[*body,"return "+t+".of("+",".join(names)+")"])
    _,pkg,_=forms(EXE,folder,"calibration",source)
    doc=json.loads(pkg.read_bytes())
    capture,capture_stats=measure(lambda:call(EXE,"trace-operands",pkg,"--members"))
    (folder/"members.jsonl").write_bytes(capture)
    python="\n".join(f"p{j}: int = {v}" for j,v in enumerate(values))+"\nanswer = ("+",".join(names)+",)\n"
    python_bytes=python.encode()
    py_revision=sha(python_bytes)
    wanted=order[offset]
    key=f"p{wanted}"
    before=[values[j] for j in order]
    after=[19 if j==wanted else values[j] for j in order]
    as_native=lambda nums:"배열["+ ", ".join(map(str,nums))+"]"
    assert call(EXE,"run",pkg).decode().strip()==as_native(before)
    env={}
    exec(python,{},env)
    assert list(env["answer"])==before
    def lookup(mode):
        if mode=="omnis-origin" or mode=="omnis-trace":
            answer=explain(io.BytesIO(capture),member_path=[str(offset)])
            return constant_origin(answer,pkg.read_bytes()) if mode=="omnis-origin" else answer
        if mode=="omnis-source":
            return call(EXE,"show",pkg,"--compact","--lang","en").decode().strip()
        if mode=="python-source":
            return "\n".join(f"{j} {line}" for j,line in enumerate(python.splitlines(),1))
        # Fixture grammar contains annotated integer constants and one literal tuple of names.
        tree=ast.parse(python)
        use=tree.body[-1].value.elts[offset]
        decl,=[v for v in tree.body[:-1] if v.target.id==use.id]
        return {"sourceSha256":py_revision,"offset":offset,"row":str(decl.lineno),
                "name":use.id,"annotation":decl.annotation.id,"value":decl.value.value}
    uid=next(node["id"] for node in doc["nodes"] if node["attributes"].get("name")==key)
    normalized=lookup("omnis-origin")
    assert normalized["statement"]["id"]==uid and normalized["value"]==str(values[wanted])
    def check(mode,reply):
        if (type(reply)!=dict or set(reply)!={"row","old","new"} or type(reply["row"])!=str
                or type(reply["old"])!=int or type(reply["new"])!=int):
            raise ValueError("invalid reply")
        is_python=mode.startswith("python")
        row=str(wanted+1) if is_python else f"1-{wanted+2}"
        if (reply["row"],reply["old"],reply["new"])!=(row,values[wanted],19):
            raise ValueError("wrong row or value")
        if is_python:
            lines=python.splitlines(keepends=True)
            lines[wanted]=f"{key}: int = {reply['new']}\n"
            result={}
            exec("".join(lines),{},result)
            assert list(result["answer"])==after
            return {"base":py_revision,"row":row,"revision":sha("".join(lines).encode())}
        # Apply the checked command to a fresh candidate, then compare all nodes and all output slots.
        with tempfile.TemporaryDirectory(dir=folder) as tmp:
            updated=Path(tmp)/"result.ons"
            call(EXE,"patch",pkg,doc["revision"],updated,uid,"value",str(reply["new"]))
            new=json.loads(updated.read_bytes())
            expected=json.loads(pkg.read_bytes())
            next(node for node in expected["nodes"] if node["id"]==uid)["attributes"]["value"]=["integer","19"]
            expected["revision"]=new["revision"]
            assert new==expected and call(EXE,"run",updated).decode().strip()==as_native(after)
            return {"base":doc["revision"],"id":uid,"revision":new["revision"]}
    views={}
    for mode in MODES:
        measurements=[]
        for _ in range(3):
            packet,stats=measure(lambda:lookup(mode))
            measurements.append(stats)
        golden={"row":str(wanted+1) if mode.startswith("python") else f"1-{wanted+2}","old":values[wanted],"new":19}
        views[mode]={"packet":packet,"lookup":measurements,"viewTokens":count(wire(packet)),
                     "verifiedExample":check(mode,golden)}
    return {"size":size,"offset":offset,"expectedOutput":as_native(after),"sourceTokens":{"omnis":count(source),"pythonTyped":count(python)},
            "captureBytes":len(capture),"captureMeasurement":capture_stats,
            "captureTokens":count(capture.decode()),"views":views},check


def trial(job,record,verify,count,saved=None):
    size,mode,seed=job
    view=record["views"][mode]
    task=f"At offset {record['offset']} of the {size}-element result, change the supplying constant to 19."
    request={"tool":mode,"offset":record["offset"],"base":view["verifiedExample"]["base"]}
    messages=[{"role":"system","content":RULE},{"role":"user","content":task+"\n"+wire(view["packet"])}]
    attempts=[]
    for index in range(2):
        if saved: attempt=saved["attempts"][index]
        else:
            start=time.perf_counter()
            answer=api("/api/chat",{"model":MODEL,"stream":False,"messages":messages,"format":SCHEMA,
                       "options":{**OPTIONS,"seed":seed},"keep_alive":"3m"})
            attempt={"reply":answer["message"]["content"],"prompt":answer["prompt_eval_count"],
                     "generated":answer["eval_count"],"modelWallMs":1000*(time.perf_counter()-start)}
        start=time.perf_counter()
        try:
            receipt=verify(mode,parse_reply(attempt["reply"]))
            valid=True
        except ValueError as err:
            receipt={"error":str(err)}
            valid=False
        check_ms=1000*(time.perf_counter()-start)
        dispatch=None
        if valid:
            dispatch={"op":"patch","base":request["base"],"attribute":"value","value":19}
            if mode.startswith("python"): dispatch["row"]=receipt["row"]
            else: dispatch["id"]=receipt["id"]
        transcript={"query":request,"messages":messages.copy(),"responseSchema":SCHEMA,"reply":attempt["reply"],
                    "dispatch":dispatch,"verification":receipt}
        costs=count(wire(transcript))
        if saved:
            assert transcript==attempt["transcript"] and costs==attempt["wireTokens"] and valid==attempt["valid"]
        attempts.append({**attempt,"valid":valid,"transcript":transcript,"wireTokens":costs,
                         "verificationMs":attempt.get("verificationMs",check_ms)})
        if valid: break
        messages.extend([{"role":"assistant","content":attempt["reply"]},
                         {"role":"user","content":"Rejected: "+receipt["error"]+". Try once more."}])
    return {"job":list(job),"attempts":attempts,"success":valid}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",required=True,type=Path)
    group=parser.add_mutually_exclusive_group()
    group.add_argument("--model",action="store_true")
    group.add_argument("--replay",action="store_true")
    group.add_argument("--direct",action="store_true",help="verify supplied target and value with zero model calls")
    args=parser.parse_args(); out=args.out; out.mkdir(exist_ok=True,parents=True)
    def write(name,data):
        (out/name).write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding="utf8")
    count=Counts()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        corpus={size:make(Path(tmp),size,count) for size in SIZES}
        evidence={str(k):r for k,(r,_) in corpus.items()}
        if args.direct:
            direct={}
            for size,(case,_) in corpus.items():
                folder=Path(tmp)/str(size)
                golden=case["views"]["omnis-origin"]["verifiedExample"]
                rows=[]
                for i in range(3):
                    dest=folder/f"candidate-{i}.ons"
                    receipt,stats=measure(lambda:edit(folder/"members.jsonl",folder/"calibration.ons",
                        [str(case["offset"])],19,dest,expected=case["expectedOutput"]))
                    assert (receipt["base"],receipt["node"],receipt["revision"])==(golden["base"],golden["id"],golden["revision"])
                    rows.append({"receipt":receipt,"measurements":stats})
                direct[str(size)]=rows
            folder=Path(tmp)/"3"
            cap,pkg=folder/"members.jsonl",folder/"calibration.ons"
            original=pkg.read_bytes()
            dest=folder/"refused.ons"
            refusals={}
            for name,source,path,target,options in (
                    ("wrong-member",pkg,["3"],dest,{}),
                    ("stale-package",folder/"candidate-0.ons",["2"],dest,{}),
                    ("wrong-output",pkg,["2"],dest,{"expected":"wrong"}),
                    ("overwrite-original",pkg,["2"],pkg,{}),
                    ("stale-capture",pkg,["2"],dest,{"digest":"0"*64})):
                try: edit(cap,source,path,19,target,**options)
                except ValueError as err: refusals[name]=str(err)
                else: raise AssertionError(name)
                assert pkg.read_bytes()==original and not dest.exists()
            write("origin-direct.json",{"modelCalls":0,"cases":direct,"rejections":refusals})
            return
        if not args.replay: write("origin-controls.json",evidence)
        if not args.model and not args.replay: return
        data=out/"origin-model.jsonl"
        saved={tuple(r["job"]):r for r in map(json.loads,data.read_bytes().splitlines())} if args.replay else {}
        jobs=[(s,m,k) for s in SIZES for m in MODES for k in SEEDS]
        random.Random(37).shuffle(jobs)
        if args.replay: assert set(saved)==set(jobs)
        else:
            if data.exists(): raise ValueError("choose a fresh output directory for a new model run")
            tags=api("/api/tags")
            instance=next(m for m in tags["models"] if m["name"]==MODEL)
            write("origin-model-config.json",{"model":MODEL,"digest":instance["digest"],"options":OPTIONS,
                  "seeds":SEEDS,"jobOrder":jobs,"schema":SCHEMA,"system":RULE,"runtimeSha256":sha(EXE.read_bytes())})
        results=[]
        for job in jobs:
            result=trial(job,*corpus[job[0]],count,saved.get(job)); results.append(result)
            if not args.replay:
                with data.open("a",encoding="utf8") as log: log.write(wire(result)+"\n")
            print(*job,result["success"],flush=True)
        summary={}
        for mode in MODES:
            rows=[r for r in results if r["job"][1]==mode]
            attempts=[a for r in rows for a in r["attempts"]]
            successes=sum(r["success"] for r in rows)
            summary[mode]={"jobs":len(rows),"verified":successes,"retries":len(attempts)-len(rows),
                 "rejectedAttempts":len(attempts)-successes,
                 "modelTokensPerSuccess":sum(a["prompt"]+a["generated"] for a in attempts)/successes if successes else None,
                 "wireTokensPerSuccess":{k:sum(a["wireTokens"][k] for a in attempts)/successes if successes else None
                                        for k in attempts[0]["wireTokens"]},
                 "medianModelWallMs":statistics.median(a["modelWallMs"] for a in attempts),
                 "medianVerificationMs":statistics.median(a["verificationMs"] for a in attempts)}
        if args.replay: assert json.loads((out/"origin-model-summary.json").read_bytes())==summary
        else: write("origin-model-summary.json",summary)


if __name__=="__main__": main()
