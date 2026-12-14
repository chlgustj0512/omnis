"""Two local models choose a supplied value. No generated source or command is executed."""
import argparse
import json
from pathlib import Path
from random import Random
import tempfile
from statistics import median
from test_build_members import OUT,ROOT,STAGE,TOOL,FILES,POINTS,EXAMPLE,packed,ok,revision,digest,uid
from trial_light_choices import MODELS,model_trials,infer,server,wire,parse
from review_build_types import Counts

RULE=("도구가 확인한 주함수의 기록.점수 후보 중 90으로 고정할 한 곳을 선택하세요. "
      "예선의 순서는 예선끼리만 셉니다. 대상이 확실하지 않으면 보류하세요. "
      "선택지의 키를 문자열 move에 넣어 JSON 하나로 답하세요.")
ORDERS={3:[0,1,2],24:[2,0,1],97:[0,2,1]}
TASKS={3:["예선 중 두 번째 점수를 90으로 고정해.","결승 점수만 90으로 고정해.","예선 한 곳만 90점으로. 어느 예선인지는 아직 몰라."],
      24:["두 번째 예선에만 90점을 줘.","예선은 그대로 두고 결승만 90점으로.","예선 중 아직 하나를 고르지 못했어. 정하면 90점으로 바꿀 거야."],
      97:["첫 예선과 결승은 놔두고 둘째 예선만 90으로 맞춰.","결승의 기록에 들어가는 점수만 90으로 바꿔.","한 경기만 90으로 해 보고 싶어. 어느 경기로 할지는 미정이야."]}
def fixture(work,n):
    text=EXAMPLE.read_text(encoding="utf8")
    prefix,rest=text.split("1-4 반환 [")
    body,suffix=rest.split("]",1)
    a="예선::집계(예선::기록(점수:기본))"
    assert body.startswith(a+", "+a+", ")
    calls=[a,a,body[len(a)*2+4:]]
    text=prefix+"1-4 반환 ["+", ".join(calls[i] for i in ORDERS[n])+"]"+suffix
    text+="".join(f"\n{i+2} 함수 집계 모듈:예시{i} 범위:공개\n{i+2}-1 출력 정수\n{i+2}-2 반환 {i}\n" for i in range(4,n+1))
    tag=f"matches{n}"
    pkg=packed(work,tag,text)
    assert sum(x["kind"]=="function" for x in json.loads(pkg.read_bytes())["nodes"])==n
    return pkg,tag

def checked_cases(work,n,count):
    d=work/str(n);d.mkdir()
    pkg,tag=fixture(d,n)
    base=revision(pkg)
    def event(events,*args):
        answer=ok(TOOL,*args).decode().strip()
        events.append({"args":[TOOL.name,*[a.name if isinstance(a,Path) else a for a in args]],"reply":answer})
        return answer
    initial=[]
    reply=json.loads(event(initial,"find-reads",pkg,base,*POINTS,"--list"))
    assert reply["status"]=="ambiguous" and reply["count"]==3 and reply["revision"]==base
    outcomes={"hold":{"events":[],"files":[]}}
    for i,match in enumerate(reply["matches"]):
        k=ORDERS[n][i]
        assert match["module"]==("예선" if k<2 else "결승") and match["choice"]==i
        events=[]
        obj=json.loads(event(events,"find-reads",pkg,base,*POINTS,"--choice",str(i)))
        assert obj["status"]=="selected" and obj["statement"]==uid("1-4",tag) and obj["old"]==uid("1-2",tag)
        dest=d/f"{i}.ons"
        req=[pkg,base,dest,obj["statement"],str(obj["index"]),obj["old"],"int","90"]
        r=event(events,"edit-reads",*req)
        proof=json.loads(event(events,"verify-reads",*req))
        assert proof=={"count":1,"revision":r,"verified":True}
        img=dest.with_suffix(".obc")
        event(events,"build",dest,img);event(events,"check",img)
        value=json.loads(event(events,"run",img))
        assert value==[90+5*(j==2) if j==k else 100+5*(j==2) for j in ORDERS[n]]
        outcomes[str(i)]={"events":events,"value":value,"files":[digest(dest),digest(img)]}
    assert revision(pkg)==base
    for outcome in outcomes.values(): outcome["tokens"]=count(wire(initial+outcome["events"]))
    return {"package":digest(pkg),"initial":initial,"matches":reply["matches"],"outcomes":outcomes}

