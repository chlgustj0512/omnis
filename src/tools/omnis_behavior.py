"""Optional read-only review. Restrict the accepted relation and the program shape.
The model never supplies a file, a node ID, test results, or a writable path.
"""
import argparse
from collections import defaultdict
from importlib.util import spec_from_file_location,module_from_spec
import json
from pathlib import Path
import re
import sys
from unicodedata import normalize

HERE=Path(__file__).resolve().parent
if __name__=="__main__":sys.dont_write_bytecode=True
spec=spec_from_file_location("_literal_ui",HERE/"omnis_literals.py")
ui=module_from_spec(spec)
spec.loader.exec_module(ui)
base=ui.base
wire=base.wire
RULE="""옴니스 프로젝트에서 사용자 요청을 처리해. 응답마다 JSON의 tool 하나만 써. 총 4회, 변경 선택 최대 2회.
먼저 list로 실제 사용처와 식을 찾아. 선택은 '사용처 | 변경할 항목' 하나야. 사용처는 요청의 용도 또는 별명::함수로 구별해. 단가는 수량에 곱하고 기본료는 더하고 할인은 빼. 기준은 구간을 가르는 수야. 유지할 항목을 선택하지 마.
새 값과 구간은 도구가 요청에서 읽어서 검사해. 필요하면 source로 앱 원문을 봐. 정보가 모자라면 ask로 멈춰. 검사에 통과한 첫 선택이 최종 제안이야."""
KINDS=("기본료","단가","할인","기준")

class Unsupported(ValueError):pass
def require(cond,code="E_FORM"):
    if not cond:raise Unsupported(code)

def affine(expr,ref,sites,edit=None,path="$",depth=0):
    """Return (m,b) such that the expression is m*x+b. Exact integers only."""
    require(depth<=64)
    tag=expr[0]
    if tag=="ref":
        require(expr==["ref",ref])
        return 1,0
    if tag=="integer":
        require(len(expr)==2 and path not in sites)
        sites[path]=int(expr[1])
        return 0,edit[1]if edit and path==edit[0]else sites[path]
    require(tag in ("unary","binary"))
    op=expr[1]
    m,b=affine(expr[2],ref,sites,edit,path+".L",depth+1)
    if tag=="unary":
        require(op in ("-","+"))
        return (-m,-b)if op=="-"else (m,b)
    n,c=affine(expr[3],ref,sites,edit,path+".R",depth+1)
    if op=="+":return m+n,b+c
    if op=="-":return m-n,b-c
    require(op=="*"and (not n or not m))
    return m*c+n*b,b*c

def evaluate(shape,x):
    cut,m,b,n,c=shape
    return m*x+b if x>=cut else n*x+c

class Formula:
    def __init__(self,nodes,records):
        def children(node,kinds):
            seq=[nodes[r["id"]]for r in node["children"]]
            require([v["kind"]for v in seq]==kinds)
            return seq
        ref=records[0][1]
        self.alias=ref["alias"]+"::"+ref["function"]
        fun=nodes[ref["functionId"]]
        attrs=fun["attributes"]
        require(fun["kind"]=="function" and attrs["name"]==ref["function"]and
                attrs["module"]==ref["module"]and attrs["visibility"]=="public")
        arg,out,test=children(fun,["input","output","if"])
        require(arg["attributes"]["type"]==out["attributes"]["type"]=="integer")
        self.arg=arg["id"]
        guard=test["attributes"]["value"]
        require(guard[:3]==["binary",">=",["ref",self.arg]]and guard[3][0]=="integer")
        self.cut=int(guard[3][1])
        high,low=children(test,["then","else"])
        self.branches=[children(v,["return"])[0]for v in (high,low)]
        index={r["statement"]["id"]:(k,r)for k,r in records}
        require(len(index)==len(records)==3)
        self.sites=[]
        self.text=[]
        for i,node in enumerate([test,*self.branches]):
            require(node["id"]in index)
            target,r=index[node["id"]]
            require(r["consumers"]==ref["consumers"]and r["statement"]["kind"]==node["kind"])
            expr=node["attributes"]["value"]
            sites={}
            if i:affine(expr,self.arg,sites)
            else:sites["$.R"]=self.cut
            require(list(sites)==r["paths"] and list(map(str,sites.values()))==r["values"])
            self.text.append(ui.formula(expr,{self.arg:arg["attributes"]["name"]}))
            self.sites.extend((i,path,dict(tool="edit",target=target,at=j,old=v))
                              for j,(path,v)in enumerate(sites.items(),1))
        require(len(self.sites)<=32)
        self.before=self.shape()

    def shape(self,slot=None,new=None):
        result=[new if slot and slot[0]==0 else self.cut]
        for i,node in enumerate(self.branches,1):
            edit=(slot[1],new)if slot and slot[0]==i else None
            result.extend(affine(node["attributes"]["value"],self.arg,{},edit))
        require(all(x.bit_length()<=4096 for x in result),"E_SIZE")
        return result

