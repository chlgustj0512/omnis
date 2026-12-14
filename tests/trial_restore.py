"""New local questions. The score key is pinned, never sent in a model request."""
import undo_release as rel
rel.setup()
from trial_arguments import (MODELS,SEEDS,model_trials,server,infer,json,random,wire,sha,sys,
                            read,OUT,RULE,SCHEMA)
from test_build_routes import digest,Path
from restore_selection import RestoreSelection
RESULT=OUT/"selection"
GOLD_FILE=Path(__file__).with_name("restore_expected.py")
ARMS=("digits","marks")
QUESTIONS=[
 ("list3","왼쪽에서 첫 번째 호출의 a 하나를 복구해."),
 ("list3","a가 바뀐 곳 두 군데를 모두 예전 값으로 바꿔 줘."),
 ("list3","지금 a가 10인 곳만 찾아 취소해."),
 ("list24","a가 지금 10으로 설정된 한 곳의 변경을 취소해 줘."),
 ("list24","마지막 호출은 유지하고 앞의 두 호출에서 a만 복구해."),
 ("list24","수정하기 전 a가 3이었던 위치들 중 딱 한 곳만 취소해."),
 ("list97","왼쪽부터 두 번째와 네 번째의 a만 이전 값으로 돌려."),
 ("list97","네 호출 중 a를 8로 바꾼 한 곳만 원래대로 해 줘."),
 ("list97","a를 9로 설정한 곳 두 군데를 골라 복구해 줘."),
 ("orders","오른쪽 주문은 상품만 원래 우유로 돌려 줘."),
 ("orders","상품은 차로 유지하고 오른쪽 주문의 수량과 포장 변경은 취소해."),
 ("orders","왼쪽 주문 수량이 바뀌었으니 그 변경만 취소해 줘.")]
MARK_RULE=("검토표에서 요청대로 취소할 변경 번호를 골라. 각 번호는 표의 번호 열 기준이야. "
           "각 번호마다 되돌릴 항목은 true, 유지할 항목은 false를 적어. "
           "대상 전체가 정확하게 정해지지 않으면 모두 false야. 요청한 수와 일치해야 하고 항목이 없거나 애매해도 모두 false야.")
def view(tag):
    panel=read("restore")["cases"][tag]["panel"]
    return RestoreSelection(wire(panel["menu"]),panel["key"])

def request(i,arm,model,seed):
    assert arm in ARMS
    tag,q=QUESTIONS[i];v=view(tag)
    return dict(model=model,options={**model_trials.OPTIONS,"seed":seed},
        format=SCHEMA if arm=="digits" else v.schema(),
        messages=[dict(role="system",content=RULE if arm=="digits" else MARK_RULE),
                  dict(role="user",content=wire(dict(menu=v.panel(),request=q)))],
        stream=False,keep_alive="5m")

def collect(live=False):
    assert len(set(QUESTIONS))==12
    keys=[[i,a,s] for i in range(len(QUESTIONS)) for a in ARMS for s in SEEDS]
    random.Random(303194).shuffle(keys)
    out=[]
    def run(model,tag=None):
        dest=RESULT/model.replace(":","-")
        if live:dest.mkdir(exist_ok=True,parents=True)
        config=dest/"request.jsonl";log=dest/"replies.jsonl"
        old=json.loads((rel.LAST/"choice"/dest.name/"request.jsonl").read_bytes())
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
