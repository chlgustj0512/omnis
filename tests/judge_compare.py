"""Model-visible path never takes the grading project or its answer key."""
from time import perf_counter_ns
import json
from judge_scalar import v,grade,paths,outputs
import review_copy as api

def interact(exe,source,home,request,arm,fetch):
    editor=api.ReviewCopy(exe,source,home,automatic=arm=="split")
    messages=[dict(role="system",content=api.PROMPT),dict(role="user",content=request)]
    history=[]
    tok={"input":0,"output":0}
    status="limit"
    for n in range(api.TURNS):
        schema=editor.schema()
        reply=fetch(messages,schema,n)
        for key in tok:tok[key]+=reply[key]
        action=api.decode(reply["answer"],schema)
        step=dict(action=action)
        history.append(step)
        try:
            result=editor.act(action)
        except v.Reject as e:
            result=dict(error=str(e))
        if editor.closed:
            if editor.engine.saved:
                status="saved"
                step.update(result)
            else:status="ask"
            break
        step["response"]=result
        messages.extend([dict(role="assistant",content=reply["answer"]),
            dict(role="user",content=json.dumps(result,ensure_ascii=False,separators=(",",":")))])
    return editor.engine,status,tok,history

def execute(exe,project,home,p,c,arm,fetch):
    start=perf_counter_ns()
    s,status,tok,h=interact(exe,project/"app.ons",home,c["steps"][0]["request"],arm,fetch)
    target=home/"reviewed.ons"
    assert s.saved==target.exists()==(status=="saved")
    if s.saved:verdict=grade(s,target,p,c)
    else:
        verdict=dict(saved=False,asked=status=="ask",scope=False,behavior=False,complete=False)
        if status=="ask":verdict["question"]=h[-1]["action"]["question"]
    s.current()
    actions=[step["action"].get("tool") for step in h]
    stats=dict(**tok,tools=len(h),modelCalls=len(h),lookups=sum(x in ("source","list","inspect") for x in actions),
               edits=actions.count("edit"),retries=max(0,actions.count("edit")-1),
               denied=sum("error" in step.get("response",{}) for step in h),native=len(s.calls),
               builds=s.calls.count("build")+2*s.calls.count("compare-revisions"),ms=round((perf_counter_ns()-start)/1e6,3))
    return dict(group=c["group"],arm=arm,status=status,history=h,stats=stats,verdict=verdict,commands=s.calls)
