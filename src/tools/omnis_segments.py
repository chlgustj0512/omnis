"""Read-only preview for exact changes to piecewise integer expressions."""
import argparse
from dataclasses import replace
from bisect import bisect_right
from dataclasses import dataclass
from importlib.util import module_from_spec,spec_from_file_location
import json
from pathlib import Path
import re
import sys
from unicodedata import normalize

HERE=Path(__file__).resolve().parent
if __name__=="__main__":sys.dont_write_bytecode=True
spec=spec_from_file_location("_omnis_segment_support",HERE/"omnis_behavior.py")
beh=module_from_spec(spec)
spec.loader.exec_module(beh)
base=beh.base
wire=base.wire
require=beh.require
Unsupported=beh.Unsupported

@dataclass(frozen=True)
class Table:
    cuts:tuple
    lines:tuple
    def value(self,x):
        m,b=self.lines[bisect_right(self.cuts,x)]
        return m*x+b
    def data(self):
        expr=",".join(f"구간::직선(배수:{m},상수항:{b})"for m,b in self.lines)
        return "구간::계산표(경계들:"+wire(self.cuts)+",식들:["+expr+"])"

@dataclass(frozen=True)
class Site:
    target:str
    at:int
    path:str
    value:int
    index:int
    offset:int|None
    def action(self,new):
        return dict(tool="edit",target=self.target,at=self.at,old=self.value,new=new)

class Tree:
    """Collect an ordered partition. Branch order in source is immaterial."""
    def __init__(self,nodes,records):
        ref=records[0][1]
        self.alias=ref["alias"]+"::"+ref["function"]
        fun=nodes[ref["functionId"]]
        attrs=fun["attributes"]
        require(fun["kind"]=="function"and attrs["name"]==ref["function"]and
                attrs["module"]==ref["module"]and attrs["visibility"]=="public")
        claims={r["statement"]["id"]:(k,r)for k,r in records}
        require(len(records)==len(claims))
        def children(n):return [nodes[x["id"]]for x in n["children"]]
        parts=children(fun)
        require(len(parts)==3 and [v["kind"]for v in parts[:2]]==["input","output"])
        arg,out,root=parts
        require(arg["attributes"]["type"]==out["attributes"]["type"]=="integer")
        self.arg=arg["id"]
        self.sites=[];self.exprs=[];cuts=[];lines=[]
        def bind(node,sites,index,offset=None):
            if not sites:return
            require(node["id"]in claims)
            target,r=claims.pop(node["id"])
            require(r["consumers"]==ref["consumers"]and r["statement"]["kind"]==node["kind"])
            require(list(sites)==r["paths"]and list(map(str,sites.values()))==r["values"])
            for j,(p,v)in enumerate(sites.items(),1):
                self.sites.append(Site(target,j,p,v,index,offset))
        def walk(node,depth):
            require(depth<=16)
            if node["kind"]=="return":
                expr=node["attributes"]["value"];sites={}
                line=beh.affine(expr,self.arg,sites)
                require(all(x.bit_length()<=4096 for x in line),"E_SIZE")
                bind(node,sites,len(lines))
                self.exprs.append(expr);lines.append(line);return
            require(node["kind"]=="if")
            pair=children(node)
            require([v["kind"]for v in pair]==["then","else"]and all(len(v["children"])==1 for v in pair))
            high,low=[children(x)[0]for x in pair]
            guard=node["attributes"]["value"]
            inverse={"<":">","<=":">=",">":"<",">=":"<="}
            require(len(guard)==4 and guard[0]=="binary"and guard[1]in inverse)
            _,op,l,r=guard;path="$.R"
            if r==["ref",self.arg]:
                l,r=r,l;op=inverse[op];path="$.L"
            require(l==["ref",self.arg] and r[0]=="integer")
            if op in ("<","<="):low,high=high,low
            offset=int(op in (">","<="))
            v=int(r[1])
            walk(low,depth+1)
            bind(node,{path:v},len(cuts),offset)
            cuts.append(v+offset)
            walk(high,depth+1)
        walk(root,0)
        require(not claims and 0<len(self.sites)<=64 and len(cuts)<=16,"E_SIZE")
        require(all(a<b for a,b in zip(cuts,cuts[1:])),"E_ORDER")
        self.before=Table(tuple(cuts),tuple(lines))
    def change(self,site,new):
        cuts=list(self.before.cuts);lines=list(self.before.lines)
        if site.offset is not None:cuts[site.index]=new+site.offset
        else:
            lines[site.index]=beh.affine(self.exprs[site.index],self.arg,{},(site.path,new))
            require(all(v.bit_length()<=4096 for v in lines[site.index]),"E_SIZE")
        return Table(tuple(cuts),tuple(lines))

