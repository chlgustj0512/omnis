"""Public inputs and private grading are separate. Only public facts enter the editor."""
from time import perf_counter_ns
import json
from copy import deepcopy
from judge_scalar import v,revision,canonical
import public_review as api

PUBLIC=(0,1,3)
CHECK=(*PUBLIC,-1,8)

def requested(text):
    # Explicit wording only. Never guess from the reference solution.
    matches=[i for i,marker in enumerate(("한 곳만","두 곳 모두"),1) if marker in text]
    return matches[0] if len(matches)==1 else None

def arguments(names,inputs):
    return [x for k in inputs for entry in names for x in ("--case",entry,"--arg",str(k))]

def outputs(p,values):
    def render(v):return json.dumps(v,ensure_ascii=False) if p["kind"]=="text" else v
    return ["["+", ".join(map(render,values))+"]",*[
        x if k>0 else p["old"] for k in CHECK for x in values]]

def permitted(doc,c,p):
    nodes={r["id"]:r for r in doc["nodes"]}
    def leaves(x):
        if isinstance(x,list):
            if len(x)==2 and x[0]==p["kind"]:yield x
            else:
                for child in x:yield from leaves(child)
        elif isinstance(x,dict):
            for child in x.values():yield from leaves(child)
    for owner in nodes.values():
        a=owner["attributes"]
        if owner["kind"]!="function" or a["name"]!=p["leaf"] or a.get("module") not in p["modules"]:continue
        side=p["modules"].index(a["module"])
        for edge in owner["children"]:
            n=nodes[edge["id"]]
            for at,value in enumerate(leaves(n["attributes"]),1):
                if at in c["allow"][side]:yield side,at,value

def in_scope(before,after,p,c):
    if c["group"]=="ask":return False
    # Mask only explicitly permitted literal values. Everything else must be identical.
    restored=deepcopy(after)
    changed=set()
    for side,at,value in permitted(restored,c,p):
        if value[1]!=p["old"]:changed.add(side)
        value[1]=p["old"]
    restored["revision"]=revision(restored)
    return changed=={i for i,a in enumerate(c["allow"]) if a} and canonical(restored)==canonical(before)

def grade(session,dest,p,c):
    doc=json.loads(session.path.read_bytes())
    actual=json.loads(dest.read_bytes())
    scope=in_scope(doc,actual,p,c)
    run=session.run
    def direct(path):
        return [run("run",path),*[run("run",path,name,"--arg",k) for k in CHECK for name in p["entries"]]]
    checked=outputs(p,c["wanted"])
    baseline=direct(session.path)
    assert baseline==outputs(p,[p["old"]]*2)
    observed=direct(dest)
    image=dest.with_suffix(".obc")
    run("build",dest,image)
    batch=json.loads(run("run-many",image,*arguments(p["entries"],CHECK)))["results"]
    assert [(x["entry"],x["args"]) for x in batch]==[(e,[str(k)]) for k in CHECK for e in p["entries"]]
    compiled=[run("run",image),*[json.loads(x["value"]) if p["kind"]=="text" else x["value"] for x in batch]]
    behavior=observed==compiled==checked
    return dict(saved=True,asked=False,scope=scope,behavior=behavior,complete=scope and behavior,
                observed=observed,compiled=compiled,original=baseline,wanted=checked)

def interact(exe,source,rev,examples,sha,home,request,arm,fetch):
    editor=api.PublicReview(exe,source,rev,examples,sha,home,required=requested(request),enforce=arm=="split")
    messages=[dict(role="system",content=api.PROMPT),dict(role="user",content=request)]
    history=[]
    tok={"input":0,"output":0}
    status="limit"
    for n in range(api.TURNS):
        schema=editor.schema()
        reply=fetch(messages,schema,n)
        for key in tok:tok[key]+=reply[key]
        action=api.parse(reply["answer"],schema)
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
    s,status,tok,h=interact(exe,project/"app.ons",p["revision"],project/"public.examples",p["files"]["public.examples"],home,c["steps"][0]["request"],arm,fetch)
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
               denied=sum("error" in step.get("response",{}) or step.get("response",{}).get("확정가능")==False for step in h),native=len(s.calls),
               builds=s.calls.count("build")+s.calls.count("run-examples")+2*s.calls.count("compare-examples"),ms=round((perf_counter_ns()-start)/1e6,3))
    return dict(group=c["group"],arm=arm,status=status,history=h,stats=stats,verdict=verdict,commands=s.calls)
