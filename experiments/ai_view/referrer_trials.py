"""Compare eager and on-demand direct-use views with a live local model or recorded answers."""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import random
from statistics import median
import tempfile
import time

from benchmark import Counts, measure
from compare import wire
from model_trials import MODEL, OPTIONS, api
from omnis_view import parse_reply
from operator_review import ROOT, package_review, parse_move
from referrer_fixture import TASKS, check_outcome, prepare, python_review

RULE=("Review the sensor program and carry out the user's requested rename or stop when it is ambiguous. "
      "Rows are [row,operation,input types,output type,owner count]. Details list [address,owner,direct referrers]. "
      "The editor holds the new name and the window. Use 'open N' to see row N, 'pick N' for a unique owner, "
      "'pick N.J' for a visible owner in row N, or 'stop'. Use at most three actions. Return one move as JSON.")
SCHEMA={"type":"object","properties":{"move":{"type":"string"}},"required":["move"],"additionalProperties":False}
OUT=ROOT/"output/operator-referrers-0.23"


def unpack(answer):
    obj=parse_reply(answer)
    if type(obj) is not dict or set(obj)!={"move"} or not isinstance(obj["move"],str):
        raise ValueError("E_MOVE")
    return parse_move(obj["move"])


def infer(messages,seed,model,schema):
    start=time.perf_counter()
    data=api("/api/chat",{"model":model,"options":{**OPTIONS,"seed":seed},"format":schema,
                          "messages":messages,"stream":False,"keep_alive":"5m"})
    return {"answer":data["message"]["content"],"input":data["prompt_eval_count"],"output":data["eval_count"],
            "ms":round((time.perf_counter()-start)*1000,2)}


def job(work,case,exe,key,model,count,prior,listed):
    task,lang,style,seed=key
    package,py=case
    _,request,_,name=TASKS[task]
    dest=work/("candidate.ons" if lang=="omnis" else "candidate.py")
    def launch():
        session=package_review(exe,package,name,dest) if lang=="omnis" else python_review(py,name,dest)
        return session,session.view(eager=style=="eager")
    (session,view),opening=measure(launch)
    events=[{"request":{"tool":"review","style":style,"rename":name},"response":view}]
    messages=[{"role":"system","content":RULE},{"role":"user","content":request+"\n"+wire(view)}]
    calls=[]; resources=[]; success=False; status="limit"; reads=errors=0
    started=time.perf_counter()
    for i in range(3):
        schema=SCHEMA
        if listed:
            schema={**SCHEMA,"properties":{"move":{"type":"string","enum":session.available_moves()}}}
        response=prior["calls"][i] if prior else infer(messages,seed,model,schema)
        assert 0<response["input"]<OPTIONS["num_ctx"] and response["output"]>0
        calls.append(response)
        event={"messages":list(messages),"schema":schema,"answer":response["answer"]}
        try:
            action=unpack(response["answer"])
            event["dispatch"]={"window":session.window,"action":action}
            reply,cost=measure(lambda: session.act(session.window,action))
            resources.append(cost)
        except ValueError as exc:
            # Compiler diagnostics can carry an absolute temporary path; keep the
            # stable error code on the wire for both live use and replay.
            import re
            code=re.search(r"\bE_[A-Z_]+\b",str(exc))
            reply={"error":code[0] if code else "E_MOVE"}
            errors+=1
        event["receipt"]=reply; events.append(event)
        if "status" in reply:
            status=reply["status"]
            success,cost=measure(lambda:check_outcome(exe,lang,package,py,dest,reply,task))
            resources.append(cost)
            events.append({"verify":{"structuralAndExecutionChecks":status=="renamed","taskCorrect":success}})
            break
        if "details" in reply: reads+=1
        messages.extend([{"role":"assistant","content":response["answer"]},{"role":"user","content":wire(reply)}])
    else:
        assert not dest.exists()
        events.append({"verify":{"actionLimit":True,"taskCorrect":False}})
    record={"job":key,"calls":calls,"events":events,"success":success,"status":status,"reads":reads,"errors":errors,
            "wire":count(wire(events)),"openingTokens":count(wire(view)),
            "wallMs":round((time.perf_counter()-started)*1000+opening["wall_ms"],2),
            "host":{"opening":opening,"actionsAndVerification":resources}}
    if prior:
        assert all(record[k]==prior[k] for k in ("events","success","status","reads","errors","wire","openingTokens"))
        assert len(calls)==len(prior["calls"])
    return record


