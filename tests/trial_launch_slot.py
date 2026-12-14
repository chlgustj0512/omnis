"""Collect suggestions on local synthetic programs only. Keep expected answers in another file."""
import rem_release as rel
rel.setup()
from test_build_routes import ROOT,OUT,read,sha,digest,tools,wire,json
from review_field_model import MODELS,model_trials,infer,server
from shifts_release import LAST as ORIGINAL
from slot_pick import grouped
import sys,random

RESULT=ROOT/"output/slot-trial-0.23"
ARMS=("rows","grouped")
SEEDS=(17,29)
RULE=("한 문장의 호출 목록에서 요청에 맞는 호출 번호 하나를 고르세요. 모든 조건을 만족하는 호출이 정확히 하나일 때만 고르세요. "
      "여럿이거나 없으면 0입니다. 번호는 왼쪽에서부터 1로 시작합니다. 바꾸는 대상은 a뿐입니다. JSON pick에 정수만 쓰세요.")
SCHEMA={"type":"object","properties":{"pick":{"type":"integer","enum":[0,1,2,3,4]}},"required":["pick"],"additionalProperties":False}
QUESTIONS=[
    (3,"왼쪽 호출의 a를 7로 바꿔 줘."),
    (3,"첫 호출은 그대로 두고 뒤에 있는 호출에서 a만 7로."),
    (3,"a가 3인 호출을 찾아 그 a를 7로 바꿔 줘."),
    (24,"세 호출 중 맨 앞에서 a를 7로 고쳐 줘."),
    (24,"가운데 호출에서만 a를 7로."),
    (24,"명령 번호가 25인 호출의 a를 7로 바꿔 줘."),
    (24,"실행 중에 결과를 한 번 읽은 호출의 a를 7로 고쳐 줘."),
    (97,"명령 9의 a만 7로 수정해 줘."),
    (97,"호출 번호 2에서 a만 7로 바꿔 줘."),
    (97,"오른쪽에서 두 번째 호출의 a를 7로."),
    (97,"가장 오른쪽 호출에서만 a를 7로 고쳐 줘."),
    (97,"명령 번호가 31인 호출의 a를 7로 올려 줘.")]

def rows(cases,n):
    cols=cases[f"{n}-1"]["traces"]["menu"][1]
    return [dict(zip(cols["fields"],r,strict=True)) for r in cols["rows"]]

def messages(cases,i,arm):
    n,q=QUESTIONS[i]
    records=rows(cases,n)
    if arm=="rows":menu=records
    else:
        assert arm=="grouped"
        menu=grouped(records)
    return [dict(role="system",content=RULE),dict(role="user",content=wire(dict(request=q,menu=menu)))]

def collect(live=False):
    cases=read("slots")["cases"]
    keys=[[i,m,s] for i in range(len(QUESTIONS)) for m in ARMS for s in SEEDS]
    random.Random(31721).shuffle(keys)
    out=[]
    def run(model,tag=None):
        dest=RESULT/model.replace(":","-")
        config=dest/"config.json";log=dest/"replies.jsonl"
        if live:dest.mkdir(exist_ok=True,parents=True)
        prior=json.loads((ORIGINAL/"suggest"/dest.name/"config.json").read_bytes())
        if live:assert tag==prior["modelDigest"]
        assert prior["options"]==model_trials.OPTIONS
        cfg=wire(dict(model=model,modelDigest=prior["modelDigest"],toolSha256=tools(),options=model_trials.OPTIONS,
                      rule=RULE,format=SCHEMA,questions=QUESTIONS,order=keys,source=digest(OUT/"slots.json"),
                      prompts=sha(wire([messages(cases,i,m) for i,m,s in keys]).encode()))).encode()
        if config.exists():assert config.read_bytes()==cfg
        else:
            assert live and not log.exists()
            config.write_bytes(cfg)
        recorded=[json.loads(v) for v in log.read_bytes().splitlines()] if log.exists() else []
        assert len(recorded)<=len(keys) and (live or len(recorded)==len(keys))
        for j,key in enumerate(keys):
            i,m,s=key;prompt=messages(cases,i,m)
            if j<len(recorded):r=recorded[j]
            else:
                r=dict(model=model,key=key,prompt=sha(wire(prompt).encode()),reply=infer(prompt,s,model,SCHEMA))
                with log.open("ab") as f:f.write(wire(r).encode()+b"\n")
            assert (r["model"],r["key"],r["prompt"])==(model,key,sha(wire(prompt).encode()))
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
