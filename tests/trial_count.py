"""Local paired trials. Keep the exact same rows, count, request and tool access."""
from trial_restore import (MODELS, SEEDS, model_trials, server, infer, json, random, wire, sha, sys,
                           OUT as OLD, digest, view, RULE, SCHEMA, Path)
from restore_count import CountView

OUT=OLD.parent/"writer-0.23"
ARMS=("all","limited")
CASES=[
    ("list3",1,"현재 값이 9인 호출만 복구해 줘."),
    ("list3",2,"두 호출 모두 a를 3으로 되돌려 줘."),
    ("list3",1,"a를 3에서 다른 수로 바꾼 호출 중 하나를 복구해 줘. 어느 쪽인지는 아직 몰라."),
    ("list24",2,"9로 바꾼 곳은 남겨 두고 나머지만 되돌려 줘."),
    ("list24",1,"오른쪽에서 두 번째 호출의 a만 복구해 줘."),
    ("list24",2,"지금 10인 호출 두 곳의 수정만 취소해 줘."),
    ("list97",2,"현재 값이 8 또는 11인 곳만 원래대로 해 줘."),
    ("list97",1,"오른쪽에서 두 번째 a만 3으로 돌려 줘."),
    ("list97",1,"현재 a가 7인 변경만 취소해 줘."),
    ("orders",2,"수량은 건드리지 말고 상품과 포장만 돌려 줘."),
    ("orders",1,"주문을 3개에서 2개로 되돌려 줘. 차와 포장은 유지해."),
    ("orders",2,"첫 번째 주문에서 상품과 수량을 복구해 줘. 두 번째 주문은 그대로 둬.")]
QUESTIONS=[(tag,text)for tag,n,text in CASES]
GOLD_FILE=Path(__file__).with_name("count_expected.py")

def request(i,arm,model,seed):
    tag,num,text=CASES[i]
    v=view(tag)
    assert arm in ARMS
    return dict(model=model,options={**model_trials.OPTIONS,"seed":seed},
        format=SCHEMA if arm=="all" else CountView(v,num).schema(),
        messages=[dict(role="system",content=RULE),
                  dict(role="user",content=wire(dict(menu=v.panel(),개수=num,request=text)))],
        stream=False,keep_alive="5m")

def collect(live=False,*,arms=ARMS,make=request,trial="trial",order=490591):
    keys=[[i,a,s] for i in range(len(CASES)) for a in arms for s in SEEDS]
    random.Random(order).shuffle(keys)
    result=[]
    def run(model,tag=None):
        dest=OUT/trial/model.replace(":","-")
        if live:dest.mkdir(exist_ok=True,parents=True)
        config=dest/"request.jsonl";log=dest/"replies.jsonl"
        prior=json.loads((OLD/"selection"/dest.name/"request.jsonl").read_bytes())
        if live:assert tag==prior["modelDigest"]
        jobs=[make(i,a,model,s) for i,a,s in keys]
        cfg=wire(dict(model=model,modelDigest=prior["modelDigest"],questions=CASES,order=keys,
                      requests=sha(wire(jobs).encode()),source=digest(OLD/"restore.json"),gold=digest(GOLD_FILE))).encode()
        if config.exists():assert config.read_bytes()==cfg
        else:
            assert live and not log.exists()
            config.write_bytes(cfg)
        recorded=[json.loads(line)for line in log.read_bytes().splitlines()]if log.exists() else []
        assert len(recorded)<=len(keys) and (live or len(recorded)==len(keys))
        for j,(key,prompt)in enumerate(zip(keys,jobs,strict=True)):
            sig=sha(wire(prompt).encode())
            if j<len(recorded):r=recorded[j]
            else:
                r=dict(model=model,key=key,request=sig,reply=infer(prompt["messages"],key[-1],model,prompt["format"]))
                with log.open("ab")as f:f.write(wire(r).encode()+b"\n")
            assert (r["model"],r["key"],r["request"])==(model,key,sig)
            assert 0<r["reply"]["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
            result.append(r)
            if live and (j+1)%12==0:print(model,j+1,flush=True)
    if live:
        with server() as tags:
            for m in MODELS:run(m,tags[m])
    else:
        for m in MODELS:run(m)
    return result

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    print("responses",len(collect("--live" in sys.argv[1:])))
