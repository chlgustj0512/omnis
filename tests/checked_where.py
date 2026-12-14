"""Pre-live supplement for a signed integer replacing one permitted literal.

Run all phases after preparation through this entry point. No prompts, cases,
tools, outcomes or budgets are changed. Only the copy used by the scope mask
may be normalized. Production packages are never rewritten by this checker.
"""
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch
import re,sys
import trial_where as h
from trial_where import OUT,BASE,read,digest,seal
prior=h.judge.prior
ordinary=prior.permitted
FIX=OUT/"scope-protocol.json"

def permitted(doc,c,p):
    if p["kind"]!="integer":
        yield from ordinary(doc,c,p)
        return
    def visit(x):
        if isinstance(x,dict):
            for v in x.values():yield from visit(v)
        if not isinstance(x,list):return
        if len(x)==2 and x[0]=="integer":
            yield x,False
        elif (len(x)==3 and x[0:2]==["unary","-"] and type(x[2]) is list
               and len(x[2])==2 and x[2][0]=="integer" and type(x[2][1]) is str
               and re.fullmatch(r"[1-9][0-9]*",x[2][1])):
            yield x,True
        else:
            for v in x:yield from visit(v)
    nodes={r["id"]:r for r in doc["nodes"]}
    for owner in nodes.values():
        a=owner["attributes"]
        if owner["kind"]!="function" or a["name"]!=p["leaf"] or a.get("module") not in p["modules"]:continue
        side=p["modules"].index(a["module"])
        for edge in owner["children"]:
            node=nodes[edge["id"]]
            if node["kind"]!="return":continue
            for at,(value,negative) in enumerate(visit(node["attributes"]["value"]),1):
                if at not in c["allow"][side]:continue
                if negative:value[:]=["integer","-"+value[2][1]]
                yield side,at,value

def probes():
    # Earlier development project with a two-literal sum in a named module.
    directory=h.HISTORY[-1]
    p=read(directory/"projects.json")["projects"][8]
    c=read(directory/"cases.json")["cases"][8]
    assert c["allow"]==[[2],[]]
    source=read(directory/"8"/"app.ons")
    def probe(side,index,node,want):
        copy=deepcopy(source)
        mutable=list(ordinary(copy,dict(allow=[[1,2],[1,2]]),p))
        v,=[v for a,b,v in mutable if (a,b)==(side,index)]
        v[:]=node
        copy["revision"]=prior.revision(copy)
        saved=deepcopy(copy)
        assert prior.in_scope(source,copy,p,c)==want and saved==copy
    minus=["unary","-",["integer","50"]]
    probe(0,2,minus,True)
    probe(0,2,["integer","50"],True)
    probe(0,1,minus,False)
    probe(1,2,minus,False)
    probe(0,2,["binary","-",["integer","0"],["integer","50"]],False)
    probe(0,2,["unary","-",["unary","-",["integer","50"]]],False)
    return 6

def supplement():
    return dict(protocol=digest(h.LOCK),cases=digest(h.SUITE),programs=digest(h.PROJECTS),
                supplement=digest(Path(__file__)),probes=probes(),
                reason="Signed integers are one scalar edit at the authorized position. No other nodes are masked.")

@contextmanager
def checked():
    with patch.object(prior,"permitted",permitted):
        assert read(FIX)==supplement()
        yield

if __name__=="__main__":
    if not __debug__:raise ValueError("Assertions required")
    action,=sys.argv[1:]
    if action=="--fix":
        assert not any(f.exists() for f in (FIX,OUT/"controls.json",BASE/"started.json",h.RESPONSES,h.LOG))
        with patch.object(prior,"permitted",permitted):seal(FIX,supplement())
        print("locked",digest(FIX))
    else:
        assert action in ("--controls","--live","--blind","--replay","--score")
        with checked():h.mode(action)
