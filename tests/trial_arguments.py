"""Only local synthetic menus and questions. Replies are untrusted proposals."""
import args_release as rel
rel.setup()
from trial_slot_local import MODELS,SEEDS,model_trials,server,infer,json,random,wire,sha,sys
from test_build_routes import read,OUT
from argument_history import BatchView
RESULT=OUT/"choice"
ARMS=("named","columns")
QUESTIONS=[
 ("list3","오른쪽 끝 호출에서 a를 바꾼 것만 되돌려 줘."),
 ("list3","a를 8과 9로 바꾼 두 변경을 모두 되돌려."),
 ("list3","기존 값이 3인 a 하나만 원상복구해 줘."),
 ("list24","가운데 호출의 a만 예전 값으로 돌려줘."),
 ("list24","양쪽 끝에서 a를 고친 두 건만 취소해."),
 ("list24","a에 11을 넣은 변경을 되돌릴래."),
 ("list97","9와 10으로 바꾼 입력 둘만 원래대로 해."),
 ("list97","왼쪽에서 첫째와 맨 마지막 호출의 변경만 되돌려."),
 ("list97","a를 8로 바꾼 변경 중에서 두 건을 취소해 줘."),
 ("orders","오른쪽 주문의 수량 변경만 취소해 줘."),
 ("orders","차로 바꾼 것과 포장을 추가한 것만 원래대로 돌려 줘."),
 ("orders","왼쪽 주문에 포장을 추가한 변경만 취소해 줘.")]
RULE=("검토표에서 요청대로 취소할 변경 번호를 골라. 각 번호는 표의 번호 열 기준이야. "
      "pick에 해당 번호들을 오름차순으로 붙인 문자열을 적어. 예를 들어 1번과 2번이면 12야. "
      "대상 전체가 정확하게 정해지지 않으면 0을 써. 요청한 수와 일치해야 하고 항목이 없거나 애매해도 0이야.")
SCHEMA={"type":"object","properties":{"pick":{"type":"string","enum":["0","1","2","3","4","12","13","14","23","24","34","123","124","134","234","1234"]}},"required":["pick"],"additionalProperties":False}
def view(tag):
    raw=wire(read("argument-cost")["cases"][tag]["batch"]["trace"])
    return BatchView(raw,sha(raw.encode()))

EXAMPLE="예를 들어 1번과 2번이면 12야. "
def request(i,arm,model,seed,*,omit=False):
    assert arm in ARMS
    tag,q=QUESTIONS[i]
    return dict(model=model,options={**model_trials.OPTIONS,"seed":seed},format=SCHEMA,
        messages=[dict(role="system",content=RULE.replace(EXAMPLE,"") if omit else RULE),
                  dict(role="user",content=wire(dict(menu=view(tag).panel(arm=="columns"),request=q)))],
        stream=False,keep_alive="5m")

def collect(live=False,*,omit=False):
    assert len(set(QUESTIONS))==12
    keys=[[i,a,s] for i in range(len(QUESTIONS)) for a in ARMS for s in SEEDS]
    random.Random(641752).shuffle(keys)
    out=[]
    def run(model,tag=None):
        dest=(OUT/"choice-clean" if omit else RESULT)/model.replace(":","-")
        if live:dest.mkdir(exist_ok=True,parents=True)
        config=dest/"request.jsonl";log=dest/"replies.jsonl"
        old=json.loads((rel.LAST/"paired"/dest.name/"request.jsonl").read_bytes())
        if live:assert tag==old["modelDigest"]
        prompts=[request(i,a,model,s,omit=omit) for i,a,s in keys]
        cfg=wire(dict(model=model,modelDigest=old["modelDigest"],questions=QUESTIONS,order=keys,
                      requests=sha(wire(prompts).encode()),source=sha(wire({k:v["batch"]["trace"] for k,v in read("argument-cost")["cases"].items()}).encode()))).encode()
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
if __name__=="__main__":print("responses",len(collect("--live" in sys.argv[1:],omit="--omit" in sys.argv[1:])))
