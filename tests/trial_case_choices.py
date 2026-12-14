"""Compare the old list and expanded write table on identical local tasks.
Replay only pre-tested requests. Never execute a model-selected argument."""
from pathlib import Path
import argparse
import json
from random import Random
from statistics import median
from review_build_cases import ROOT,OUT,FILES,STAGE,digest,SIZES,Counts,menu,pattern_menu,_rows,wire,MODES
from trial_light_choices import MODELS,model_trials,infer,server,parse

STYLES=MODES
RULE=("센서 재조회 간격을 25초로 고정할 대입 문장 하나의 번호를 고르세요. "
      "구별할 정보가 없거나 대상이 모호하면 보류하세요. 문자열 move 하나만 JSON으로 답하세요.")
TASKS=["값이 없다고 확인된 때만 간격을 25초로 해 줘.",
       "응답이 아직 미확인일 때만 25초 뒤에 다시 조회해.",
       "조회 자체가 실패한 경우에만 25초로 바꿔.",
       "세 경우 중 어느 쪽인지는 아직 안 정했어. 일단 하나만 25초로 하고 싶어."]

def prompt(key,case):
    n,index,style,seed=key
    mode="branches" if style=="labels" else style
    data=json.loads(case["1"][mode]["events"][0]["reply"])
    rows=_rows(data,case["revision"],"간격")
    items=pattern_menu(data,rows) if mode=="branches" else menu(rows)
    choices={str(j):str(pos) for j,pos in enumerate(case["order"])}
    rule=RULE
    if style=="labels":
        rule=RULE.replace("문장 하나의 번호","문장 하나의 경우 이름 전체")
        items=[r["경우"] for r in items]
        choices=dict(zip(items,choices.values(),strict=True))
    choices["보류"]="hold"
    messages=[{"role":"system","content":rule},{"role":"user","content":wire({"요청":TASKS[index],"후보":items})}]
    schema={"type":"object","properties":{"move":{"type":"string","enum":list(choices)}},"required":["move"],"additionalProperties":False}
    return messages,schema,choices,str(index) if index<3 else "hold"

def collect(model,tag,proof,count,replay,labels=False):
    folder=OUT/"models"/model.replace(":","-")
    folder.mkdir(parents=True,exist_ok=True)
    cfg=folder/("labels.json" if labels else "config.json")
    log=folder/("labels.jsonl" if labels else "trials.jsonl")
    styles=("labels",) if labels else STYLES
    keys=[[n,t,s,r] for n in SIZES for t in range(len(TASKS)) for s in styles for r in (17,29)]
    Random(6297).shuffle(keys)
    if replay: tag=json.loads(cfg.read_bytes())["modelDigest"]
    config={"model":model,"modelDigest":tag,"order":keys,"options":model_trials.OPTIONS,
            "costSha256":digest(OUT/"cost.json"),"toolSha256":proof["toolSha256"],"retries":0}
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
        msgs,schema,choices,want=prompt(key,case)
        response=data[i]["response"] if i<len(data) else infer(msgs,seed,model,schema)
        assert 0<response["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
        choice=parse(response["answer"],choices)
        correct=choice==want
        message=dict(messages=msgs,schema=schema,answer=response["answer"])
        mode="branches" if labels else style
        initial=case["1"][mode]["events"][0]
        # An independent fixture, not the model, supplies the reviewed
        # identity. A wrong answer or a vague request cannot commit.
        proceed=correct and want!="hold"
        if proceed:
            steps=case[want][mode]["events"]
            assert steps[0]==initial
            suffix=steps[1:]
        else:
            suffix=[{"status":"hold" if choice=="hold" else "rejected"}]
        tokens=count(wire([initial,message,*suffix]))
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

def main(replay,labels=False):
    proof=json.loads((OUT/"cost.json").read_bytes())
    assert proof["toolSha256"]=={n:digest(STAGE/n) for n in FILES}
    count=Counts();rows={}
    if replay:
        for m in MODELS: rows[m]=collect(m,None,proof,count,True,labels)
    else:
        with server() as tags:
            for m in MODELS:
                rows[m]=collect(m,tags[m],proof,count,False,labels)
                model_trials.api("/api/generate",{"model":m,"keep_alive":0})
    report={"toolSha256":proof["toolSha256"],"retries":0,"models":{k:summarize(v) for k,v in rows.items()},
            "combined":summarize(sum(rows.values(),[]))}
    dest=OUT/("labels.json" if labels else "models.json")
    if replay: assert report==json.loads(dest.read_bytes())
    else: dest.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",report["combined"])
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--replay",action="store_true")
    parser.add_argument("--labels",action="store_true")
    args=parser.parse_args()
    main(args.replay,args.labels)
