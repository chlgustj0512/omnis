"""Optional checked-copy adapter. Resolve ONS identities before doing any maths.
The only public write path is the original glossary-bound review + publication.
"""
from collections import defaultdict
from copy import deepcopy
from dataclasses import dataclass
from importlib.util import spec_from_file_location,module_from_spec
from pathlib import Path
import re,sys

if __name__=="__main__":sys.dont_write_bytecode=True
HERE=Path(__file__).resolve().parent
spec=spec_from_file_location("_callflow_project",HERE/"omnis_project.py")
app=module_from_spec(spec)
spec.loader.exec_module(app)
ui=app.copy
editor=ui.editor
require=ui.require
load=ui.load
wire=ui.wire
legacy_inventory=editor.beh.inventory
legacy_choose=editor.choose
legacy_compare=ui.only_change

@dataclass(frozen=True)
class Polynomial:
    fixed:int
    rate:int
    square:int
    cuts=()
    def value(self,x):
        return self.fixed+x*(self.rate+x*self.square)

def edges(value):
    if isinstance(value,list):
        if value and value[0]=="call":yield value[1]
        for item in value:yield from edges(item)
    elif isinstance(value,dict):
        for item in value.values():yield from edges(item)

def callers(nodes):
    """Include unused public functions and paths without numeric sites."""
    def children(node):
        yield from edges(node["attributes"])
        for child in node["children"]:yield from children(nodes[child["id"]])
    links={key:set(children(n))for key,n in nodes.items()if n["kind"]=="function"}
    public=defaultdict(set)
    for key in links:
        if nodes[key]["attributes"]["visibility"]!="public":continue
        pending=[key]
        while pending:
            owner=pending.pop()
            if key not in public[owner]:
                public[owner].add(key)
                pending.extend(links.get(owner,()))
    return public,any(links.values())

def expand(actor,steps,slot=0,old=0,new=0):
    graph=wire(steps)
    require(len(graph)<22000,"E_SIZE")
    v=actor.native("run",HERE/"callflow.obc","호출::전개","--arg",graph,
                   "--arg",slot,"--arg",old,"--arg",new)
    require(isinstance(v,list)and len(v)==3 and all(type(x)is int for x in v),"E_POLYNOMIAL")
    return Polynomial(*v)

class Flow:
    """Lower scalar function calls into forward-only references.
    Slots belong to original literal occurrences, not call instances."""
    def __init__(self,actor,nodes,alias,root,public,records):
        self.nodes=nodes
        self.alias=alias+"::"+nodes[root]["attributes"]["name"]
        self.root=root
        self.steps=[]
        self.sites=[]
        self.slots={}
        self.blocked={}
        self.calls=[]
        self.claims={row["statement"]["id"]:(target,row)for target,row in records}
        require(len(self.claims)==len(records),"E_SITE")
        self.seen=set()
        self.public=public
        self.module=nodes[root]["attributes"]["module"]
        args=self.signature(root)[0]
        require(len(args)==1,"E_SIGNATURE")
        pos=self.invoke(root,{args[0]:self.emit(1,0,0)},())
        require(self.seen==self.claims.keys(),"E_SITE")
        # The last statement may return an earlier local unchanged.
        if pos!=len(self.steps):self.emit(2,pos,self.emit(3,1,1))
        self.before=expand(actor,self.steps)

    def emit(self,op,l,r):
        require(len(self.steps)<256,"E_SIZE")
        self.steps.append([op,l,r])
        return len(self.steps)

    def signature(self,key):
        fn=self.nodes[key]
        require(fn["kind"]=="function"and fn["attributes"]["module"]==self.module)
        parts=[self.nodes[c["id"]]for c in fn["children"]]
        args=[]
        for n in parts:
            if n["kind"]!="input":break
            args.append(n["id"])
        i=len(args)
        require(i<=8 and i+2<=len(parts)<=i+66 and parts[i]["kind"]=="output","E_SIGNATURE")
        require(all(v["attributes"]["type"]=="integer"for v in parts[:i+1]),"E_SIGNATURE")
        body=parts[i+1:]
        require(body[-1]["kind"]=="return"and all(v["kind"]in ("const","var","set")for v in body[:-1]))
        require(all(not v["children"]for v in body))
        return args,body

    def invoke(self,fn,bindings,stack):
        require(fn not in stack,"E_RECURSIVE")
        require(len(stack)<24 and len(self.calls)<128,"E_SIZE")
        args,body=self.signature(fn)
        require(bindings.keys()==set(args),"E_BINDING")
        self.calls.append(self.nodes[fn]["attributes"]["name"])
        env=dict(bindings)
        for n in body:
            node=n["id"]
            found=[]
            def expr(x,path="$",depth=0):
                require(depth<=60,"E_SIZE")
                if x[0]=="ref":
                    require(x[1]in env,"E_BINDING")
                    return env[x[1]]
                if x[0]=="integer":
                    require(node in self.claims and len(x[1])<=150,"E_SITE")
                    target,row=self.claims[node]
                    require(row["functionId"]==fn and row["statement"]["kind"]==n["kind"]
                            and row["function"]==self.nodes[fn]["attributes"]["name"],"E_SITE")
                    found.append((path,x[1]))
                    key=(node,path)
                    if key not in self.slots:
                        slot=len(self.sites)+1
                        require(slot<=64,"E_SIZE")
                        self.slots[key]=slot
                        self.sites.append(editor.Site(target,len(found),path,int(x[1]),slot,None))
                        others=self.public[fn]-{self.root}
                        if others:self.blocked[slot]=sorted(self.nodes[k]["attributes"]["name"]for k in others)
                    return self.emit(0,self.slots[key],int(x[1]))
                if x[0]=="call":
                    actual={}
                    for j,(formal,value)in enumerate(x[2],1):
                        require(formal not in actual,"E_BINDING")
                        actual[formal]=expr(value,path+".A"+str(j),depth+1)
                    return self.invoke(x[1],actual,stack+(fn,))
                if x[:2]==["unary","-"]:
                    return self.emit(3,self.emit(3,1,1),expr(x[2],path+".L",depth+1))
                require(x[0]=="binary"and x[1]in ("+","-","*"))
                return self.emit({"+":2,"-":3,"*":4}[x[1]],expr(x[2],path+".L",depth+1),
                                 expr(x[3],path+".R",depth+1))
            attr=n["attributes"]
            pos=expr(attr["value"])
            if found:
                row=self.claims[node][1]
                require(found==list(zip(row["paths"],row["values"],strict=True)),"E_SITE")
                self.seen.add(node)
            if n["kind"]=="return":return pos
            if n["kind"]=="set":
                require(attr["target"]in env,"E_BINDING")
                env[attr["target"]]=pos
            else:env[node]=pos