def inventory(actor):
    owners=defaultdict(set);groups=defaultdict(list);packages={}
    imports={v["alias"]:v for v in ui.load(actor.inputs[1],actor.initial[1])["imports"]}
    for p,h in zip(actor.inputs[2:],actor.initial[2:],strict=True):
        lib=ui.load(p,h)
        require(lib["packageId"]not in packages)
        packages[lib["packageId"]]=lib["revision"],{n["id"]:n for n in lib["nodes"]}
    for target,r in actor.refs.items():
        key=(r["alias"],r["functionId"])
        groups[key].append((target,r))
        for u in r["consumers"]:
            if u["visibility"]=="public":
                label=(u["module"]+"::"if u.get("module")else "")+u["name"]
                owners[label].add(key)
    result={}
    for key,records in groups.items():
        names=[name for name,keys in owners.items()if keys=={key}]
        require(len(names)==1,"E_ROLE")
        link=imports[key[0]]
        rev,nodes=packages[link["packageId"]]
        require(rev==link["revision"]and link["module"]==records[0][1]["module"],"E_SNAPSHOT")
        result[names[0]]=Formula(nodes,records)
    require(1<=len(result)<=6,"E_ROLE")
    return result

# This is a deliberately restricted set of Korean phrases. Unrecognized
# combinations are not permission to pick a nearby value.
def evidence(request,forms):
    text=re.sub(r"\s+","",normalize("NFC",request))
    require(len(text)<=1024 and not re.search(
        r"미정|모르|미확|모호|안정했|나중에|아직|취소|말고|하지마|하지않|일단보류|보류해|않아|바꾸지|않도록|하지말|올리지|내리지|[+−\-~%]|[0-9][.,][0-9]",text),"E_INTENT")
    if "::"in text:
        roles=[k for k,f in forms.items()if f.alias in text]
        require(text.count("::")==1 and len(roles)==1,"E_ROLE")
    else:
        # A use must have a distinctive prefix. Shared stems never decide.
        roles=[]
        names={k:k.split("::")[-1]for k in forms}
        for k,name in names.items():
            for size in range(2,len(name)+1):
                stem=name[:size]
                if stem in text and sum(n.startswith(stem)for n in names.values())==1:
                    roles.append(k);break
        require(len(roles)==1,"E_ROLE")
    role=roles[0]
    require(re.search(r"바꿔|변경|수정|조정|올려|올리|높여|늘려|인상|더받|추가해|내려|낮춰|줄여|인하|깎아|빼줘|해줘|해주세요",text),"E_INTENT")
    numbers=re.findall(r"[0-9]+",text)
    require(all(len(n)<=128 for n in numbers),"E_SIZE")
    numbers=list(map(int,numbers))
    # Positive statements about the quantity to change. Ignore independently
    # stated invariants, but never interpret a prohibition as a request.
    change=re.sub(r"[^.,。]*?(?:그대로|유지)(?:하고|두고|[해둬야]|해주세요)?","",text)
    kinds=[k for k,pattern in (
        ("기준",r"기준|경계|문턱"),
        ("기본료",r"기본료|기본요금|기본비|고정비|고정요금|가산점|보너스|정액|기본점수"),
        ("단가",r"단가|[가-힣]당(?!첨)|한개에|개별요금"),
        ("할인",r"할인|차감|공제"))if re.search(pattern,change)]
    require(len(kinds)==1 and re.findall(r"[0-9]+",change)[-2:]==[str(x)for x in numbers[-2:]],"E_KIND")
    kind=kinds[0]
    if kind=="기준":
        band="전체"
        require(len(numbers)==2,"E_VALUE")
    else:
        matches=re.findall(r"([0-9]+)[가-힣]{0,4}?(이상|미만|부터|보다적|이하|초과)",text)
        require(len(matches)==1 and len(numbers)==3,"E_BAND")
        q,op=matches[0]
        require(int(q)==numbers[0] and int(q)+int(op in ("이하","초과"))==forms[role].cut,"E_BAND")
        band="이상"if op in ("이상","부터","초과")else "미만"
    old,n=numbers[-2:]
    up=bool(re.search(r"올려|올리|높여|늘려|인상|더받|추가해",change))
    down=bool(re.search(r"내려|낮춰|줄여|인하|깎아|빼줘",change))
    require(not(up and down),"E_DIRECTION")
    end=text[text.rfind(str(n))+len(str(n)):]
    if re.match(r"(?:원|점|명|개|건|장|회|권|분|시간|대|병|석|팀|상자|매|칸|통|세트|벌|쪽|송이|편)?(?:으?로|이되|되게|부터)",end):
        new=n
    else:
        require((up or down)and re.match(r"(?:원|점|명|개|건|장|회|권|분|시간|석|팀|대)?(?:만큼|씩|더|올|내|높|낮|줄|늘|인상|인하|추가)",end),"E_VALUE")
        new=old+n if up else old-n
    require(new>=0 and old!=new and (not up or new>old)and (not down or new<old),"E_DIRECTION")
    return role,kind,band,old,new,bool(re.search(r"아무|어느쪽이든|어느하나|둘중하나",text))

