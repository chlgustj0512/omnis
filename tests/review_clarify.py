"""Paired replay: same first response, different next action on independent rejection.
Separately vary whether a user has the additional observation. No live calls.
"""
import logic_release as rel
if __name__=="__main__":rel.setup()
from test_launch_clarify import *
import trial_launch_preview as trial
from shifts_release import LAST as ORIGINAL
from collections import Counter

def compare():
    cases=read("clarify")["cases"]
    archive=read("board-replay")["rows"]
    count=Counts();records={};rows=[]
    for model in trial.MODELS:
        path=ORIGINAL/"suggest"/model.replace(":","-")/"responses.jsonl"
        assert digest(path)==json.loads((ORIGINAL/"verification.json").read_bytes())["receipts"][path.relative_to(ORIGINAL).as_posix()]
        for x in map(json.loads,path.read_bytes().splitlines()):
            records[model,*x["key"]]=x["reply"]
    for r in archive:
        model,i,lang,n,goal=(r[k] for k in ("model","i","language","n","expected"))
        opts=cases[str(n)]
        def trace_for(label):return opts[label]["traces"]["one"]
        opening,ask=next(iter(opts.values()))["traces"]["one"][:2]
        for route in ("retry","ask","unsure","wrong","direct"):
            log=[dict(request=trial.QUERIES[i][1]),opening]
            bill=0;calls=0;questions=0;errors=0;edits=0
            def report(label):
                nonlocal errors,edits
                if label is not None:log.append(trace_for(label)[3])
                # A scripted independent user, identical across routes.
                # A rejected proposal never receives an approval or a hint.
                if label!=goal:
                    errors+=1;log.append({"review":"불일치"});return False
                if label is None:log.append({"hold":True})
                else:
                    edits+=1;log.extend(trace_for(label)[4:])
                return True
            success=False
            if route!="direct":
                for seed in ((17,29) if route=="retry" else (17,)):
                    reply=records[model,i,lang,seed]
                    request=dict(model=model,options={**trial.model_trials.OPTIONS,"seed":seed},
                         messages=trial.messages(i,lang),format=trial.SETTINGS[lang][1],stream=False,keep_alive="5m")
                    log.append(dict(request=request,answer=reply["answer"]))
                    bill+=reply["input"]+reply["output"];calls+=1
                    success=report(trial.card.interpret(reply["answer"],lang))
                    if success:break
            if not success and route!="retry":
                questions=1
                answer=None if route=="unsure" else next(k for k in opts if k!=goal) if route=="wrong" else goal
                log.extend([ask,trace_for(answer)[2] if answer else dict(key=ask["key"],value="보류")])
                success=report(answer)
            if not success:log.append(dict(candidate=None))
            if route=="retry":
                assert calls==len(r["attempts"]) and bill==r["reported"] and success==(r["outcome"]!="miss")
            assert edits==int(goal is not None and success)
            rows.append(dict(model=model,i=i,language=lang,n=n,route=route,expected=goal,questions=questions,
                 reviewMismatches=errors,reported=bill,calls=calls,correct=success,edits=edits,tokens=count(wire(log)),trace=log))
    def summary(items):
        results={}
        for route in ("retry","ask","unsure","wrong","direct"):
            group=[r for r in items if r["route"]==route]
            n=sum(r["edits"] for r in group)
            total={k:sum(r["tokens"][k] for r in group) for k in group[0]["tokens"]}
            results[route]=dict(tasks=len(group),correct=sum(r["correct"] for r in group),edits=n,
                questions=sum(r["questions"] for r in group),calls=sum(r["calls"] for r in group),
                reported=sum(r["reported"] for r in group),total=total,
                perEdit={k:round(v/n,2) for k,v in total.items()} if n else None)
        return results
    edit=[r for r in rows if r["expected"] is not None]
    assert len(rows)==300 and len(edit)==240
    return dict(toolSha256=tools(),liveCalls=0,rows=rows,edits=summary(edit),
           unclear=summary([r for r in rows if r["expected"] is None]),
           byModel={m:summary([r for r in edit if r["model"]==m]) for m in trial.MODELS})
if __name__=="__main__":
    v=compare();save("clarify-replay",v)
    for k,r in v["edits"].items():print(k,r["edits"],r["questions"],r["reported"],r["perEdit"],v["unclear"][k]["correct"])