# A private import, never the shared module in another editor.
beh.Formula=Tree

@dataclass(frozen=True)
class Request:
    role:str
    low:int|None
    high:int|None
    old:int
    new:int
    kind:str|None
    any_one:bool=False

def instruction(table,r):
    if r.kind=="기준":
        require(r.low is None and r.high is None and r.old in table.cuts,"E_BAND")
        return "경계",0,0,r.old,r.new
    require(r.low is None or r.low in table.cuts,"E_BAND")
    require(r.high is None or r.high in table.cuts,"E_BAND")
    left=1 if r.low is None else table.cuts.index(r.low)+2
    right=len(table.lines)if r.high is None else table.cuts.index(r.high)+1
    require(left<=right,"E_BAND")
    d=r.new-r.old
    require(r.kind in ("단가","기본료","할인"),"E_KIND")
    slope,constant={"단가":(d,0),"기본료":(0,d),"할인":(0,-d)}[r.kind]
    return "증감",left,right,slope,constant

def proposals(tree,r):
    for site in tree.sites:
        if r.kind=="기준":
            if site.offset is None or site.value+site.offset!=r.old:continue
            new=r.new-site.offset
        else:
            if site.offset is not None or site.value!=r.old:continue
            new=r.new
        yield site.action(new),tree.change(site,new)

def choose(actor,r):
    tree=actor.forms[r.role]
    mode,lo,hi,a,b=instruction(tree.before,r)
    items=list(proposals(tree,r))
    require(items,"E_OLD")
    args=[tree.before.data(),wire(mode),str(lo),str(hi),str(a),str(b),"["+",".join(t.data()for _,t in items)+"]"]
    require(sum(map(len,args))<24000,"E_SIZE")
    hits=actor.native("run",HERE/"segments.obc","구간::선택",*(v for s in args for v in ("--arg",s)))
    require(isinstance(hits,list)and hits and all(type(j)==int and 1<=j<=len(items)for j in hits),"E_EFFECT")
    require(len(hits)==1 or r.any_one,"E_MULTIPLE")
    return items[hits[0]-1]

def tests(forms,r,after):
    cuts={c for t in forms.values()for c in t.before.cuts}|set(after.cuts)
    xs=sorted({0,1}|{c+i for c in cuts for i in (-2,-1,0,1)})
    require(len(xs)*len(forms)<=128,"E_SIZE")
    for role,t in forms.items():
        for x in xs:
            prior=t.before.value(x)
            goal=prior
            if role==r.role:
                if r.kind=="기준":
                    boundaries=tuple(r.new if v==r.old else v for v in t.before.cuts)
                    goal=Table(boundaries,t.before.lines).value(x)
                elif (r.low is None or r.low<=x)and (r.high is None or x<r.high):
                    factor={"기본료":1,"단가":x,"할인":-1}[r.kind]
                    goal=prior+factor*(r.new-r.old)
                require(after.value(x)==goal,"E_EFFECT")
            yield role,x,prior,goal