def parse(raw,choices):
    try:
        if type(raw)!=str or len(raw.encode())>8192:return
        data=json.loads(raw,object_pairs_hook=base.distinct)
        if type(data)!=dict or set(data)!={"tool"}or data["tool"]not in choices:return
        tool=data["tool"]
        return dict(tool="edit",choice=tool)if tool not in ("list","source","ask")else data
    except (ValueError,RecursionError,TypeError,UnicodeError):return

class Review(ui.Review):
    def catalog(self):
        rows=self.list_rows()
        if not isinstance(rows,list):return rows
        forms=inventory(self)
        self.forms=forms
        self.choices={role+" | "+kind:(role,kind)for role in forms for kind in KINDS}
        return [dict(사용처=role,함수=f.alias,조건=f.text[0],참=f.text[1],거짓=f.text[2])for role,f in forms.items()]

    def propose(self,request,choice):
        role,kind,band,old,new,any_one=evidence(request,self.forms)
        if self.choices[choice]!=(role,kind):
            return dict(error="사용처와 바꿀 항목이 요청과 일치하는지 다시 확인해.")
        form=self.forms[role]
        slots=[s for s in form.sites if s[2]["old"]==old]
        require(slots,"E_OLD")
        options=[form.shape(s,new)for s in slots]
        args=[*form.before,kind,band,old,new,options]
        require(len(wire(args))<=16000,"E_SIZE")
        hits=self.native("run",HERE/"behavior.obc","변화::일치",
                         *(s for a in args for s in ("--arg",wire(a))))
        require(isinstance(hits,list)and hits and all(type(k)==int and 1<=k<=len(slots)for k in hits),"E_EFFECT")
        require(len(hits)==1 or any_one,"E_MULTIPLE")
        self.goal=role,kind,band,options[hits[0]-1]
        self.committed=dict(slots[hits[0]-1][2],new=new)
        return self.review(self.committed)

    def checks(self):
        role,kind,band,want=self.goal
        before=self.forms[role].before
        centers={v.cut for v in self.forms.values()}|{want[0]}
        points=sorted({0,1}|{x+d for x in centers for d in (-2,-1,0,1)})
        require(len(points)*len(self.forms)<=128,"E_SIZE")
        for label,form in self.forms.items():
            for x in points:
                prior=evaluate(form.before,x)
                after=prior
                if label==role:
                    after=evaluate(want,x)
                    # Independently express the requested change as a difference
                    # on each test input, not as an edited syntax tree.
                    if kind=="기준":
                        expected=evaluate([self.committed["new"],*before[1:]],x)
                    else:
                        delta=self.committed["new"]-self.committed["old"]
                        amount={"단가":x,"할인":-1,"기본료":1}[kind]
                        expected=prior+(amount*delta if (x>=form.cut)==(band=="이상")else 0)
                    require(after==expected,"E_EFFECT")
                yield label,x,prior,after

    def finish(self,plan,tail):
        checks=list(self.checks())
        require(any(a!=b for _,_,a,b in checks),"E_EFFECT")
        extra=[]
        for name,x,a,b in checks:
            extra.extend(("--probe",name,"--arg",x))
            extra.extend(["--keep"]if a==b else ["--want",b])
        require(sum(len(str(s))+3 for s in (*tail,*extra))<27000,"E_SIZE")
        result=self.native("preview-literals",*tail,*extra)
        if "error"in result:return result
        require(result["format"]=="omnis-literal-plan/2"and result["checksPassed"]and
                all(result[k]==plan[k]for k in plan if k not in ("format","ticket")),"E_PLAN")
        for (label,x,a,b),r in zip(checks,result["probes"],strict=True):
            require(r["entry"]==label and r["args"]==[str(x)]and r["pass"]and
                    r["before"]==str(a)and r["after"]==str(b)and r["type"]=="정수"and
                    (r["rule"]=="keep"if a==b else r["rule"]=="want"and r["want"]==str(b)),"E_EFFECT")
        self.proof=result["probes"]
        if self.hashes()!=self.initial:return dict(status="stale")
        return self.accept_plan(result,[*tail,*extra])

    def accept_plan(self,plan,tail):
        return dict(status="review",goal=self.goal,change=plan["changes"][0],affected=plan["affectedRoots"],
                    ticket=plan["ticket"],probes=self.proof)

    def run(self,request,respond,rule=RULE):
        if self.closed or not request.strip():raise ValueError("E_REQUEST")
        self.choices={};self.forms={};self.proof=[]
        history=[];edits=0;status="limit";read=False
        messages=[dict(role="system",content=rule),dict(role="user",content=request)]
        for i in range(base.TURNS):
            if self.hashes()!=self.initial:status="stale";break
            tools=[*self.choices,*([]if read else ["source"]),"ask"]if self.choices else ["list","ask"]
            schema=dict(type="object",properties=dict(tool=dict(type="string",enum=tools)),required=["tool"],additionalProperties=False)
            reply=respond(messages,schema,i)
            a=parse(reply["answer"],tools)
            result=dict(error="도구 형식 확인")
            try:
                if self.hashes()!=self.initial:result=dict(status="stale")
                elif a:
                    tool=a["tool"]
                    if tool=="list":result=self.catalog()
                    elif tool=="ask":result=dict(status="ask")
                    elif tool=="source":
                        read=True
                        result=dict(program=self.inputs[0].read_bytes().decode("utf-8-sig"))
                    else:
                        edits+=1
                        result=self.propose(request,a["choice"])
            except Unsupported as e:
                result=dict(status="unsupported",reason=str(e))
            if self.hashes()!=self.initial or isinstance(result,dict)and result.get("error")=="E_SNAPSHOT":
                result=dict(status="stale")
            history.append(dict(prompt=base.key(wire(messages)),schema=schema,reply=reply,action=a,result=result))
            if isinstance(result,dict)and "status"in result:status=result["status"];break
            if edits>=base.ATTEMPTS:status="rejected";break
            messages.extend([dict(role="assistant",content=reply["answer"]),dict(role="user",content=wire(result))])
        self.closed=True;self.refs={};self.choices={};self.forms={};self.session=None
        return dict(status=status,edits=edits,turns=history,commands=self.log)