def inventory(actor):
    imports=load(actor.inputs[1],actor.initial[1])["imports"]
    linked={x["packageId"]:x for x in imports}
    require(len(linked)==len(imports)==len(actor.inputs)-2,"E_ROLE")
    groups=defaultdict(list)
    owners=defaultdict(set)
    for target,row in actor.refs.items():
        alias=row["alias"]
        groups[alias].append((target,row))
        for who in row["consumers"]:
            if who["visibility"]=="public":
                owners[(who["module"]+"::"if who.get("module")else "")+who["name"]].add(alias)
    sources={}
    for path,h in zip(actor.inputs[2:],actor.initial[2:],strict=True):
        lib=load(path,h)
        link=linked[lib["packageId"]]
        nodes={n["id"]:n for n in lib["nodes"]}
        require(link["revision"]==lib["revision"]and link["alias"]not in sources,"E_SNAPSHOT")
        sources[link["alias"]]=(link,nodes,*callers(nodes))
    if not any(item[3]for item in sources.values()):
        try:return legacy_inventory(actor)
        except editor.Unsupported as error:
            if str(error)!="E_FORM":raise
    forms={}
    require(1<=len(groups)<=6 and groups.keys()==sources.keys(),"E_ROLE")
    for alias,records in groups.items():
        link,nodes,public,has_calls=sources[alias]
        names=[k for k,v in owners.items()if v=={alias}]
        require(len(names)==1,"E_ROLE")
        role=names[0]
        roots=None
        for _,row in records:
            require(row["module"]==link["module"],"E_SNAPSHOT")
            options=public[row["functionId"]]
            roots=set(options)if roots is None else roots & options
            require(any(who["visibility"]=="public"and
                        (who["module"]+"::"if who.get("module")else "")+who["name"]==role
                        for who in row["consumers"]),"E_ROLE")
        require(roots,"E_ROLE")
        require(len(roots)==1,"E_SHARED_CALL")
        root,=roots
        if not has_calls:
            try:
                forms[role]=ui.formula(nodes,records)
                continue
            except editor.Unsupported as error:
                if str(error)!="E_FORM":raise
        forms[role]=Flow(actor,nodes,alias,root,public,records)
    return forms

