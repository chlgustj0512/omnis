"""A paired synthetic local trial. No reference answer is sent to the models."""
import trial_restore as prior
from trial_restore import (MODELS, SEEDS, model_trials, server, infer, json, random, wire, sha, sys,
                           read, OUT, digest, QUESTIONS, GOLD_FILE, view)
RESULT=OUT.parent/"restore-query-0.23"/"trial"
ARMS=("digits","filter","catalog")
RULE=("요청에 쓰인 복구 조건만 있는 그대로 옮겨. "
      "복구할 입력 하나마다 입력 이름과 원하는 개수를 적어. 같은 입력의 서로 다른 조건은 따로 적어. "
      "한 조건 안에서는 전부 만족해야 해. 요청에 없는 조건은 빼. 왼쪽과 오른쪽은 1부터 센 호출 위치야. "
      "현재와 이전은 값이야. 도구가 표에서 찾아 개수가 안 맞으면 보류해. 유지할 입력은 빼. "
      "조건을 표현할 수 없으면 빈 배열로 답해.")
INT={"type":"integer","minimum":1}
VALUE={"type":["integer","string","boolean"]}
ITEM={"type":"object","properties":{"입력":{"type":"string"},"개수":INT,"왼쪽":INT,"오른쪽":INT,
                                    "현재":VALUE,"이전":VALUE},
      "required":["입력","개수"],"additionalProperties":False}
FORM={"type":"object","properties":{"찾기":{"type":"array","items":ITEM}},
      "required":["찾기"],"additionalProperties":False}

def request(i,arm,model,seed):
    assert arm in ARMS
    obj=prior.request(i,"digits",model,seed)
    if arm=="digits":return obj
    tag,q=QUESTIONS[i];v=view(tag)
    obj["format"]=FORM
    obj["messages"][0]["content"]=RULE
    if arm=="catalog":
        catalog=sorted(set((r["input"]["name"],r["input"]["type"]) for r in v.rows()))
        obj["messages"][1]["content"]=wire(dict(menu=dict(key=v.key,scope="all-executions",
            inputs=[dict(입력=k,종류=t) for k,t in catalog]),request=q))
    return obj

def collect(live=False):
    assert len(set(QUESTIONS))==12
    keys=[[i,a,s] for i in range(len(QUESTIONS)) for a in ARMS for s in SEEDS]
    random.Random(475813).shuffle(keys)
    out=[]
    def run(model,tag=None):
        dest=RESULT/model.replace(":","-")
        if live:dest.mkdir(exist_ok=True,parents=True)
        config=dest/"request.jsonl";log=dest/"replies.jsonl"
        old=json.loads((OUT/"selection"/dest.name/"request.jsonl").read_bytes())
        if live:assert tag==old["modelDigest"]
        prompts=[request(i,a,model,s) for i,a,s in keys]
        cfg=wire(dict(model=model,modelDigest=old["modelDigest"],questions=QUESTIONS,order=keys,
                      requests=sha(wire(prompts).encode()),source=digest(OUT/"restore.json"),gold=digest(GOLD_FILE))).encode()
        if config.exists():assert config.read_bytes()==cfg
        else:
            assert live and not log.exists()
            config.write_bytes(cfg)
        recorded=[json.loads(v) for v in log.read_bytes().splitlines()] if log.exists() else []
        assert len(recorded)<=len(keys) and (live or len(recorded)==len(keys))
        for j,(key,prompt) in enumerate(zip(keys,prompts,strict=True)):
            sig=sha(wire(prompt).encode())
            if j<len(recorded):r=recorded[j]
            else:
                r=dict(model=model,key=key,request=sig,reply=infer(prompt["messages"],key[-1],model,prompt["format"]))
                with log.open("ab") as f:f.write(wire(r).encode()+b"\n")
            assert (r["model"],r["key"],r["request"])==(model,key,sig)
            assert 0<r["reply"]["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
            out.append(r)
            if live and (j+1)%6==0:print(model,j+1,flush=True)
    if live:
        with server() as tags:
            for m in MODELS:run(m,tags[m])
    else:
        for m in MODELS:run(m)
    return out

if __name__=="__main__":print("responses",len(collect("--live" in sys.argv[1:])))