def summarize(records):
    result={}
    for lang in ("omnis","python"):
        for style in ("eager","progressive"):
            group=[r for r in records if r["job"][1:3]==[lang,style]]
            ok=sum(r["success"] for r in group)
            tokens=sum(c["input"]+c["output"] for r in group for c in r["calls"])
            result[lang+"-"+style]={"completed":ok,"trials":len(group),"modelTokens":tokens,
                "tokensPerCompleted":tokens/ok if ok else None,
                "wirePerCompleted":{t:sum(r["wire"][t] for r in group)/ok if ok else None for t in group[0]["wire"]},
                "extraReads":sum(r["reads"] for r in group),"errors":sum(r["errors"] for r in group),
                "errorRetries":sum(sum("error" in e.get("receipt",{}) for e in r["events"][1:-2]) for r in group),
                "wrongCandidates":sum(r["status"]=="renamed" and not r["success"] for r in group),
                "successfulStops":sum(r["status"]=="stopped" and r["success"] for r in group),
                "medianWallMs":median(r["wallMs"] for r in group),
                "maxSampledHostRSS":max(s["sampled_process_tree_rss_max"] for r in group for s in
                                        [r["host"]["opening"],*r["host"]["actionsAndVerification"]]),
                "byTask":dict(Counter(r["job"][0] for r in group if r["success"]))}
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exe",type=Path,default=ROOT/"build/standalone/omnis-build.exe")
    parser.add_argument("--out",type=Path,required=True)
    parser.add_argument("--model",default=MODEL)
    parser.add_argument("--listed",action="store_true",help="현재 창에서 쓸 수 있는 행동만 모델 응답 규격에 포함")
    parser.add_argument("--replay",action="store_true")
    args=parser.parse_args()
    directory=args.out
    directory.mkdir(parents=True,exist_ok=True)
    log=directory/"tasks.jsonl"
    keys=[[task,lang,style,seed] for task in TASKS for lang in ("omnis","python")
          for style in ("eager","progressive") for seed in (17,29)]
    random.Random(1243).shuffle(keys)
    previous={}
    if args.replay:
        previous={tuple(r["job"]):r for r in map(json.loads,log.read_bytes().splitlines())}
        assert len(previous)==len(keys) and set(previous)==set(map(tuple,keys))
    elif log.exists() or (directory/"config.json").exists():
        parser.error("새 시험에는 비어 있는 결과 폴더를 지정하세요.")
    config={"runtime":sha256(args.exe.read_bytes()).hexdigest(),"keys":keys,"options":OPTIONS,"rule":RULE,"schema":SCHEMA,
            "tasks":TASKS,"model":args.model,"actionLimit":3}
    if args.listed: config["listedActions"]=True
    if args.replay:
        saved=json.loads((directory/"config.json").read_bytes())
        assert bool(saved.get("listedActions"))==args.listed
        assert all(json.loads(json.dumps(v))==saved[k] for k,v in config.items())
    else:
        config["digest"]=next(m["digest"] for m in api("/api/tags")["models"] if m["name"]==args.model)
        (directory/"config.json").write_text(json.dumps(config,ensure_ascii=False,indent=2),encoding="utf8")
    count=Counts()
    records=[]
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as tmp:
        root=Path(tmp); cases={}
        for size in sorted({v[0] for v in TASKS.values()}):
            folder=root/str(size);folder.mkdir()
            pkg,py=prepare(folder,size)
            a=package_review(args.exe,pkg,"새이름",folder/"edit.ons").view(True)
            b=python_review(py,"새이름",folder/"edit.py").view(True)
            assert a["details"]==b["details"] and a["entries"]==b["entries"]
            cases[size]=(pkg,py)
        for i,key in enumerate(keys):
            folder=root/f"job{i}";folder.mkdir()
            r=job(folder,cases[TASKS[key[0]][0]],args.exe,key,args.model,count,previous.get(tuple(key)),args.listed)
            records.append(previous[tuple(key)] if args.replay else r)
            if not args.replay:
                with log.open("a",encoding="utf8") as stream: stream.write(wire(r)+"\n")
    result=summarize(records)
    if args.replay: assert result==json.loads((directory/"summary.json").read_bytes())
    else: (directory/"summary.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",len(records),"replayed" if args.replay else "new",args.model)


if __name__=="__main__":
    main()
