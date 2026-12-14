"""Collect model choices before any scoring. No source, logs or user data leave this PC."""
import reread_release as rel
rel.setup()
from test_build_routes import ROOT,OUT,tools,read,wire,sha,digest,json
from review_field_model import MODELS,model_trials,infer,server
from shifts_release import LAST as ORIGINAL
import random,sys

RESULT=ROOT/"output/location-trial-0.23"
RULE=("목록에서 요청과 일치하는 모든 문장을 생각한 뒤 정확히 한 문장으로 좁혀질 때만 번호 하나를 제안하세요. "
      "같은 조건의 문장이 여럿이거나 일치하는 문장이 없으면 반드시 0입니다. "
      "위치는 세 숫자를 하이픈으로 연결한 값입니다. JSON의 pick에 정수만 넣으세요.")
SCHEMA={"type":"object","properties":{"pick":{"type":"integer","enum":[0,1,2,3]}},"required":["pick"],"additionalProperties":False}
QUESTIONS=[
 (3,"위치가 2-3-1인 포장 문장에서 매번 4개를 주문하게 바꿔 줘."),
 (3,"포장 수량을 4로 올려 줘. 두 후보 중 아래쪽에 있는 문장이야."),
 (3,"두 장 중 한 장만 읽은 포장 문장을 매번 4개로 바꿔 줘."),
 (24,"발급한 표 3개 중 2개를 읽은 첫 문장의 수량을 4로 고쳐 줘."),
 (24,"20-3-1은 그대로 두고 20-5-1의 수량만 4로 올려 줘."),
 (24,"읽은 표가 세 장인 문장을 찾아 4개로 바꿔 줘."),
 (97,"포장 수량을 4로 바꿔 줘. 위치 35-3-1이야."),
 (97,"35-4-1 위치의 포장 수량을 4개로 수정해."),
 (97,"표를 절반 읽은 곳 중 읽은 장수가 두 장인 문장을 4개로 수정해."),
 (97,"포장 결과 중 절반만 읽었던 위치의 수량을 4개로 올려 줘.")]
ARMS=("full","compact")
SEEDS=(17,29)
def messages(cases,i,mode):
    n,q=QUESTIONS[i]
    menu=cases[str(n)]["edits"]["1"]["traces"]["compact" if mode=="named" else mode][1]
    if mode=="named":
        from location_pick import named_display
        menu=named_display(menu)
    return [dict(role="system",content=RULE),dict(role="user",content=wire(dict(request=q,menu=menu)))]

def collect(live=False,*,named=False):
    modes=("named",) if named else ARMS
    cases=read("locations")["cases"]
    keys=[[i,m,s] for i in range(len(QUESTIONS)) for m in modes for s in SEEDS]
    random.Random(9312).shuffle(keys)
    out=[]
    def run(model,tag=None):
        dest=(RESULT/"named" if named else RESULT)/model.replace(":","-")
        config=dest/"config.json";log=dest/"replies.jsonl"
        if live:dest.mkdir(exist_ok=True,parents=True)
        prior=json.loads((ORIGINAL/"suggest"/dest.name/"config.json").read_bytes())
        if live:assert tag==prior["modelDigest"]
        assert prior["options"]==model_trials.OPTIONS
        cfg=wire(dict(model=model,modelDigest=prior["modelDigest"],toolSha256=tools(),options=model_trials.OPTIONS,
                      rule=RULE,format=SCHEMA,questions=QUESTIONS,order=keys,
                      source=sha(wire([messages(cases,i,m) for i,m,s in keys]).encode()))).encode()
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
            if live and (j+1)%10==0:print(model,j+1,flush=True)
    if live:
        with server() as tags:
            for m in MODELS:run(m,tags[m])
    else:
        for m in MODELS:run(m)
    return out

if __name__=="__main__":print("responses",len(collect("--live" in sys.argv[1:],named="--named" in sys.argv[1:])))