def read_request(text,forms):
    raw=normalize("NFC",text).strip()
    require(0<len(raw)<=1024,"E_REQUEST")
    s=re.sub(r"\s+","",raw)
    require(not re.search(r"미정|모르|미확|모호|안정했|정하지|못정|나중|아직|취소|말고|하지마|않|보류|그만|바꾸지|하지말|올리지|내리지|[+−\-~%]|[0-9][.,][0-9]|어느건지|아니라|아닌|빼고|제외|바꿀까|바꾸면안|그대로둬야해$|[?？]",s),"E_INTENT")
    require(re.search(r"바꿔|변경|수정|조정|올려|올리|높여|늘려|인상|더받|추가해|내려|낮춰|줄여|인하|깎아|빼줘|해줘|해주세요",s),"E_INTENT")
    if "::"in s:
        hits=[k for k,t in forms.items()if t.alias in s]
        require(s.count("::")==1 and len(hits)==1,"E_ROLE")
    else:
        names={k:k.split("::")[-1]for k in forms}
        hits=[]
        for k,name in names.items():
            for n in range(2,len(name)+1):
                if name[:n]in s and sum(v.startswith(name[:n])for v in names.values())==1:
                    hits.append(k);break
    require(len(hits)==1,"E_ROLE")
    role=hits[0];table=forms[role].before
    if '::'in s:
        require(not any(k.split('::')[-1]in s for k in forms if k!=role),'E_ROLE')
    nums=list(re.finditer("[0-9]+",s))
    require(2<=len(nums)<=4 and all(len(x[0])<=128 for x in nums),"E_VALUE")
    values=[int(x[0])for x in nums]
    require(all(str(n)==x[0]for n,x in zip(values,nums)),"E_VALUE")
    change=re.sub(r"[^.,。]*?(?:그대로|유지)(?:하고|두고|[해둬야]|해주세요)?","",s)
    require(re.findall("[0-9]+",change)[-2:]==[str(x)for x in values[-2:]],"E_VALUE")
    kinds=[k for k,p in (("기준",r"기준|경계|문턱"),("기본료",r"기본료|기본요금|기본비|고정비|고정요금|가산점|보너스|정액|기본점수"),
           ("단가",r"단가|[가-힣](?<!해)당(?!첨)|한개에|개별요금"),("할인",r"할인|차감|공제"))if re.search(p,change)]
    require(len(kinds)<=1,"E_KIND")
    kind=kinds[0]if kinds else None
    low=high=None
    for i,n in enumerate(values[:-2]):
        phrase=s[nums[i].end():nums[i+1].start()]
        m=re.match(r"[가-힣]{0,4}?(이상|미만|부터|보다적|이하|초과|까지|넘게|이전|보다많)",phrase)
        require(m,"E_BAND")
        op=m[1]
        limit=n+int(op in ("이하","초과","까지","넘게","보다많"))
        if op in ("미만","보다적","이하","까지","이전"):
            require(high is None,"E_BAND");high=limit
        else:
            require(low is None,"E_BAND");low=limit
    require(kind!="기준"or len(values)==2,"E_BAND")
    require(kind=="기준"or len(values)>2 or not table.cuts,"E_BAND")
    if low is not None:require(low in table.cuts,"E_BAND")
    if high is not None:require(high in table.cuts,"E_BAND")
    if low is not None and high is not None:require(low<high,"E_BAND")
    old,n=values[-2:]
    up=bool(re.search(r"올려|올리|높여|늘려|인상|더받|추가해",change))
    down=bool(re.search(r"내려|낮춰|줄여|인하|깎아|빼줘",change))
    require(not(up and down),"E_DIRECTION")
    end=s[nums[-1].end():]
    if re.match(r"(?:원|점|명|개|건|장|회|권|분|시간|대|병|석|팀|상자|매|칸|통|세트|벌|쪽|송이|편)?(?:으?로|이되|되게|부터)",end):
        new=n
    else:
        require((up or down)and re.match(r"(?:원|점|명|개|건|장|회|권|분|시간|석|팀|대)?(?:만큼|씩|더|올|내|높|낮|줄|늘|인상|인하|추가)",end),"E_VALUE")
        new=old+n if up else old-n
    require(new>=0 and old!=new and (not up or new>old)and (not down or new<old),"E_DIRECTION")
    return Request(role,low,high,old,new,kind,bool(re.search(r"아무|어느쪽이든|어느하나|둘중하나",s)))

RULE="""한국어 요청의 금액이 어떤 뜻인지 한 가지만 판정해. 대상과 숫자는 옴니스가 프로젝트에서 이미 확인했어.
fixed는 수량과 상관없이 한 번 더하는 돈, unit은 수량에 곱하는 한 개의 값, discount는 합계에서 한 번 빼는 돈이야.
뜻이 빠졌거나 어느 항목인지 모를 때는 ask를 선택해. 원문이 필요하면 source를 고를 수 있어. JSON의 tool 한 칸으로 답해."""
LABELS={"fixed":"기본료","unit":"단가","discount":"할인"}
QUESTIONS={
    "E_ROLE":"어느 사용처의 계산을 바꿀까요?",
    "E_KIND":"한 번 더하는 금액, 개별 단가, 할인액 중 어느 항목을 바꿀까요?",
    "E_BAND":"어떤 수량 구간에 적용할까요?",
    "E_INTENT":"변경할 대상과 원하는 결과를 확정해 줄 수 있나요?",
    "E_VALUE":"지금 값과 바꾼 뒤의 값은 각각 얼마인가요?",
    "E_DIRECTION":"기존 값과 변경 방향이 맞는지 확인해 줄 수 있나요?",
    "E_MULTIPLE":"같은 결과를 만드는 위치가 여러 곳입니다. 어느 쪽을 고칠까요?",
    "E_OLD":"지정한 기존 값이 없습니다. 현재 금액을 확인해 줄 수 있나요?"
}
def decode(answer,available):
    require(type(answer)==str and len(answer.encode())<=8192,"E_REPLY")
    try:
        data=json.loads(answer,object_pairs_hook=base.distinct)
    except (ValueError,TypeError,RecursionError):raise Unsupported("E_REPLY")
    require(type(data)==dict and type(data.get("tool"))==str,"E_REPLY")
    if data["tool"]=="ask":return "ask"
    require(set(data)=={"tool"}and data["tool"]in available,"E_REPLY")
    return data["tool"]

