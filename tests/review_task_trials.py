"""Replay raw local model replies. Derive per-success costs including unsuccessful attempts."""
from statistics import median
from trial_task_audit import run,prepare,TASKS,STYLES,MODELS,wire,tools,model_trials,SCHEMA,save
from review_build_paths import Counts

def record(model,row,data,count):
    i,style,_=row["key"]
    name,question,_,expected=TASKS[i]
    case=data[name]
    # A snapshot already exists on disk. Charge the local view and the model request
    # separately. A retry sends the conversation again, but does not re-open the file.
    transcript=[{"open":case["stamp"],"artifact":case["image"],"style":style,
                 "reply":case.get(style,"ready")}]
    calls=[]
    for a in row["attempts"]:
        call=dict(request=dict(model=model,options={**model_trials.OPTIONS,"seed":a["seed"]},
                       format=SCHEMA,messages=a["messages"],stream=False,keep_alive="5m"),answer=a["reply"]["answer"])
        calls.append(call);transcript.append(call)
        if a["query"]:transcript.append(a["query"])
        transcript.append({"accepted":a["ok"]})
    transcript.append({"count":expected} if row["ok"] else {"result":"unresolved"})
    replies=[v["reply"] for v in row["attempts"]]
    return dict(model=model,key=row["key"],case=name,first=row["attempts"][0]["ok"],correct=row["ok"],calls=len(calls),
                ms=round(sum(r["ms"] for r in replies),2),actual=sum(r["input"]+r["output"] for r in replies),
                modelWire=count(wire(calls)),allEvents=count(wire(transcript)))

def group(rows):
    good=sum(v["correct"] for v in rows)
    def cost(total):
        return {"total":total,"perSuccess":round(total/good,2) if good else None}
    ret=dict(tasks=len(rows),first=sum(v["first"] for v in rows),correct=good,
             retries=sum(v["calls"]-1 for v in rows),unresolved=len(rows)-good,
             modelMs=round(sum(v["ms"] for v in rows),2),medianMs=round(median(v["ms"] for v in rows),2))
    if len({r["model"] for r in rows})==1:ret["reported"]=cost(sum(v["actual"] for v in rows))
    for k in ("allEvents","modelWire"):
        ret[k]={enc:cost(sum(v[k][enc] for v in rows)) for enc in rows[0][k]}
    return ret

def groups(rows):
    return {s:group([v for v in rows if v["key"][1]==s]) for s in STYLES}

def cross_sizes(raw,data):
    # Query selection sees no run name or rows. Validate complete incoming messages
    # for every attempt before replaying a recorded choice at another size.
    from trial_task_audit import RULE,ROUTE,VETO,KINDS,answer
    result={}
    for i in range(3):
        name,question,kind,want=TASKS[i]
        assert kind==0 and want==1
        answers=[r for rows in raw.values() for r in rows if r["key"][:2]==[i,"query"]]
        assert len(answers)==4
        tests={}
        for size in (3,24,97):
            dest=data["batch"+str(size)]
            assert dest["counts"][kind]==want
            decisions=[]
            for r in answers:
                messages=[dict(role="system",content=RULE+ROUTE),dict(role="user",content=wire({"요청":question}))]
                for a in r["attempts"]:
                    assert a["messages"]==messages
                    move=answer(a["reply"]["answer"])
                    selected=int(move) if move in ("0","1","2","3") else None
                    ok=selected==kind and dest["counts"][selected]==want
                    assert ok==a["ok"]
                    messages.extend([dict(role="assistant",content=a["reply"]["answer"]),dict(role="user",content=VETO)])
                decisions.append(dict(selected=KINDS[selected] if selected is not None else None,correct=ok))
            tests[str(size)]={"replayed":decisions,"correct":sum(d["correct"] for d in decisions)}
        result[name]=dict(question=question,targets=tests)
    return result

def review(count):
    raw=run();data=prepare()
    rows=[record(model,r,data,count) for model in MODELS for r in raw[model]]
    return dict(toolSha256=tools(),cases=len(TASKS),calls=sum(v["calls"] for v in rows),measurements=rows,
                queryReplay=cross_sizes(raw,data),
                byModel={m:groups([r for r in rows if r["model"]==m]) for m in MODELS},combined=groups(rows),
                batch={k:groups([r for r in rows if r["case"]==k]) for k in ("batch3","batch24","batch97")})

if __name__=="__main__":
    data=review(Counts());save("trials",data)
    for k,v in data["combined"].items():
        print(k,v["first"],v["correct"],v["retries"],v["allEvents"]["o200k_base"])
