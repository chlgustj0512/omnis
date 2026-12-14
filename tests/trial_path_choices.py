"""Compare the old list and expanded write table on identical local tasks.
Replay only pre-tested requests. Never execute a model-selected argument."""
from pathlib import Path
import argparse
import json
from random import Random
from statistics import median
from test_build_paths import ROOT,OUT,FILES,STAGE,digest
from review_build_paths import SIZES,Counts,menu,_rows,wire
from trial_light_choices import MODELS,model_trials,infer,server,parse

STYLES=("prior","writes")
RULE=("체력을 25로 설정할 소스 한 곳의 번호를 고르세요. 고른 문장이 실행될 때마다 변경이 적용됩니다. "
      "요청을 정확히 충족할 수 없거나 대상이 모호하면 보류하세요. 문자열 move 하나만 JSON으로 답하세요.")
TASKS={3:["피격될 때만 체력을 25로 바꿔.","회복할 때마다 체력을 25로 해 줘.","두 번째 회복 때만 25로 바꿔. 첫 회복은 그대로야."],
       24:["맞았을 때의 체력만 25로 맞춰.","회복값을 넣는 단계 전체를 25로 고정해.","회복하는 두 번 중 처음에만 25로 하고 싶어."],
       97:["통과할 때는 그대로, 피격 시 체력만 25로.","반복되는 회복을 모두 25로 바꿔.","다른 회복은 그대로 두고 마지막 한 번만 25로 해 줘."]}

def prompt(key,case):
    n,index,style,seed=key
    data=json.loads(case["1"][style]["events"][0]["reply"])
    order={str(case[str(k)][style]["choice"]):str(k) for k in range(4)}
    if style=="writes":
        items=menu(_rows(data,case["revision"],"체력"))
    else:
        items=[{"번호":str(r["choice"]),"위치":r["path"],"현재 연결":r["from"]} for r in data["matches"]]
    choices={item["번호"]:order[item["번호"]] for item in items}
    choices["보류"]="hold"
    messages=[{"role":"system","content":RULE},{"role":"user","content":wire({"요청":TASKS[n][index],"후보":items})}]
    schema={"type":"object","properties":{"move":{"type":"string","enum":list(choices)}},"required":["move"],"additionalProperties":False}
    return messages,schema,choices,("1","3","hold")[index]

def collect(model,tag,proof,count,replay):
    folder=OUT/"models"/model.replace(":","-")
    folder.mkdir(parents=True,exist_ok=True)
    cfg=folder/"config.json";log=folder/"trials.jsonl"
    keys=[[n,t,s,r] for n in SIZES for t in range(3) for s in STYLES for r in (17,29)]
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
        initial=case["1"][style]["events"][0]
        # An independent fixture, not the model, supplies the reviewed
        # identity. A wrong answer or a one-iteration request cannot commit.
        proceed=correct and want!="hold"
        if proceed:
            steps=case[want][style]["events"]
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
    for style in STYLES:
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
    main(parser.parse_args().replay)
