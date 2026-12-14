"""Pinned, paired change requests. One model output replayed on all identical lists."""
from trial_signatures import (OUT,PRIOR,ROOT,ARMS,MODELS,SEEDS,model_trials,server,infer,random,
          digest,Path,wire,get,key,json,unique,check,sys,FROZEN)
import re
QUESTIONS=[
    ("소량","소량 목록에서 814 한 개만 9801로 바꿔줘.",814,9801),
    ("재고","재고에서 수량 3589를 9802로 정정해 줘.",3589,9802),
    ("장부","장부에 7851이라고 적힌 칸만 9803으로 고쳐 줘.",7851,9803),
    ("소량","소량에서 13을 17로 수정해 줘. 한 곳일 때만 고쳐.",13,17),
    ("재고","재고에서 3617이 적힌 곳을 104로 바꿔 줘. 없으면 멈춰.",3617,104),
    ("장부","장부의 13 한 개를 19로 바꿔 줘. 여러 곳이면 멈춰.",13,19)]
RULE=("요청에서 바꾸기 전 수는 old, 바꿀 수는 new에 각각 정수 하나로 적어. 도구가 원문에서 일치하는 개수를 확인해. "
      "값 하나를 교체하는 요청이 아니거나 두 수를 확정할 수 없으면 빈 객체를 써.")
SCHEMA=dict(type="object",properties=dict(old=dict(type="integer"),new=dict(type="integer")),additionalProperties=False)
RETRY="정확히 old와 new에 0 이상 9자리 이하의 정수를 하나씩 써. 모르면 빈 객체를 써."
def job(i,model,s,prior=None):
    name,prompt=QUESTIONS[i][:2]
    payload=dict(request=prompt,function=name,returns="목록<정수>")
    messages=[dict(role="system",content=RULE),dict(role="user",content=wire(payload))]
    if prior is not None:messages.extend([dict(role="assistant",content=prior),dict(role="user",content=RETRY)])
    return dict(model=model,messages=messages,format=SCHEMA,options={**model_trials.OPTIONS,"seed":s},stream=False,keep_alive="5m")
def parse(raw):
    try:
        check(type(raw)is str and len(raw)<=512)
        v=json.loads(raw,object_pairs_hook=unique)
        check(type(v)is dict and set(v)=={"old","new"})
        check(all(type(k)is int and 0<=k<1000000000 for k in v.values())and v["old"]!=v["new"])
        return [v["old"],v["new"]]
    except (ValueError,RecursionError):return None
def collect(live=False):
    assert digest(OUT/"frozen.json")==FROZEN
    order=[[i,s]for i in range(len(QUESTIONS))for s in SEEDS]
    random.Random(220363).shuffle(order)
    rows=[]
    def run(model,tag=None):
        folder=OUT/"pairs"/model.replace(":","-")
        prior=json.loads((OUT/"trials"/folder.name/"request.json").read_bytes())
        if live:
            assert prior["modelDigest"]==tag
            folder.mkdir(exist_ok=True,parents=True)
        config=folder/"request.json";log=folder/"answers.jsonl"
        data=wire(dict(model=model,modelDigest=prior["modelDigest"],order=order,code=digest(Path(__file__)),
               frozen=FROZEN,prompts=key(wire([job(i,model,s)for i,s in order])))).encode()
        if not config.exists():
            assert live and not log.exists()
            config.write_bytes(data)
        assert config.read_bytes()==data
        saved=[json.loads(line)for line in log.read_bytes().splitlines()]if log.exists()else []
        cursor=0
        for i,s in order:
            attempts=[];raw=None
            for retry in (0,1):
                req=job(i,model,s,raw);sig=key(wire(req));k=[i,s,retry]
                if cursor<len(saved):entry=saved[cursor]
                else:
                    assert live
                    entry=dict(key=k,request=sig,reply=infer(req["messages"],s,model,req["format"]))
                    with log.open("ab")as file:file.write(wire(entry).encode()+b"\n")
                assert entry["key"]==k and entry["request"]==sig
                assert 0<entry["reply"]["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
                attempts.append(entry);cursor+=1;raw=entry["reply"]["answer"]
                if parse(raw)is not None:break
            rows.append(dict(model=model,index=i,seed=s,attempts=attempts,choice=parse(raw)))
        assert cursor>=len(saved)
        print(model,len(order),cursor,flush=True)
    if live:
        with server()as tags:
            for model in MODELS:run(model,tags[model])
    else:
        for model in MODELS:run(model)
    return rows
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    print("PASS",len(collect("--live"in sys.argv)))
