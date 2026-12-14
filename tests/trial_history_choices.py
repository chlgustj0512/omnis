"""Compare the old list and expanded write table on identical local tasks.
Replay only pre-tested requests. Never execute a model-selected argument."""
from pathlib import Path
import argparse
import json
from random import Random
from statistics import median
from review_build_results import OUT,FILES,STAGE,digest,SIZES,Counts,wire,NAMES
from trial_light_choices import MODELS,model_trials,infer,server,parse
from write_selection import menu,_rows
from history_selection import predecessors

STYLES=("function","history")
TASKS=[f"{k} 장면이 끝난 직후의 대기 조명만 25로 고정해 줘." for k in NAMES]+[
       "어느 장면 다음인지는 아직 정하지 않았어. 한 곳의 대기 조명만 25로 해 줘."]

def prompt(key,case):
    n,index,style,seed=key
    events=case["1"][style]["events"]
    data=json.loads(events[0]["reply"])
    payload={"요청":TASKS[index]}
    if style=="history":
        labels=list(predecessors(data,case["revision"],"조명"))
        payload["대기 조명 직전의 장면 이름"]=labels
        choices={k:str(NAMES.index(k)) for k in labels}
        action="직전 장면의 이름"
    else:
        payload["함수"]=events[1]["reply"]
        payload["후보"]=menu(_rows(data,case["revision"],"조명"))
        choices={str(j):str(p) for j,p in enumerate(case["order"])}
        action="후보의 번호"
    choices["보류"]="hold"
    rule=(f"장면 직후의 대기 조명을 고정할 곳 하나를 골라 {action}으로 답하세요. "
          "대상이 모호하면 보류하세요. 문자열 move 하나만 JSON으로 답하세요.")
    messages=[{"role":"system","content":rule},{"role":"user","content":wire(payload)}]
    schema={"type":"object","properties":{"move":{"type":"string","enum":list(choices)}},"required":["move"],"additionalProperties":False}
    return messages,schema,choices,str(index) if index<3 else "hold"

def collect(model,tag,proof,count,replay):
    return collect_tasks(model,tag,proof,count,replay,OUT,STYLES,TASKS,prompt)

def collect_tasks(model,tag,proof,count,replay,out,styles,tasks,make_prompt):
    folder=out/"models"/model.replace(":","-")
    folder.mkdir(parents=True,exist_ok=True)
    cfg=folder/"config.json"
    log=folder/"trials.jsonl"
    keys=[[n,t,s,r] for n in SIZES for t in range(len(tasks)) for s in styles for r in (17,29)]
    Random(6297).shuffle(keys)
    if replay: tag=json.loads(cfg.read_bytes())["modelDigest"]
    config={"model":model,"modelDigest":tag,"order":keys,"options":model_trials.OPTIONS,
            "costSha256":digest(out/"cost.json"),"toolSha256":proof["toolSha256"],"retries":0}
    if cfg.exists(): assert json.loads(cfg.read_bytes())==json.loads(wire(config))
    else:
        assert not replay and not log.exists()
        cfg.write_text(wire(config),encoding="utf8")
    data=[json.loads(line) for line in log.read_bytes().splitlines()] if log.exists() else []
    assert len(data)<=len(keys) and (not replay or len(data)==len(keys))
    result=[]
    for i,key in enumerate(keys):
        n,index,style,seed=key
        case=proof["cases"][str(n)]
        msgs,schema,choices,want=make_prompt(key,case)
        response=data[i]["response"] if i<len(data) else infer(msgs,seed,model,schema)
        assert 0<response["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
        choice=parse(response["answer"],choices)
        correct=choice==want
        message=dict(messages=msgs,schema=schema,answer=response["answer"])
        queries=case["1"][style]["queries"]
        initial=case["1"][style]["events"][:queries]
        # An independent fixture, not the model, supplies the reviewed
        # identity. A wrong answer or a vague request cannot commit.
        proceed=correct and want!="hold"
        if proceed:
            steps=case[want][style]["events"]
            assert steps[:queries]==initial
            suffix=steps[queries:]
        else:
            suffix=[{"status":"hold" if choice=="hold" else "rejected"}]
        tokens=count(wire([*initial,message,*suffix]))
        row={"key":key,**message,"response":response,"expected":want,"action":choice,"correct":correct,
             "verifiedEdit":proceed,"transcript":tokens,"modelTokens":response["input"]+response["output"]}
        if i<len(data): assert row==data[i]
        else:
            with log.open("ab") as f: f.write(wire(row).encode()+b"\n")
        result.append(row)
        if (i+1)%12==0: print(model,i+1,flush=True)
    return result

def summarize(rows):
    result={}
    for style in sorted({r['key'][2] for r in rows},reverse=True):
        group=[r for r in rows if r["key"][2]==style]
        active=[r for r in group if r["expected"]!="hold"]
        def measure(part):
            good=sum(r["correct"] for r in part)
            cost={k:sum(r["transcript"][k] for r in part) for k in part[0]["transcript"]}
            cost["modelOnly"]=sum(r["modelTokens"] for r in part)
            return dict(attempts=len(part),correct=good,totals=cost,
                        perCorrect={k:round(v/good,2) if good else None for k,v in cost.items()})
        result[style]={"all":measure(group),"edit":measure(active),
                       "correctHolds":sum(x["correct"] and x["expected"]=="hold" for x in group),
                       "missedHolds":sum(not x["correct"] and x["expected"]=="hold" for x in group),
                       "wrongEdits":sum(not x["correct"] and x["action"]!="hold" for x in active),
                       "unnecessaryHolds":sum(x["action"]=="hold" for x in active),
                       "medianModelMs":median(x["response"]["ms"] for x in group)}
    return result

def main(replay):
    proof=json.loads((OUT/"cost.json").read_bytes())
    assert proof["toolSha256"]=={n:digest(STAGE/n) for n in FILES}
    count=Counts();rows={}
    if replay:
        for m in MODELS: rows[m]=collect(m,None,proof,count,True)
    else:
        with server() as tags:
            for m in MODELS:
                rows[m]=collect(m,tags[m],proof,count,False)
                model_trials.api("/api/generate",{"model":m,"keep_alive":0})
    report={"toolSha256":proof["toolSha256"],"retries":0,"models":{k:summarize(v) for k,v in rows.items()},
            "combined":summarize(sum(rows.values(),[]))}
    dest=OUT/"models.json"
    if replay: assert report==json.loads(dest.read_bytes())
    else: dest.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",report["combined"])
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--replay",action="store_true")
    args=parser.parse_args()
    main(args.replay)
