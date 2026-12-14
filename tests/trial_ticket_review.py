"""Local, read-only, paired site questions on frozen generated fixtures. Replay by default."""
import argparse,random
from statistics import median
from test_build_flowcheck import (ROOT,OUT,read,save,tools,wire,json,digest)
from review_build_paths import Counts
from review_field_model import MODELS,server,infer,model_trials
from trial_task_audit import SCHEMA,VETO,answer
from ticket_review import as_table,index_rows,expand,lookup,METRICS
NAMES=("발급","읽기횟수","읽은표","안읽은오류","담당미확인")
METRIC_RULE=("선택한 작업 시작 위치에서 어떤 건수를 원하는지 move에 항목 이름만 쓰세요. 합계는 도구가 확인합니다. "
             "발급=발급된 작업표 수, 읽기횟수=중복 포함 읽은 횟수, 읽은표=한 번 이상 읽은 서로 다른 작업표 수, "
             "안읽은오류=아무도 결과를 안 읽은 비정상 종료, 담당미확인=소속 구역에서 확인하지 않은 비정상 종료. 불명확하면 보류.")
METRIC_SCHEMA={"type":"object","properties":{"move":{"type":"string","enum":[*NAMES,"보류"]}},
               "required":["move"],"additionalProperties":False}

CASES=[
    ("batch3","1-3-1","발급된 작업표 수", "admitted",3),
    ("batch24","12-4","아무도 결과를 안 읽은 비정상 종료 건수","unreadErrors",1),
    ("batch97","89-3-1","한 번 이상 읽힌 서로 다른 표 수","readTickets",97),
    ("screen","2-2","구역에서 미확인인 비정상 종료 건수","unsettled",0),
    ("foreignFalse","4-2","소속 구역에서 확인하지 않은 비정상 종료 건수","unsettled",1),
    ("root","1-3","실제로 발급된 표 수","admitted",0),
    ("nested","2-2","기다려서 결과를 읽은 횟수","reads",0),
    ("two-pcs","3-2","같은 표의 중복을 포함한 읽기 횟수","reads",2),
]
RULE=("이번 실행 기록에서 요청한 작업 시작 위치의 건수만 move에 십진수 문자열로 쓰세요. "
      "시작 위치는 site.start 또는 색인의 unit,path,pc입니다. 표는 columns 순서로 읽으세요. "
      "status는 실행 전 예상입니다. 실제 집계는 admitted 발급 수, reads 읽은 횟수, readTickets 읽힌 표 수, "
      "unreadErrors 아무도 안 읽은 비정상 종료, unsettled 소속 구역 미확인 비정상 종료입니다.")
