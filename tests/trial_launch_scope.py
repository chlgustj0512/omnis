"""Paired with the #29 scope trial. User scope is an EXTRA, simulated UI input.
Never call a model on an unsupported request. No network outside loopback.
"""
import isolation_release as rel
if __name__=="__main__":rel.setup()
from trial_launch_edit import (QUESTIONS,EXTRA,MODELS,server,infer,model_trials,VETO,
                               Counts,tools,digest,wire,sha,TOOL)
from launch_scope import preflight,prepare,RULE,SCHEMA
import argparse,json
from isolation_release import OUT,LAST
from test_build_routes import read,save

TASKS=QUESTIONS+EXTRA
# Supplied by a person in use. No code derives this from the model answer.
SCOPES=["문장 전체"]*9+["특정 회차","미정","특정 회차"]+["문장 전체"]*3+["미정","특정 회차","특정 회차"]
PANEL="범위 선택 [문장 전체, 특정 회차, 미정]. 문장 전체는 그 위치가 실행될 때마다 적용합니다."
def one(cases,key,model,count,prior=None,direct=False):
    i,style,seed=key
    n,question,want=TASKS[i];info=cases[str(n)]
    scope=SCOPES[i];hold=want=="보류"
    trace=[dict(prompt=PANEL,scope=scope)]
    attempts=[];verified=None
    reason=preflight(scope)
    if reason!="검토":
        assert hold
        trace.append(dict(hold=reason))
        ok=True
    else:
        assert not hold
        path=OUT/"launches"/f"send{n}.ons"
        selected=want if direct else None
        session=prepare(TOOL,path,path.with_suffix(".jsonl").read_bytes(),scope=scope,selected=selected,new=4,**info["context"])
        assert session.view.snapshot==info["snapshot"]
        trace.append(dict(open=info["context"],snapshot=session.view.snapshot,selected=selected,new=4))
        messages=[dict(role="system",content=RULE),dict(role="user",content=wire({"요청":question}))]
        if direct:
            trace.append(dict(choices=[["읽음",r.seen,r.issued,r.label] for r in session.view.rows]))
            choice=session.propose();ok=True
        else:
            for j in range(2):
                reply=prior["attempts"][j] if prior else infer(messages,seed+j,model,SCHEMA)
                assert 0<reply["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
                attempts.append(reply)
                trace.append(dict(request=dict(model=model,options={**model_trials.OPTIONS,"seed":seed+j},format=SCHEMA,
                            messages=list(messages),stream=False,keep_alive="5m"),answer=reply["answer"]))
                choice=session.propose(reply["answer"])
                # Match #29's independent teacher veto. No label hint during retry.
                ok=choice is not None and choice.label==want
                trace.append(dict(accepted=ok))
                if ok:break
                messages.extend([dict(role="assistant",content=reply["answer"]),dict(role="user",content=VETO)])
        if ok:
            correct=info["edits"][want]
            args=dict(snapshot=info["snapshot"],statement=correct["statement"],label=want,scope=scope,new=4)
            verified=sha(session.confirm(choice,**args))
            assert verified==correct["candidate"]
            trace.append(dict(approval=args,candidate=verified,verified=True))
        else:trace.append(dict(result="unresolved"))
    return dict(model=model,key=key,hold=hold,scope=scope,correct=ok,candidate=verified,attempts=attempts,
                first=ok and len(attempts)<2,reported=sum(a["input"]+a["output"] for a in attempts),
                ms=round(sum(a["ms"] for a in attempts),2),tokens=count(wire(trace)))

def summarize(rows):
    def stats(items):
        won=sum(r["correct"] for r in items)
        calls=sum(len(r["attempts"]) for r in items)
        return dict(tasks=len(items),correct=won,first=sum(r["first"] for r in items),calls=calls,
                    retries=sum(max(0,len(r["attempts"])-1) for r in items),modelMs=round(sum(r["ms"] for r in items),2),
                    reported=sum(r["reported"] for r in items),
                    total={k:sum(r["tokens"][k] for r in items) for k in items[0]["tokens"]},
                    perSuccess={k:round(sum(r["tokens"][k] for r in items)/won,2) if won else None for k in items[0]["tokens"]})
    result={}
    for k,items in (("all",rows),("edits",[r for r in rows if not r["hold"]]),("holds",[r for r in rows if r["hold"]])):
        result[k]=stats(items)
    # Charge even the cost of the holds against successful edits alone.
    result["perEdit"]={k:round(t/result["edits"]["correct"],2) if result["edits"]["correct"] else None
                       for k,t in result["all"]["total"].items()}
    return result

def trial(live=False):
    data=read("launch");old=rel.prior("scoped")
    assert data["cases"]==rel.prior("launch")["cases"] and data["toolSha256"]==tools()
    count=Counts();rows=[]
    def collect(model,tag=None):
        folder=OUT/"advice"/model.replace(":","-")
        folder.mkdir(exist_ok=True,parents=True)
        base=json.loads((LAST/"scope-models"/folder.name/"config.json").read_bytes())
        assert tag==base["modelDigest"] if live else tag is None
        assert base["options"]==model_trials.OPTIONS and base["tasks"]==json.loads(wire(TASKS))
        keys=base["order"];cfg=folder/"config.json";log=folder/"trials.jsonl"
        settings=dict(model=model,modelDigest=base["modelDigest"],options=base["options"],order=keys,
                      tasks=TASKS,scopes=SCOPES,question=PANEL,schema=SCHEMA,rule=RULE,feedback=VETO,
                      source=digest(OUT/"launch.json"),toolSha256=tools())
        if cfg.exists():assert cfg.read_bytes()==wire(settings).encode()
        else:
            assert live and not log.exists()
            cfg.write_bytes(wire(settings).encode())
        recorded=list(map(json.loads,log.read_bytes().splitlines())) if log.exists() else []
        assert len(recorded)<=len(keys) and (live or len(recorded)==len(keys))
        for j,key in enumerate(keys):
            previous=recorded[j] if j<len(recorded) else None
            r=one(data["cases"],key,model,count,previous)
            if previous:assert r==previous
            else:
                with log.open("ab") as stream:stream.write(wire(r).encode()+b"\n")
            rows.append(r)
            if live and (j+1)%12==0:print(model,j+1,flush=True)
    if live:
        with server() as tags:
            for model in MODELS:collect(model,tags[model])
    else:
        for model in MODELS:collect(model)
    assert [(r["model"],r["key"],r["hold"]) for r in rows]==[(r["model"],r["key"],r["hold"]) for r in old["rows"]]
    direct=[one(data["cases"],[i,"selected",None],None,count,direct=True) for i in range(len(TASKS))]
    byModel={m:{k:summarize([r for r in rs if r["model"]==m]) for k,rs in (("before",old["rows"]),("after",rows))} for m in MODELS}
    return dict(toolSha256=tools(),reference=digest(LAST/"scoped.json"),before=summarize(old["rows"]),after=summarize(rows),
                selected=summarize(direct),byModel=byModel,rows=rows,explicit=direct)

if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--live",action="store_true")
    data=trial(parser.parse_args().live)
    save("preflight",data)
    print("PASS",data["after"])
