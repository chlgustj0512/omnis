"""Paired local selection tasks. Pre-validate both routes for each legal
choice; a model never provides executable text, a path or a program argument."""
import argparse
import json
from pathlib import Path
from random import Random
import tempfile
from test_build_fills import OUT,ROOT,STAGE,TOOL,FILES,QTY,EXAMPLE,packed,ok,revision,digest,change
from trial_light_choices import MODELS,model_trials,infer,server,wire,parse
from trial_member_choices import summarize
from review_build_types import Counts

TASKS={3:["복사해서 만든 주문만 6개로 고정해.","일반 주문의 수량만 6개로 해 줘.","주문 하나를 6개로 하고 싶은데 어느 것인지는 미정이야."],
       24:["사본의 수량만 6으로 고정해.","원본과 사본은 그대로 두고 일반만 6개로.","처음부터 만든 두 주문 중 하나만 6개로. 어떤 것인지는 아직 못 정했어."],
       97:["원본은 그대로 두고 복사한 주문의 수량만 6으로 해 줘.","할인을 안 받는 일반 주문만 6개로 맞춰.","어느 주문의 수량을 6으로 할지 결정하지 못했어."]}

def checked_cases(work,n,count):
    cases=[(0,1,2),(2,0,1),(0,2,1)]
    order=cases[list(TASKS).index(n)]
    d=work/str(n);d.mkdir()
    lines=EXAMPLE.read_text(encoding="utf8").splitlines()
    rows=[s.partition(" ")[2] for s in lines[5:8]]
    lines[5:8]=[f"1-{i+5} {rows[j]}" for i,j in enumerate(order)]
    body="\n".join(lines)+"\n"
    body+="".join(f"\n{i} 함수 예제{i}\n{i}-1 출력 정수\n{i}-2 반환 {i}\n" for i in range(5,n+2))
    pkg=packed(d,"orders"+str(n),body)
    assert sum(x["kind"]=="function" for x in json.loads(pkg.read_bytes())["nodes"])==n
    base=revision(pkg);snapshot=digest(pkg)
    def event(events,*args):
        answer=ok(TOOL,*args).decode().strip()
        events.append({"args":[TOOL.name,*[a.name if isinstance(a,Path) else a for a in args]],"reply":answer})
        return answer
    initial=[]
    info=json.loads(event(initial,"find-reads",pkg,base,*QTY,"--list"))
    assert info["revision"]==base and info["status"]=="ambiguous" and info["count"]==3
    expected={"원본":[5500,3500,2000,6500],"사본":[1500,5500,2000,8500],"일반":[1500,3500,6000,6500]}
    outcomes={"hold":{"number":{"events":[]},"label":{"events":[]}}}
    for i,m in enumerate(info["matches"]):
        name=m["into"]
        assert m["choice"]==i and name==list(expected)[order[i]]
        results={}
        for style in ("number","label"):
            folder=d/(str(i)+style);folder.mkdir()
            dest=folder/"edit.ons";img=folder/"edit.obc"
            events=[]
            if style=="number":
                q=json.loads(event(events,"find-reads",pkg,base,*QTY,"--choice",str(i)))
                assert q["status"]=="selected" and q["count"]==3 and q["from"]==m["from"] and q["revision"]==base
                op="reads";args=[q["statement"],str(q["index"]),q["old"],"int","6"]
            else:
                op="members";args=[*QTY,m["from"],"int","6","--into",name]
            req=[pkg,base,dest,*args]
            fresh=event(events,"edit-"+op,*req)
            assert json.loads(event(events,"verify-"+op,*req))==dict(verified=True,count=1,revision=fresh)
            event(events,"build",dest,img);event(events,"check",img)
            value=json.loads(event(events,"run",img))
            assert expected[name]==value
            results[style]={"events":events,"value":value,"files":[digest(dest),digest(img)]}
        assert results["number"]["files"]==results["label"]["files"]
        outcomes[name]=results
    assert digest(pkg)==snapshot
    return {"package":snapshot,"initial":initial,"matches":info["matches"],"outcomes":outcomes}

def prompt(key,views):
    n,index,style,seed=key
    candidates=views[n]["matches"]
    legend="번호" if style=="number" else "이름"
    rule=("주문 수량을 6개로 고정할 한 곳을 고르세요. 대상이 미정이거나 어느 주문인지 확실하지 않으면 보류하세요. "
          f"move에는 대상의 {legend} 또는 보류를 문자열로 넣어 JSON 하나로 답하세요.")
    choices=[{"번호":str(r["choice"]),"이름":r["into"],"방식":"복사" if r["form"]=="copy" else "생성","현재 연결":r["from"]} for r in candidates]
    mapping={row[legend]:row["이름"] for row in choices}
    mapping["보류"]="hold"
    messages=[{"role":"system","content":rule},{"role":"user","content":wire({"요청":TASKS[n][index],"후보":choices})}]
    schema={"type":"object","properties":{"move":{"type":"string","enum":list(mapping)}},"required":["move"],"additionalProperties":False}
    return messages,schema,mapping,["사본","일반","hold"][index]

def collect(model,tag,views,replay,count):
    folder=OUT/"models"/model.replace(":","-")
    folder.mkdir(exist_ok=True,parents=True)
    cfg=folder/"config.json"; log=folder/"trials.jsonl"
    keys=[[s,t,k,r] for s in TASKS for t in range(3) for k in ("number","label") for r in (17,29)]
    Random(9154).shuffle(keys)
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
        trail=views[key[0]]["outcomes"][action][key[2]]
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