STYLES=("sites","table","index")
def one(view,key,model,prev,count):
    i,style,seed=key
    tag,path,request,field,want=CASES[i];doc=view[tag]["view"]
    rows=doc["ticketSites"]
    row,=[r for r in rows if r["site"]["start"]["path"]==path and r["site"]["start"]["unit"]==0]
    assert row[field]==want and expand(as_table(rows))==rows
    where={k:row["site"]["start"][k] for k in ("unit","path","pc")}
    index=index_rows(rows)
    decoded,=[v for a in index["rows"] if (v:=dict(zip(index["columns"],a,strict=True)))["path"]==path and v["unit"]==0]
    assert decoded[field]==want
    metric=style=="metric"
    rule,schema=(METRIC_RULE,METRIC_SCHEMA) if metric else (RULE,SCHEMA)
    payload={"위치":where,"요청":request}
    if not metric:payload["기록"]={"sites":rows,"table":as_table(rows),"index":index}[style]
    messages=[dict(role="system",content=rule),dict(role="user",content=wire(payload))]
    trace=[dict(open=doc["captureSha256"],artifact=doc["artifactSha256"],view=style,reply="ready")]
    attempts=[]
    for attempt in range(2):
        reply=prev["attempts"][attempt] if prev else infer(messages,seed+attempt,model,schema)
        assert 0<reply["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
        choice=answer(reply["answer"])
        success=choice==(NAMES[METRICS.index(field)] if metric else str(want))
        trace.append(dict(request=dict(model=model,options={**model_trials.OPTIONS,"seed":seed+attempt},
                          messages=list(messages),format=schema,stream=False,keep_alive="5m"),answer=reply["answer"]))
        if metric:
            # The oracle simulates independent scope confirmation, never the model itself.
            trace.append(dict(requested=choice,scopeConfirmed=success))
            if success:
                numeric=lookup(rows,where,confirmed=field)
                assert numeric["count"]==want
                trace.append(numeric)
        trace.append(dict(accepted=success));attempts.append(reply)
        if success:break
        messages.extend([dict(role="assistant",content=reply["answer"]),dict(role="user",content=VETO)])
    trace.append({"count":want} if success else {"result":"unresolved"})
    return dict(model=model,key=key,attempts=attempts,correct=success,first=success and len(attempts)==1,
                tokens=count(wire(trace)),reported=sum(x["input"]+x["output"] for x in attempts),
                ms=round(sum(x["ms"] for x in attempts),2))

def group(rows):
    n=sum(r["correct"] for r in rows)
    def rate(t):return dict(total=t,perSuccess=round(t/n,2) if n else None)
    a=dict(tasks=len(rows),first=sum(r["first"] for r in rows),correct=n,retries=sum(len(r["attempts"])-1 for r in rows),
           medianMs=round(median(r["ms"] for r in rows),2),
           allEvents={e:rate(sum(r["tokens"][e] for r in rows)) for e in rows[0]["tokens"]})
    if len({r["model"] for r in rows})==1:a["reported"]=rate(sum(r["reported"] for r in rows))
    return a

def trial(live=False,*,metric=False):
    styles=("metric",) if metric else STYLES
    count=Counts();views=read("joins");allrows=[]
    assert tools()==views["toolSha256"]
    keys=[[i,s,seed] for i in range(len(CASES)) for s in styles for seed in (17,29)]
    random.Random(59103).shuffle(keys)
    def collect(model,tag=None):
        folder=OUT/("model-queries" if metric else "models")/model.replace(":","-");folder.mkdir(exist_ok=True,parents=True)
        cfg=folder/"config.json";log=folder/"trials.jsonl"
        if not live:tag=json.loads(cfg.read_bytes())["modelDigest"]
        assert tag and tag==json.loads((ROOT/"output/build-duty-0.23/models"/folder.name/"config.json").read_bytes())["modelDigest"]
        settings=dict(model=model,modelDigest=tag,toolSha256=tools(),tasks=CASES,options=model_trials.OPTIONS,order=keys,
                      schema=METRIC_SCHEMA if metric else SCHEMA,rule=METRIC_RULE if metric else RULE,feedback=VETO,source=digest(OUT/"joins.json"))
        if cfg.exists():assert cfg.read_bytes()==wire(settings).encode()
        else:
            assert live and not log.exists()
            cfg.write_bytes(wire(settings).encode())
        saved=list(map(json.loads,log.read_bytes().splitlines())) if log.exists() else []
        assert len(saved)<=len(keys) and (live or len(saved)==len(keys))
        for i,k in enumerate(keys):
            prev=saved[i] if i<len(saved) else None
            r=one(views["cases"],k,model,prev,count)
            if prev:assert r==prev
            else:
                with log.open("ab") as f:f.write(wire(r).encode()+b"\n")
            allrows.append(r)
            if live and not (i+1)%12:print(model,i+1,flush=True)
    if live:
        with server() as tags:
            for model in MODELS:collect(model,tags[model])
    else:
        for model in MODELS:collect(model)
    def groups(m=None):
        return {s:group([r for r in allrows if r["key"][1]==s and (not m or r["model"]==m)]) for s in styles}
    return dict(toolSha256=tools(),source=digest(OUT/"joins.json"),calls=sum(len(r["attempts"]) for r in allrows),
                tasks=len(allrows),combined=groups(),byModel={m:groups(m) for m in MODELS},rows=allrows)
if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--live",action="store_true")
    parser.add_argument("--metric",action="store_true");args=parser.parse_args()
    result=trial(args.live,metric=args.metric);save("queries" if args.metric else "trials",result)
    print("PASS",result["calls"],result["combined"])
