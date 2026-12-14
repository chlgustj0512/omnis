"""Measure correct answers about one compiler-checked expression, with identical information in two views."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import random
import statistics
import sys
import tempfile

from benchmark import Counts, measure
from compare import wire
from model_trials import MODEL, OPTIONS, api
from omnis_view import ROOT
from source_fixture import fixed_id, pin

sys.path.insert(0,str(ROOT/"src/bootstrap/lower"))
from build_expr import BIND_LINKER, EXE, checked_locals, expand_contexts, prepare_binder, run

SCHEMA={"type":"object","properties":{"index":{"type":"integer"},"type":{"type":"string"}},
        "required":["index","type"],"additionalProperties":False}
CASES=((2,"[list.at([],1),some(0)]","list<option<integer>>","option<integer>",1,"[없음, 있음(0)]"),
       (24,'[none,some("A"),list.at([],1)]',"list<option<text>>","option<text>",3,'[없음, 있음("A"), 없음]'),
       (97,"[some([7]),list.at([],1),none]","list<option<list<integer>>>","option<list<integer>>",3,
        "[있음([7]), 없음, 없음]"))


def fixture(work,case,binder):
    size,expr,out_type,answer_type,index,value=case
    root=(size+1)//2
    source="".join(f"{i} function helper{i}\n{i}-1 output integer\n{i}-2 return {i}\n"
                   for i in range(1,size+1) if i!=root)
    source+=f"{root} function main\n{root}-1 output {out_type}\n{root}-2 const items value:{expr}\n{root}-3 return items\n"
    key=f"context-task-{size}"
    path=work/f"input{size}.omni"
    path.write_text(pin(source,key,1,True),encoding="utf8")
    package=path.with_suffix(".ons")
    run([EXE,"pack",package,path])
    # Check concrete values as well as the separately specified type and row.
    printed=run([EXE,"run",package,"main"]).decode().strip()
    assert printed==value,(size,printed)
    sid=fixed_id(f"{key}/1/{root}-2")
    flat={}
    grouped={}
    costs={}
    for name,flag in (("flat",False),("grouped",True)):
        view,costs[name]=measure(lambda:checked_locals(package,binder,context=True,statement=sid,grouped=flag))
        if flag:
            grouped=view
        else:
            flat=view
    assert expand_contexts(grouped)==flat
    at,=[r for r in flat["contexts"] if r["form"]=="at"]
    assert (at["type"],at["index"])==(answer_type,index)
    return {"flat":flat,"grouped":grouped}, {"index":index,"type":answer_type},sid,costs


def attempt(view,arm,sid,expected,seed,count):
    query={"tool":"show-context","atStatement":sid}
    if arm=="grouped":
        query["group"]=True
    messages=[{"role":"system","content":"Answer from the checked compiler view. Return a JSON object with the requested index and type exactly as recorded."},
              {"role":"user","content":wire({"question":"For the expression with form at, give its index and its result type.","view":view})}]
    attempts=[]
    events=[{"query":query,"response":view}]
    for n in range(2):
        req={"model":MODEL,"messages":list(messages),"format":SCHEMA,"stream":False,
             "options":{**OPTIONS,"seed":seed},"keep_alive":"10m"}
        reply=api("/api/chat",req)
        if reply["done_reason"]!="stop" or reply["prompt_eval_count"]>=OPTIONS["num_ctx"]:
            raise ValueError("모델의 문맥 또는 답변 길이 한도를 넘겼습니다.")
        content=reply["message"]["content"]
        try:
            parsed=json.loads(content)
        except ValueError:
            parsed=None
        success=isinstance(parsed,dict) and parsed==expected and type(parsed["index"]) is int
        receipt={"verified":success}
        events.append({"request":req,"reply":content,"receipt":receipt})
        attempts.append({"request":req,"reply":content,"verified":success,
                         "input":reply["prompt_eval_count"],"output":reply["eval_count"]})
        if success:
            break
        messages.extend([{"role":"assistant","content":content},
                         {"role":"user","content":"Verification failed. Re-read the at expression and retry once."}])
    return {"attempts":attempts,"verified":success,"modelTokens":sum(a["input"]+a["output"] for a in attempts),
            "wireTokens":count(wire(events))}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--model",action="store_true",help="시험용 원문으로 로컬 모델을 실제 호출")
    args=parser.parse_args()
    args.out.parent.mkdir(exist_ok=True,parents=True)
    count=Counts()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        work=Path(folder)
        binder=prepare_binder(work,None,EXE,context=True)
        cases={case[0]:fixture(work,case,binder) for case in CASES}
        rows={size:{"expected":expected,"statement":sid,"lookup":costs,"directModelCalls":0}
              for size,(_,expected,sid,costs) in cases.items()}
        report={"cases":rows,"retriesAllowed":1,"trials":[],
                "compilerSha256":sha256(EXE.read_bytes()).hexdigest(),
                "linkerSha256":sha256(BIND_LINKER.read_bytes()).hexdigest(),
                "contractSha256":sha256(binder.read_bytes()).hexdigest()}
        if args.model:
            report["model"]=next(m for m in api("/api/tags")["models"] if m["name"]==MODEL)
            report["server"]=api("/api/version")
            api("/api/chat",{"model":MODEL,"messages":[{"role":"user","content":"Return {}"}],
                             "format":"json","stream":False,"options":OPTIONS,"keep_alive":"10m"})
            for seed in (17,29):
                jobs=[(size,arm) for size in cases for arm in ("flat","grouped")]
                random.Random(seed).shuffle(jobs)
                for size,arm in jobs:
                    views,expected,sid,_=cases[size]
                    result,metrics=measure(lambda:attempt(views[arm],arm,sid,expected,seed,count))
                    report["trials"].append({"size":size,"arm":arm,"seed":seed,"afterLookup":metrics,**result})
            report["summary"]={}
            for arm in ("flat","grouped"):
                runs=[r for r in report["trials"] if r["arm"]==arm]
                wins=sum(r["verified"] for r in runs)
                tokens=sum(r["modelTokens"] for r in runs)
                report["summary"][arm]={"verified":wins,"trials":len(runs),"modelTokens":tokens,
                    "tokensPerSuccess":tokens/wins if wins else None,"retries":sum(len(r["attempts"])-1 for r in runs),
                    "wirePerSuccess":{t:sum(r["wireTokens"][t] for r in runs)/wins if wins else None for t in runs[0]["wireTokens"]},
                    "medianWallMsIncludingLookup":statistics.median(r["afterLookup"]["wall_ms"]+
                        cases[r["size"]][3][arm]["wall_ms"] for r in runs)}
        args.out.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",len(report["trials"]),"model trials")


if __name__=="__main__":
    main()
