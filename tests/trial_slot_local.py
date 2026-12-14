"""Only synthetic questions reach a private loopback Ollama process. No scoring data here."""
import trial_slot_query as base
from trial_slot_query import ROOT,MODELS,SEEDS,model_trials,server,infer,json,random,wire,sha,digest,sys,slot_query
from slot_local import BRIEF
RESULT=ROOT/"output/build-opt-0.23/paired"
ARMS=("standard","brief")
QUESTIONS=[
 (3,"a를 7로 변경해. 왼쪽에서 첫 번째 호출만 해당해."),
 (3,"마지막 호출 하나만 골라서 a 자리에 7을 써 줘."),
 (3,"명령 번호가 17이면 그 호출의 a에 7을 넣어."),
 (3,"한 번 발급된 호출 한 곳에만 a 값을 7로 해 줘."),
 (24,"두 번째 호출의 a만 7로 바꿔. 왼쪽부터 세면 돼."),
 (24,"끝에서 세 번째에 있는 호출의 a에 7을 넣어 줘."),
 (24,"명령 번호 25인 호출의 a 값을 7로 지정해 줘."),
 (24,"명령 번호 24인 곳의 a만 7로 고쳐 줘."),
 (97,"a 값은 7. 왼쪽 기준 세 번째 호출에만 적용해."),
 (97,"뒤에서 두 번째로 등장한 호출만 a가 7이 되게 해 줘."),
 (97,"명령 33에 있는 a 하나를 7로 수정할래."),
 (97,"읽은 횟수가 0인 호출 하나를 골라 a를 7로 맞춰 줘.")]

def request(i,arm,model,seed):
    assert arm in ARMS
    return dict(model=model,options={**model_trials.OPTIONS,"seed":seed},format=slot_query.SCHEMA,
         messages=[dict(role="system",content=slot_query.RULE if arm=="standard" else BRIEF),
                   dict(role="user",content=wire(dict(request=QUESTIONS[i][1])))],stream=False,keep_alive="5m")

def collect(live=False):
    assert set(QUESTIONS).isdisjoint(base.QUESTIONS+base.prior.QUESTIONS)
    keys=[[i,a,s] for i in range(len(QUESTIONS)) for a in ARMS for s in SEEDS]
    random.Random(711093).shuffle(keys)
    out=[]
    def run(model,tag=None):
        dest=RESULT/model.replace(":","-")
        if live:dest.mkdir(exist_ok=True,parents=True)
        config=dest/"request.jsonl";log=dest/"replies.jsonl"
        old=json.loads((base.RESULT/dest.name/"config.json").read_bytes())
        if live:assert tag==old["modelDigest"]
        prompts=[request(i,a,model,s) for i,a,s in keys]
        cfg=wire(dict(model=model,modelDigest=old["modelDigest"],questions=QUESTIONS,order=keys,
                      requests=sha(wire(prompts).encode()),source=digest(ROOT/"output/build-small-0.23/slots.json"))).encode()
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
            if live and (j+1)%12==0:print(model,j+1,flush=True)
    if live:
        with server() as tags:
            for m in MODELS:run(m,tags[m])
    else:
        for m in MODELS:run(m)
    return out
if __name__=="__main__":print("responses",len(collect("--live" in sys.argv[1:])))
