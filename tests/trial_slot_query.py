"""Fresh prompts for local synthetic calls. No expected choices or editor authority here."""
import exact_release as rel
rel.setup()
import trial_launch_slot as prior
from trial_launch_slot import (ROOT,MODELS,SEEDS,model_trials,server,infer,json,random,wire,sha,digest,
                               tools,read,rows,grouped,sys)
import slot_query

RESULT=ROOT/"output/slot-query-0.23"
ARMS=("rows","grouped","query")
QUESTIONS=[
    (3,"맨 끝에 있는 호출에서 a를 7로 정해 줘."),
    (3,"호출 번호 1에서 a에 넣는 숫자만 7로 바꿔."),
    (3,"명령이 17인 곳에서 a를 7로 올려 줘."),
    (3,"발급 수가 1인 호출의 a만 7로 설정해 줘."),
    (24,"뒤에서 두 번째로 나오는 호출에만 a로 7을 줘."),
    (24,"명령 번호 9번의 a를 7로 맞춰 줘."),
    (24,"왼쪽부터 세 번째에 있는 호출의 a만 7로 수정."),
    (24,"명령 23을 찾아 a에 7을 넣어 줘."),
    (97,"오른쪽에서 세 번째의 a를 7로 바꾸자."),
    (97,"a를 7로 고칠 곳은 왼쪽에서 4번째 호출이야."),
    (97,"명령 번호 25에 해당하는 호출만 a를 7로 변경해 줘."),
    (97,"아직 읽지 않은 호출 하나의 a를 7로 고쳐 줘.")]
def request(cases,i,arm,model,seed):
    n,q=QUESTIONS[i]
    if arm=="query":
        rule,fmt=slot_query.RULE,slot_query.SCHEMA
        body=dict(request=q)
    else:
        assert arm in prior.ARMS
        menu=rows(cases,n)
        rule,fmt=prior.RULE,prior.SCHEMA
        body=dict(request=q,menu=menu if arm=="rows" else grouped(menu))
    return dict(model=model,options={**model_trials.OPTIONS,"seed":seed},format=fmt,
         messages=[dict(role="system",content=rule),dict(role="user",content=wire(body))],stream=False,keep_alive="5m")

def collect(live=False):
    assert set(QUESTIONS).isdisjoint(prior.QUESTIONS)
    assert tools()==read("verification")["toolSha256"]
    cases=read("slots")["cases"]
    assert cases==rel.prior("slots")["cases"]
    keys=[[i,a,s] for i in range(len(QUESTIONS)) for a in ARMS for s in SEEDS]
    random.Random(49312).shuffle(keys)
    out=[]
    def run(model,tag=None):
        dest=RESULT/model.replace(":","-")
        if live:dest.mkdir(exist_ok=True,parents=True)
        config=dest/"config.json";log=dest/"replies.jsonl"
        saved=json.loads((prior.RESULT/dest.name/"config.json").read_bytes())
        if live:assert tag==saved["modelDigest"]
        assert saved["options"]==model_trials.OPTIONS
        prompts=[request(cases,i,a,model,s) for i,a,s in keys]
        cfg=wire(dict(model=model,modelDigest=saved["modelDigest"],toolSha256=tools(),questions=QUESTIONS,
                      order=keys,source=digest(rel.OUT/"slots.json"),requests=sha(wire(prompts).encode()))).encode()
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
