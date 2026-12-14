"""The editor supplies numeric fields. Only the target is model-selected.
Never send source, paths, revisions, IDs, action rights or answers to a model.
"""
from project_market import (TASKS,MODELS,SEEDS,OUT,PRIOR,Path,model_trials,digest,wire,key,get,read,json,sys,label)
from trial_list_edit import random,server,infer,unique,check
FROZEN="d2e8917ebc361c25c1079a081b98d0c4f389fcab6377899920b8081d9d74cbf8"
ARMS=("number","name")
def menu(arm):
    source=get("market")["query"]["rows"]
    names=[label(q)for q in source]
    check(len(set(names))==len(names))
    return {(str(v["site"])if arm=="number"else label(v)):v["site"]for v in source}
def job(i,arm,model,s,prior=None):
    rules=("사용자가 한 곳의 수정을 요청하면 그 대상의 "+("번호" if arm=="number"else"별명::함수명")+
          "를 target에 문자열로 적어. 조회, 금지, 여러 대상, 모호한 경우는 보류라고 적어. 숫자와 위치는 도구가 따로 검사해.")
    prompt,old,new,at=TASKS[i][:4]
    rows=get("market")["query"]["rows"]
    payload=dict(요청=prompt,기존값=old,새값=new,대상=([[v["site"],label(v)]for v in rows] if arm=="number"else [label(v)for v in rows]))
    if at:payload["순번"]=at
    messages=[dict(role="system",content=rules),dict(role="user",content=wire(payload))]
    if prior is not None:messages.extend([dict(role="assistant",content=prior),
        dict(role="user",content="target은 다음 값 중 하나만 선택해. "+wire([*menu(arm),"보류"]))])
    schema=dict(type="object",properties={"target":dict(type="string")},required=["target"],additionalProperties=False)
    return dict(model=model,messages=messages,format=schema,options={**model_trials.OPTIONS,"seed":s},stream=False,keep_alive="5m")
def parse(arm,raw):
    try:
        check(type(raw)is str and len(raw)<=512)
        result=json.loads(raw,object_pairs_hook=unique)
        check(type(result)is dict and set(result)=={"target"} and type(result["target"])is str)
        name=result["target"]
        return 0 if name=="보류"else menu(arm).get(name)
    except (ValueError,RecursionError):return None
def collect(live=False):
    assert digest(OUT/"market.json")==FROZEN and wire(TASKS)==wire(get("market")["questions"])
    order=[[i,a,s]for i in range(len(TASKS))for a in ARMS for s in SEEDS]
    random.Random(220412).shuffle(order)
    rows=[]
    def run(model,tag=None):
        folder=OUT/"trial"/model.replace(":","-")
        prev=read(PRIOR/"pairs"/folder.name/"request.json")
        if live:
            assert prev["modelDigest"]==tag
            folder.mkdir(exist_ok=True,parents=True)
        config=folder/"request.json";log=folder/"answers.jsonl"
        data=wire(dict(model=model,modelDigest=prev["modelDigest"],order=order,code=digest(Path(__file__)),
               frozen=FROZEN,prompts=key(wire([job(i,a,model,s)for i,a,s in order])))).encode()
        if not config.exists():
            assert live and not log.exists()
            config.write_bytes(data)
        assert config.read_bytes()==data
        saved=[json.loads(line)for line in log.read_bytes().splitlines()]if log.exists()else []
        cursor=0
        for i,a,s in order:
            attempts=[];raw=None
            for retry in (0,1):
                req=job(i,a,model,s,raw);sig=key(wire(req));k=[i,a,s,retry]
                if cursor<len(saved):entry=saved[cursor]
                else:
                    assert live
                    entry=dict(key=k,request=sig,reply=infer(req["messages"],s,model,req["format"]))
                    with log.open("ab")as file:file.write(wire(entry).encode()+b"\n")
                assert entry["key"]==k and entry["request"]==sig
                assert 0<entry["reply"]["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
                attempts.append(entry);cursor+=1;raw=entry["reply"]["answer"]
                if parse(a,raw)is not None:break
            rows.append(dict(model=model,arm=a,index=i,seed=s,attempts=attempts,choice=parse(a,raw)))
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
