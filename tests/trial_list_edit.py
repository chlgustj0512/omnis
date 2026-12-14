"""Pinned, paired change requests. Direct, positional, ambiguous and negative instructions."""
from trial_signatures import (OUT,PRIOR,ROOT,ARMS,MODELS,SEEDS,model_trials,server,infer,random,
          digest,Path,wire,get,key,json,unique,check,sys,FROZEN)
import re
from test_list_edit import OUT,PRIOR
# at=0 is never a valid position. Omit "at" to request a unique occurrence.
QUESTIONS=[
 ("소량","맨 끝이 아니라 1번째 칸에 적힌 13을 -6으로 바꿔 줘.",[13,-6,1],"applied"),
 ("소량","3번째 칸의 13을 808로 수정.",[13,808,3],"applied"),
 ("재고","재고 24번째 칸이 13이면 0으로 바꿔.",[13,0,24],"applied"),
 ("장부","장부에서 7860을 -703으로 수정해 줘.",[7860,-703],"applied"),
 ("재고","정정할 값은 700이고 지금 적힌 값은 3584야. 고쳐 줘.",[3584,700],"applied"),
 ("장부","2번째 칸에 13이 있으면 900으로 고쳐 줘.",[13,900,2],"E_PRIOR"),
 ("소량","4번째 칸에서 13을 10으로 바꿔 줘.",[13,10,4],"E_INDEX"),
 ("장부","13 한 곳만 720으로 수정해 줘. 중복이면 멈춰.",[13,720],"E_MULTIPLE"),
 ("재고","3609를 300으로 바꿔 줘. 없으면 추가하지 마.",[3609,300],"E_MISSING"),
 ("장부","13을 7851로 바꾸지 마.",None,"hold"),
 ("소량","814를 13으로 바꾸면 중복일까? 확인만 해 줘.",None,"hold"),
 ("재고","3580을 9로, 3581을 8로 바꿔 줘.",None,"hold")]
RULE=("정수 목록의 한 칸 수정 요청이면 old에 현재 값, new에 바꿀 값을 정수로 써. 순번을 직접 지정한 경우에만 at에 1부터 세는 정수 순번도 써. "
      "그 외에는 at을 생략해. 도구가 원문과 대조해. 금지, 질문, 여러 변경, 불확실한 요청은 빈 객체 {}를 써.")
SCHEMA=dict(type="object",properties={k:dict(type="integer")for k in ("old","new","at")},additionalProperties=False)
RETRY="수정은 old와 new, 순번이 있을 때만 at을 써. 수정하지 않을 때는 빈 객체를 써."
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
        check(type(v)is dict)
        if not v:return []
        check(set(v)in ({"old","new"},{"old","new","at"}) and 1<=v.get("at",1)<=1000000)
        check(all(type(k)is int and abs(k)<1000000000 for k in v.values())and v["old"]!=v["new"])
        return [v[k]for k in ("old","new","at")if k in v]
    except (ValueError,RecursionError):return None
def collect(live=False):
    assert digest(PRIOR/"frozen.json")==FROZEN and wire(QUESTIONS)==wire(json.loads((OUT/"tasks.json").read_bytes()))
    order=[[i,s]for i in range(len(QUESTIONS))for s in SEEDS]
    random.Random(220363).shuffle(order)
    rows=[]
    def run(model,tag=None):
        folder=OUT/"pairs"/model.replace(":","-")
        prior=json.loads((PRIOR/"trials"/folder.name/"request.json").read_bytes())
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
