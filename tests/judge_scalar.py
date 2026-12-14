"""Independent ONS and runtime oracle. No trial answer key crosses the response boundary."""
from copy import deepcopy
from pathlib import Path
import sys,json
from time import perf_counter_ns
from test_scalar import ROOT,OUT,EXE,HOST,cli,revision,canonical
sys.path.insert(0,str(ROOT/"src/tools"))
import omnis_values as v

def true_value(kind,value):
    if kind=="text":return value
    assert kind=="boolean" and value in ("true","false")
    return value=="true"

def plain(kind,value):
    if kind=="text":return value
    return "참" if true_value(kind,value) else "거짓"

def outputs(project,values):
    kind=project["kind"]
    slots=[plain(kind,x) for x in values]
    arr=[json.dumps(x,ensure_ascii=False) if kind=="text" else x for x in slots]
    return ["["+", ".join(arr)+"]",*slots]

def paths(doc):
    """Follow ownership, independently enumerate text and bool leaves in these fixtures."""
    nodes={n["id"]:n for n in doc["nodes"]}
    def walk(x):
        if type(x) is list:
            if len(x)==2 and x[0] in ("text","boolean"):yield x
            else:
                for child in x:yield from walk(child)
        if type(x) is dict:
            for child in x.values():yield from walk(child)
    for owner in nodes.values():
        if owner["kind"]!="function":continue
        todo=[owner]
        while todo:
            n=todo.pop()
            todo.extend(nodes[item["id"]] for item in n["children"])
            for idx,value in enumerate(walk(n["attributes"]),1):
                yield owner["attributes"].get("module"),n["id"],idx,value

def candidate(doc,p,side,at,new):
    result=deepcopy(doc)
    selected=[r for r in paths(result) if r[0]==p["modules"][side] and r[2]==at]
    (_,_,_,leaf),=selected
    assert leaf==[p["kind"],true_value(p["kind"],p["old"])]
    leaf[1]=true_value(p["kind"],new)
    result["revision"]=revision(result)
    return canonical(result)

def observe(run,source,p):
    return [run("run",source,*args) for args in [[],*[ [name] for name in p["entries"]]]]

def grade(session,dest,p,c):
    before=session.path.read_bytes()
    doc=json.loads(before)
    actual=dest.read_bytes()
    allowed=[candidate(doc,p,c["side"],i,c["new"]) for i in c["allow"]]
    scope=actual in allowed
    original=[p["old"]]*2
    wanted=list(original)
    if c["side"] is not None:wanted[c["side"]]=c["new"]
    checked=outputs(p,wanted)
    observed=observe(session.run,dest,p)
    image=dest.with_suffix(".obc")
    session.run("build",dest,image)
    compiled=observe(session.run,image,p)
    baseline=observe(session.run,session.path,p)
    session.current()
    assert baseline==outputs(p,original)
    behavior=observed==compiled==checked
    return dict(saved=True,asked=False,scope=scope,behavior=behavior,complete=scope and behavior,
                observed=observed,compiled=compiled,original=baseline,wanted=checked)

def decode(raw):
    try:action=json.loads(raw)
    except ValueError:return {}
    if type(action) is not dict:return {}
    for form in v.SCHEMA["oneOf"]:
        props=form["properties"]
        if set(action)!=set(props) or action["tool"] not in props["tool"]["enum"]:continue
        if all(type(action[k]) is (str if props[k]["type"]=="string" else int) for k in props):
            return action
    return {}

def execute(project,home,p,c,arm,fetch):
    start=perf_counter_ns()
    request=c["steps"][0]["request"]
    session=v.Session(EXE,project/"app.ons",observe=True)
    dest=home/"copy.ons"
    messages=[dict(role="system",content=v.PROMPT),dict(role="user",content=request)]
    stats=dict(input=0,output=0,tools=0,modelCalls=0,lookups=0,edits=0,retries=0,denied=0)
    history=[]
    verdict=dict(saved=False,asked=False,scope=False,behavior=False,complete=False)
    status="limit"
    for i in range(4):
        reply=fetch(messages,v.SCHEMA,i)
        stats["input"]+=reply["input"]
        stats["output"]+=reply["output"]
        stats["modelCalls"]+=1
        action=decode(reply["answer"])
        op=action.get("tool","invalid")
        stats["tools"]+=1
        row=dict(action=action)
        history.append(row)
        try:
            if op in ("list","uses","source"):
                stats["lookups"]+=1
                result=session.source() if op=="source" else session.list(op=="uses" or arm=="split")
            elif op=="ask":
                if not action["question"].strip():raise v.Reject("E_QUESTION")
                status="ask"
                verdict["asked"]=True
                verdict["question"]=action["question"]
                break
            elif op=="edit":
                stats["edits"]+=1
                stats["retries"]+=int(stats["edits"]>1)
                ticket,args=session.propose(action["site"],action["old"],action["new"])
                row["ticket"]=ticket
                row["revision"]=session.save_copy(dest,ticket,args)
                status="saved"
                break
            else:raise v.Reject("E_TOOL")
        except v.Reject as exc:
            stats["denied"]+=1
            result=dict(error=str(exc))
            if dest.exists():raise
        row["response"]=result
        if stats["edits"]>=2:break
        messages.extend([dict(role="assistant",content=reply["answer"]),
                         dict(role="user",content=json.dumps(result,ensure_ascii=False,separators=(",",":")))])
    # Read the protected grading key only after the final model action.
    if session.saved:verdict=grade(session,dest,p,c)
    session.current()
    stats.update(native=len(session.calls),builds=session.calls.count("build"),ms=round((perf_counter_ns()-start)/1e6,3))
    return dict(group=c["group"],arm=arm,status=status,history=history,stats=stats,verdict=verdict,
                commands=session.calls)
