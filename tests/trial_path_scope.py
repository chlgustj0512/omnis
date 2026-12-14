"""Ask a separate scope question. No answer is an approval. For a cost
comparison replay the earlier independent choice only after a 'whole' answer."""
import argparse
import json
from random import Random
from trial_path_choices import OUT,STAGE,FILES,MODELS,TASKS,Counts,wire,model_trials,infer,server,parse,digest

RULE=("한 문장을 고치면 그 문장이 실행될 때마다 효과가 있습니다. 요청의 적용 범위만 판정하세요. "
      "모든 해당 실행을 바꾸려면 전체, 특정 회차나 한 번만이면 회차, 불확실하면 보류입니다. "
      "예를 들어 첫 회복에만 적용하면 회차입니다. 위치는 고르지 말고 move 하나로 답하세요.")

def collect(model,tag,replay,c,bench):
    folder=OUT/"models"/model.replace(":","-")
    log=folder/"scope.jsonl"
    cfg=folder/"scope-config.json"
    prior=folder/"trials.jsonl"
    events={tuple(r["key"]):r for r in map(json.loads,prior.read_bytes().splitlines())}
    keys=[[s,t,r] for s in TASKS for t in range(3) for r in (17,29)]
    Random(4061).shuffle(keys)
    if replay: tag=json.loads(cfg.read_bytes())["modelDigest"]
    assert tag==json.loads((folder/"config.json").read_bytes())["modelDigest"]
    config={"model":model,"modelDigest":tag,"options":model_trials.OPTIONS,"order":keys,
            "baseLog":digest(prior),"cost":digest(OUT/"cost.json"),"retries":0}
    if cfg.exists(): assert json.loads(cfg.read_bytes())==json.loads(wire(config))
    else:
        assert not replay and not log.exists()
        cfg.write_text(wire(config),encoding="utf8")
    data=[json.loads(l) for l in log.read_bytes().splitlines()] if log.exists() else []
    assert len(data)<=len(keys) and (not replay or len(data)==len(keys))
    rows=[]
    for i,key in enumerate(keys):
        s,t,seed=key
        order=["전체","회차","보류"] if seed==17 else ["보류","회차","전체"]
        schema={"type":"object","properties":{"move":{"type":"string","enum":order}},
                "required":["move"],"additionalProperties":False}
        msgs=[{"role":"system","content":RULE},{"role":"user","content":TASKS[s][t]}]
        response=data[i]["response"] if i<len(data) else infer(msgs,seed,model,schema)
        assert 0<response["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
        answer=parse(response["answer"],{v:v for v in order})
        head={"messages":msgs,"schema":schema,"answer":response["answer"]}
        model_tokens=response["input"]+response["output"]
        reference=events[s,t,"writes",seed]
        want=reference["expected"]
        choice=reference["action"] if answer=="전체" else "hold"
        wire_log=[head]
        if answer=="전체":
            model_tokens+=reference["modelTokens"]
            case=bench["cases"][str(s)]
            wire_log.extend([case["1"]["writes"]["events"][0],
                             {k:reference[k] for k in ("messages","schema","answer")}])
            if choice==want and want!="hold":
                wire_log.extend(case[want]["writes"]["events"][1:])
            else: wire_log.append({"status":"hold" if choice=="hold" else "rejected"})
        else:
            wire_log.append({"status":"hold"})
        row=dict(key=key,**head,response=response,scope=answer,expectedScope="전체" if t<2 else "회차",
                 action=choice,expected=want,correct=choice==want,modelTokens=model_tokens,transcript=c(wire(wire_log)))
        if i<len(data): assert row==data[i]
        else:
            with log.open("ab") as file: file.write(wire(row).encode()+b"\n")
        rows.append(row)
    return rows

def summary(rows):
    def metrics(r):
        success=sum(x["correct"] for x in r)
        total={key:sum(x["transcript"][key] for x in r) for key in r[0]["transcript"]}
        total["modelOnly"]=sum(x["modelTokens"] for x in r)
        return dict(count=len(r),correct=success,totals=total,
                    perCorrect={k:round(v/success,2) if success else None for k,v in total.items()})
    return dict(scopeCorrect=sum(x["scope"]==x["expectedScope"] for x in rows),
                passed=sum(x["scope"]=="전체" for x in rows),
                wronglyPassed=sum(x["scope"]=="전체" and x["expected"]=="hold" for x in rows),
                missedHolds=sum(not x["correct"] and x["expected"]=="hold" for x in rows),
                unnecessaryHolds=sum(x["action"]=="hold" and x["expected"]!="hold" for x in rows),
                all=metrics(rows),edit=metrics([r for r in rows if r["expected"]!="hold"]))

def main(replay):
    c=Counts()
    bench=json.loads((OUT/"cost.json").read_bytes())
    assert bench["toolSha256"]=={k:digest(STAGE/k) for k in FILES}
    pairs={}
    if replay:
        for m in MODELS: pairs[m]=collect(m,None,True,c,bench)
    else:
        with server() as tags:
            for m in MODELS:
                pairs[m]=collect(m,tags[m],False,c,bench)
                print(m,summary(pairs[m])["scopeCorrect"],flush=True)
                model_trials.api("/api/generate",{"model":m,"keep_alive":0})
    result={"toolSha256":bench["toolSha256"],"scopeModelCalls":36,"additionalLocationCalls":0,
            "combined":summary(sum(pairs.values(),[])),"models":{m:summary(rows) for m,rows in pairs.items()}}
    dest=OUT/"scope.json"
    if replay: assert result==json.loads(dest.read_bytes())
    else: dest.write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",result["combined"])

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--replay",action="store_true")
    main(parser.parse_args().replay)
