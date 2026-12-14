"""Local choices with equally scoped sets and a separate trusted reviewer."""
import argparse
import json
from review_build_collections import OUT,STAGE,FILES,digest,Counts,LABELS,wire
from trial_history_choices import MODELS,collect_tasks,summarize,server,model_trials,menu,_rows

STYLES=("function","uses")
TASKS=[f"{name} 주문 준비 시간만 25분으로 바꿔 줘." for name in LABELS]+[
    "어떤 종류의 주문인지는 아직 정하지 않았어. 하나만 25분으로 바꿔 줘."]

def prompt(key,case):
    n,index,style,seed=key
    item=case["1"][style]
    payload={"요청":TASKS[index]}
    info=json.loads(item["events"][0]["reply"])
    if style=="uses":
        labels=[row["uses"][0]["into"] for row in info["matches"]]
        assert labels==list(item["options"])
        payload["준비 시간을 받는 주문 이름"]=labels
        choices={name:str(LABELS.index(name)) for name in labels}
        action="받는 주문 이름"
    else:
        payload["함수"]=item["events"][1]["reply"]
        payload["후보"]=menu(_rows(info,case["revision"],"분"))
        choices={str(j):str(p) for j,p in enumerate(case["order"])}
        action="후보 번호"
    choices["보류"]="hold"
    rule=(f"주문 준비 시간을 바꿀 곳 하나를 골라 {action}으로 답하세요. "
          "대상이 모호하면 보류하세요. 문자열 move 하나만 JSON으로 답하세요.")
    messages=[{"role":"system","content":rule},{"role":"user","content":wire(payload)}]
    schema={"type":"object","properties":{"move":{"type":"string","enum":list(choices)}},"required":["move"],"additionalProperties":False}
    return messages,schema,choices,str(index) if index<3 else "hold"

def trial(replay):
    proof=json.loads((OUT/"cost.json").read_bytes())
    assert proof["toolSha256"]=={n:digest(STAGE/n) for n in FILES}
    count=Counts();rows={}
    def collect(m,tag):
        return collect_tasks(m,tag,proof,count,replay,OUT,STYLES,TASKS,prompt)
    if replay:
        for m in MODELS: rows[m]=collect(m,None)
    else:
        with server() as tags:
            for m in MODELS:
                rows[m]=collect(m,tags[m])
                model_trials.api("/api/generate",{"model":m,"keep_alive":0})
    report={"toolSha256":proof["toolSha256"],"retries":0,"models":{k:summarize(v) for k,v in rows.items()},
            "combined":summarize(sum(rows.values(),[]))}
    dest=OUT/"models.json"
    if replay: assert report==json.loads(dest.read_bytes())
    else: dest.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",report["combined"])
    return report
if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--replay",action="store_true")
    trial(parser.parse_args().replay)