def main():
    p=argparse.ArgumentParser(description="두 구간의 계산식을 실제로 실행해 확인합니다. 저장하지 않습니다.")
    p.add_argument("--source",required=True);p.add_argument("--lock",required=True)
    p.add_argument("--library",action="append",required=True)
    p.add_argument("--request",required=True)
    mode=p.add_mutually_exclusive_group(required=True)
    mode.add_argument("--stdio",action="store_true");mode.add_argument("--local-model",choices=["qwen2.5-coder:7b","llama3.1:8b"])
    opt=p.parse_args()
    app=Review(opt.source,opt.lock,opt.library)
    def respond(messages,schema,i):
        if opt.local_model:return base.local(opt.local_model,messages,schema)
        print(wire(dict(messages=messages,format=schema)),flush=True)
        return dict(answer=sys.stdin.readline(8194).strip())
    result=app.run(opt.request,respond)
    print(wire(dict(saved=False,status=result["status"],result=result["turns"][-1]["result"]if result["turns"]else None)))
if __name__=="__main__":
    try:main()
    except (ValueError,TypeError,IndexError,KeyError,OSError,base.subprocess.SubprocessError,base.http.client.HTTPException)as e:
        print(wire(dict(status="error",saved=False,reason=str(e)if re.fullmatch("E_[A-Z_]+",str(e))else "E_REVIEW")))
        raise SystemExit(2)
