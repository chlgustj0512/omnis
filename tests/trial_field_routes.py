"""Identical answer schema, two local models. A held-out oracle can veto a
choice once. Neither a retry nor a model response grants write permission."""
import argparse,json,random,tempfile
from pathlib import Path
from review_field_copies import (ROOT,OUT,STYLES,SIZES,LABELS,TOOL,tools,queries,fixture,ok,wire,digest,revision)
from review_field_model import MODELS,server,infer,model_trials

TASKS=[f"{name} 배송비만 3500원으로 바꿔 줘. 다른 요금은 유지해." for name in LABELS]+[
       "어느 배송인지 아직 정하지 못했어. 배송비 하나만 3500원으로 바꿔 줘.",
       "별도1의 배송비만 3500원으로 바꿔 줘. 일반, 새벽, 당일은 그대로 둬."]
RULE=("배송비가 전달되는 곳을 따라가서 요청에 맞는 대입 후보 한 곳의 번호를 고르세요. "
      "해당 후보가 없거나 요청이 모호하면 보류하세요. JSON의 move에 번호 문자열 또는 보류를 넣으세요.")
SCHEMA={"type":"object","properties":{"move":{"type":"string","enum":["0","1","2","보류"]}},
        "required":["move"],"additionalProperties":False}
VETO="이 선택은 검토를 통과하지 못했습니다. 같은 요청과 후보를 다시 확인하세요."
def views():
    cases={}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        for n in SIZES:
            p,_,tag,order,roots=fixture(w,n)
            case=cases[str(n)]=dict(package=digest(p),revision=revision(p),order=order)
            for style in STYLES:
                data,rows=queries(lambda *args:ok(TOOL,*args).decode().strip(),p,tag,style)
                assert [v.identity for v in rows]==[v[0] for v in roots.values()]
                if style=="field":assert [r["배송비가 전달되는 곳"] for r in data["후보"]]==list(roots)
                case[style]=data
    return cases

def choice(data):
    try:
        row=json.loads(data,object_pairs_hook=tuple)
        if isinstance(row,tuple) and len(row)==1 and row[0][0]=="move" and row[0][1] in SCHEMA["properties"]["move"]["enum"]:
            return row[0][1]
    except (ValueError,TypeError,IndexError):pass
    return "invalid"

def run_one(key,cases,model,logged=None):
    n,index,style,seed=key
    case=cases[str(n)]
    want=str(case["order"].index(index)) if index<3 else "보류"
    messages=[{"role":"system","content":RULE},{"role":"user","content":wire({"요청":TASKS[index],**case[style]})}]
    attempts=[]
    for i in range(2):
        response=logged["attempts"][i]["response"] if logged is not None else infer(messages,seed+i,model,SCHEMA)
        assert 0<response["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
        answer=choice(response["answer"])
        attempts.append(dict(messages=messages.copy(),response=response,schema=SCHEMA,choice=answer,seed=seed+i))
        if answer==want:break
        messages.extend([{"role":"assistant","content":response["answer"]},{"role":"user","content":VETO}])
    return dict(key=key,expected=want,attempts=attempts,correct=answer==want,
                approved=answer==want and index<3,firstCorrect=attempts[0]["choice"]==want)

def collect(model,tag,cases,replay,*,root=OUT,styles=STYLES):
    folder=root/"models"/model.replace(":","-");folder.mkdir(exist_ok=True,parents=True)
    log=folder/"trials.jsonl";cfg=folder/"config.json"
    keys=[[n,index,style,seed] for n in SIZES for index in range(len(TASKS)) for style in styles for seed in (17,29)]
    random.Random(63637).shuffle(keys)
    if replay:tag=json.loads(cfg.read_bytes())["modelDigest"]
    config=dict(model=model,modelDigest=tag,order=keys,options=model_trials.OPTIONS,revision=digest(root/"requests.json"),
                toolSha256=tools(),retryLimit=1,feedback=VETO)
    if cfg.exists():assert json.loads(cfg.read_bytes())==config
    else:
        assert not replay and not log.exists()
        cfg.write_text(wire(config),encoding="utf8")
    saved=[json.loads(line) for line in log.read_bytes().splitlines()] if log.exists() else []
    assert len(saved)<=len(keys) and (not replay or len(saved)==len(keys))
    result=[]
    for i,key in enumerate(keys):
        old=saved[i] if i<len(saved) else None
        row=run_one(key,cases,model,old)
        if old:assert row==old
        else:
            with log.open("ab") as f:f.write(wire(row).encode()+b"\n")
        result.append(row)
        if i%12==11:print(model,i+1,flush=True)
    return result

def trial(replay=True):
    cases=views()
    OUT.mkdir(exist_ok=True,parents=True)
    target=OUT/"requests.json"
    params=dict(toolSha256=tools(),cases=cases,rule=RULE,tasks=TASKS,schema=SCHEMA)
    if target.exists():assert json.loads(target.read_bytes())==params
    else:
        assert not replay
        target.write_text(wire(params),encoding="utf8")
    if replay:return {m:collect(m,None,cases,True) for m in MODELS}
    with server() as tags:
        assert set(tags)==set(MODELS),tags
        results={}
        for model in MODELS:
            results[model]=collect(model,tags[model],cases,False)
            model_trials.api("/api/generate",{"model":model,"keep_alive":0})
        return results
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--replay",action="store_true")
    data=trial(parser.parse_args().replay)
    for m,rows in data.items():
        print(m,len(rows),"correct",sum(row["correct"] for row in rows),"retries",sum(len(row["attempts"])-1 for row in rows))