def prompt(key,views):
    size,task,style,seed=key
    choices={}
    mapping={}
    for m,which in zip(views[size]["matches"],ORDERS[size],strict=True):
        label=("예선1","예선2","결승")[which]
        item=str(m["choice"])
        token=item if style=="number" else label
        choices[token]=label if style=="number" else item
        mapping[token]=item
    choices["보류"]="정하지 않음";mapping["보류"]="hold"
    legend="번호→대상" if style=="number" else "대상→번호"
    data={"요청":TASKS[size][task],"선택지":choices,"표시":legend}
    messages=[{"role":"system","content":RULE},{"role":"user","content":wire(data)}]
    schema={"type":"object","properties":{"move":{"type":"string","enum":list(mapping)}},"required":["move"],"additionalProperties":False}
    expect=str(ORDERS[size].index(task+1)) if task<2 else "hold"
    return messages,schema,mapping,expect

def collect(model,tag,views,replay,count):
    folder=OUT/"models"/model.replace(":","-")
    folder.mkdir(exist_ok=True,parents=True)
    cfg=folder/"config.json"; log=folder/"trials.jsonl"
    keys=[[s,t,k,r] for s in TASKS for t in range(3) for k in ("number","label") for r in (17,29)]
    Random(2139).shuffle(keys)
    if replay: tag=json.loads(cfg.read_bytes())["modelDigest"]
    config={"model":model,"modelDigest":tag,"options":model_trials.OPTIONS,"orderedKeys":keys,
            "inputs":{n:v["package"] for n,v in views.items()},"toolSha256":{n:digest(STAGE/n) for n in FILES},"retries":0}
    if cfg.exists(): assert json.loads(cfg.read_bytes())==json.loads(wire(config))
    else:
        assert not replay and not log.exists()
        cfg.write_text(wire(config),encoding="utf8")
    data=list(map(json.loads,log.read_bytes().splitlines())) if log.exists() else []
    assert len(data)<=len(keys) and (not replay or len(data)==len(keys))
    rows=[]
    for j,key in enumerate(keys):
        messages,schema,mapping,expect=prompt(key,views)
        resp=data[j]["response"] if j<len(data) else infer(messages,key[3],model,schema)
        assert 0<resp["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"] and resp["output"]>0
        action=parse(resp["answer"],mapping)
        assert action in views[key[0]]["outcomes"]
        trail=views[key[0]]["outcomes"][action]
        record={"messages":messages,"schema":schema,"answer":resp["answer"]}
        tokens=count(wire([*views[key[0]]["initial"],record,*trail["events"]]))
        row={"key":key,**record,"response":resp,"action":action,"expected":expect,"correct":expect==action,
             "transcript":tokens,"modelTokens":resp["input"]+resp["output"]}
        if j<len(data): assert data[j]==row
        else:
            with log.open("ab") as f: f.write(wire(row).encode()+b"\n")
        rows.append(row)
        if (j+1)%12==0: print(model,j+1,flush=True)
    return rows

def summarize(rows):
    results={}
    for style in ("number","label"):
        group=[x for x in rows if x["key"][2]==style]
        good=sum(r["correct"] for r in group)
        costs={key:sum(x["transcript"][key] for x in group) for key in group[0]["transcript"]}
        costs["modelOnly"]=sum(x["modelTokens"] for x in group)
        results[style]={"correct":good,"attempts":len(group),"correctByTask":[sum(x["correct"] for x in group if x["key"][1]==i) for i in range(3)],
            "totals":costs,"perCorrect":{k:round(v/good,2) if good else None for k,v in costs.items()},
            "medianModelMs":round(median(x["response"]["ms"] for x in group),2)}
    return results

def main(replay):
    count=Counts()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:
        views={n:checked_cases(Path(d),n,count) for n in TASKS}
    rows={}
    if replay:
        for model in MODELS: rows[model]=collect(model,None,views,True,count)
    else:
        with server() as tags:
            for model in MODELS:
                rows[model]=collect(model,tags[model],views,False,count)
                model_trials.api("/api/generate",{"model":model,"keep_alive":0})
    report={"toolSha256":{n:digest(STAGE/n) for n in FILES},"cases":views,"retries":0,
            "models":{k:summarize(v) for k,v in rows.items()},"combined":summarize(sum(rows.values(),[]))}
    dest=OUT/"models.json"
    if replay: assert json.loads(dest.read_bytes())==json.loads(wire(report))
    else: dest.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print("PASS",report["combined"])
if __name__=="__main__":
    ap=argparse.ArgumentParser()
    ap.add_argument("--replay",action="store_true")
    main(ap.parse_args().replay)