def choose(actor,r):
    form=actor.forms[r.role]
    if not isinstance(form,Flow):return legacy_choose(actor,r)
    require(r.kind in ("기본료","단가","할인")and r.low is None and r.high is None,"E_BAND")
    prior=form.before
    delta=r.new-r.old
    goal=Polynomial(prior.fixed+{"기본료":delta,"할인":-delta,"단가":0}[r.kind],
                    prior.rate+(delta if r.kind=="단가"else 0),prior.square)
    candidates=[s for s in form.sites if s.value==r.old]
    require(candidates,"E_OLD")
    matches=[]
    shared=set()
    for s in candidates:
        updated=expand(actor,form.steps,s.index,r.old,r.new)
        if updated==goal:
            if s.index in form.blocked:shared.update(form.blocked[s.index])
            else:matches.append(s)
    if not matches and shared:
        actor.shared=sorted(shared)
        raise editor.Unsupported("E_SHARED_CALL")
    require(matches,"E_EFFECT")
    require(len(matches)==1 or r.any_one,"E_MULTIPLE")
    return matches[0].action(r.new),goal

class Proof:
    def checks(self):
        seen=set()
        for check in super().checks():
            seen.add(check[:2])
            yield check
        extra=[]
        for role,form in self.forms.items():
            if not isinstance(form,Flow):continue
            for x in (-1,2,13,10**20+1):
                if (role,x)in seen:continue
                before=form.before.value(x)
                after=self.table.value(x)if role==self.intent.role else before
                extra.append((role,x,before,after))
        require(len(seen)+len(extra)<=128,"E_SIZE")
        yield from extra

    def run(self,*args,**kw):
        outcome=super().run(*args,**kw)
        if hasattr(self,"shared"):outcome["result"]["alsoUsedBy"]=self.shared
        return outcome

    def accept_plan(self,plan,tail):
        result=super().accept_plan(plan,tail)
        form=self.forms[self.intent.role]
        if isinstance(form,Flow):
            result["calculation"]=dict(calls=form.calls,entry=form.alias,
                                       before=vars(form.before),after=vars(self.table))
        return result

class Project(Proof,ui.Project):
    def review(self,a):
        form=self.forms[self.intent.role]
        row=self.refs[a["target"]]
        if isinstance(form,Flow)and row["functionId"]!=form.root:
            # The inherited label check inspects the literal owner. Accept a
            # helper only when its input and output agree with the public pair.
            owner=row["functionId"]
            require(len(form.signature(owner)[0])==1,"E_SIGNATURE")
            link,=[r for r in load(self.inputs[1],self.initial[1])["imports"]if r["alias"]==row["alias"]]
            lib,f,_=self.verified[link["packageId"]]
            report=self.native("units",lib,"--check",f)
            labels={s["node"]:s["powers"]for s in report["sites"]if s["path"]=="-"}
            def units(fn):return [labels[x["id"]]for x in form.nodes[fn]["children"][:2]]
            require(units(owner)==units(form.root),"E_UNIT_LABEL")
        return super().review(a)

class Plain(Proof,ui.Plain):
    """For paired trials without policy files only."""

def only_change(before,after,change):
    path=change["literalPath"]
    if ".A"not in path:return legacy_compare(before,after,change)
    # Validate an integer inside a named argument in the complete original
    # package. Never accept a change to argument order or to the formal ID.
    expected=deepcopy(before)
    require(before["packageId"]==after["packageId"]==change["packageId"],"E_PACKAGE")
    require(before["revision"]!=after["revision"],"E_PRIOR")
    stmt,=[n for n in expected["nodes"]if n["id"]==change["statement"]["id"]]
    x=stmt["attributes"]["value"]
    parts=path.split(".")
    require(parts[0]=="$","E_PATH")
    for edge in parts[1:]:
        if x[0]=="call":
            require(re.fullmatch("A[1-9][0-9]*",edge)and int(edge[1:])<=len(x[2]),"E_PATH")
            x=x[2][int(edge[1:])-1][1]
        else:
            require(x[0]=="binary"and edge in ("L","R")or x[0]=="unary"and edge=="L","E_PATH")
            x=x[2 if edge=="L"else 3]
    require(x==["integer",change["old"]]and change["new"]!=change["old"],"E_PRIOR")
    x[1]=change["new"]
    expected["revision"]=after["revision"]
    require(wire(expected)==wire(after),"E_SCOPE")

# Local instances only. Previously released tools retain their behaviour.
ui.Project=Project
ui.Plain=Plain
ui.only_change=only_change
editor.beh.inventory=inventory
editor.choose=choose
run=app.run
if __name__=="__main__":sys.exit(app.main())