class Review(beh.Review):
    def checks(self):return tests(self.forms,self.intent,self.table)
    def accept_plan(self,plan,tail):
        return dict(status="review",interpretation=vars(self.intent),ticket=plan["ticket"],
                    change=plan["changes"][0],affected=plan["affectedRoots"],probes=self.proof)
    def resolve(self,r):
        self.intent=r
        self.committed,self.table=choose(self,r)
        return self.review(self.committed)
    def run(self,request,respond=None,rule=RULE):
        if self.closed:raise ValueError("E_CLOSED")
        self.turns=[];self.proof=[];self.actions=[];self.route="rules"
        try:
            result=self.process(request,respond,rule)
        except Unsupported as exc:
            code=str(exc)
            if code in QUESTIONS:result=dict(status="ask",reason=code,question=QUESTIONS[code])
            else:result=dict(status="unsupported",reason=code)
        finally:
            self.closed=True;self.refs={};self.forms={};self.session=None
        if self.hashes()!=self.initial:result=dict(status="stale")
        if "status"not in result:result=dict(status="rejected",reason=result.get("error","E_PLAN"))
        return dict(status=result["status"],result=result,route=self.route,turns=self.turns,
                    commands=self.log,actions=self.actions,edits=self.actions.count("edit"))
    def process(self,request,respond,rule):
        if self.hashes()!=self.initial:return dict(status="stale")
        self.actions.append("list")
        rows=self.list_rows()
        if isinstance(rows,dict):raise Unsupported(rows["error"])
        self.forms=beh.inventory(self)
        r=read_request(request,self.forms)
        if r.kind:
            self.actions.append("edit")
            return self.resolve(r)
        if respond is None:raise Unsupported("E_KIND")
        self.route="model"
        meta=vars(r)
        messages=[dict(role="system",content=rule),dict(role="user",content=request),
                  dict(role="user",content=wire(meta))]
        tools=[*LABELS,"ask","source"]
        for j in range(base.TURNS):
            if self.hashes()!=self.initial:return dict(status="stale")
            schema=dict(type="object",properties=dict(tool=dict(type="string",enum=list(tools))),
                        required=["tool"],additionalProperties=False)
            reply=respond(messages,schema,j)
            record=dict(prompt=base.key(wire(messages)),schema=schema,reply=reply)
            self.turns.append(record)
            if self.hashes()!=self.initial:return dict(status="stale")
            tool=decode(reply["answer"],tools);record["action"]=tool
            if tool=="ask":raise Unsupported("E_KIND")
            if tool=="source":
                tools.remove("source");self.actions.append("source")
                source=self.inputs[0].read_bytes()
                require(len(source)<=16000 and base.sha256(source).hexdigest()==self.initial[0],"E_SNAPSHOT")
                response=dict(program=source.decode("utf-8-sig"),expressions=self.expressions())
            else:
                self.actions.append("edit")
                intent=replace(r,kind=LABELS[tool])
                try:return self.resolve(intent)
                except Unsupported as exc:
                    if str(exc)!="E_EFFECT"or self.actions.count("edit")>=base.ATTEMPTS:raise
                    tools.remove(tool)
                    response=dict(error="선택한 항목의 변화와 맞는 식이 없습니다. 요청을 다시 확인하거나 ask를 선택하세요.")
            record["result"]=response
            messages.extend([dict(role="assistant",content=reply["answer"]),dict(role="user",content=wire(response))])
        return dict(status="limit")

def main():
    p=argparse.ArgumentParser(description="정수 구간의 변화를 검산합니다. 검토만 하고 파일을 저장하지 않습니다.")
    for name in ("source","lock","request"):p.add_argument("--"+name,required=True)
    p.add_argument("--library",action="append",required=True)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument("--stdio",action="store_true")
    mode.add_argument("--local-model",choices=["qwen2.5-coder:7b","llama3.1:8b"])
    opt=p.parse_args()
    def respond(messages,schema,i):
        if opt.local_model:return base.local(opt.local_model,messages,schema)
        print(wire(dict(messages=messages,format=schema)),flush=True)
        return dict(answer=sys.stdin.readline(8194).strip())
    session=Review(opt.source,opt.lock,opt.library)
    run=session.run(opt.request,respond if opt.stdio or opt.local_model else None)
    print(wire(dict(run["result"],saved=False,route=run["route"])))
if __name__=="__main__":
    try:main()
    except (ValueError,TypeError,IndexError,KeyError,OSError,base.subprocess.SubprocessError,base.http.client.HTTPException)as exc:
        reason=str(exc)if re.fullmatch("E_[A-Z_]+",str(exc))else "E_REVIEW"
        print(wire(dict(status="error",saved=False,reason=reason)))
        raise SystemExit(2)
