"""Read-only adapter for two-quantity projects. No target coordinates from users or models."""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path
from unicodedata import normalize

HERE=Path(__file__).resolve().parent
POINTS=((1,1),(0,0),(1,0),(0,1),(2,3),(5,2))
PROMPT="""옴니스 편집 요청에서 두 구절을 있는 그대로 복사한다. target에는 사용처를 가리키는 이름, basis에는 한 번인지 어떤 수량마다 적용되는지 알려 주는 구절을 넣는다. 두 수량에 모두 비례하면 두 단서가 모두 들어 있는 연속 구절을 복사한다. 사용자가 지정한 별칭::함수는 통째로 복사한다. 설명이나 번호는 넣지 않는다. 알 수 없는 항목은 빈 문자열로 둔다."""
SCHEMA={"type":"object","properties":{k:{"type":"string"}for k in ("target","basis")},
        "required":["target","basis"],"additionalProperties":False}
QUESTIONS={"ask-target":"어느 사용처를 바꾸나요?","ask-basis":"한 번만 바꾸나요, 어느 수량마다 바꾸나요?"}

def wire(x):
    return json.dumps(x,ensure_ascii=False,separators=(",",":"),allow_nan=False)
def unique(items):
    if len(dict(items))!=len(items):raise ValueError("duplicate field")
    return dict(items)
def read(p):
    return json.loads(p.read_bytes(),object_pairs_hook=unique)
def ask(why):
    return dict(status="ask",reason=why,question=QUESTIONS[why])
def hold(reason):
    return dict(status="held",reason=reason)
def flags(folder):
    return [folder/"program.omni","--lock",folder/"omnis.lock",
            *[a for p in sorted(folder.glob("*.ons"))for a in ("--library",p)]]
def native(invoke,image,name,*args):
    return invoke("run",image,"근거::"+name,*[a for item in args for a in ("--arg",wire(item))])

def discover(meta,listing):
    roles,names,axes=meta["roles"],meta["names"],meta["axes"]
    if not (2<=len(roles)==len(names)<=16 and len(axes)==2 and len(meta["rules"])==4):
        raise ValueError("shape")
    for group in (roles,names,axes,[r[0]for r in meta["rules"]]):
        if len(set(group))!=len(group) or not all(re.fullmatch(r"\w+(?:::\w+)?",s)for s in group):
            raise ValueError("names")
    if listing.get("moreSites")or any(r["moreValues"]for r in listing["rows"]):raise ValueError("incomplete")
    index={}
    for r in listing["rows"]:
        alias=r["alias"]
        if alias not in names:raise ValueError("alias")
        consumers={e["module"]+"::"+e["name"]for e in r["consumers"]if e["visibility"]=="public"}
        if not consumers<=set(roles):raise ValueError("unlisted role")
        role=roles[names.index(alias)]
        if role in consumers:
            index.setdefault(role,[]).append(alias+"::"+r["function"])
    if set(index)!=set(roles):raise ValueError("missing consumers")
    return {k:sorted(set(v)) for k,v in index.items()}

def signals(q,meta,index):
    # Keep exact spans. Whitespace folding or invented matches must never
    # produce text that is absent from the user's request.
    roles,axes=meta["roles"],meta["axes"]
    names=[k.split("::")[-1]for k in roles]
    targets=[]
    for key,name in zip(roles,names):
        words=[key,name,*index[key]]
        for tail in ("요금","계산","금액","점수","비용","조회","합계","지급","정산","가격","예상","청구","료","Fee","Price","Score"):
            if name.endswith(tail)and len(name)>=len(tail)+2:words.append(name[:-len(tail)])
        found=[]
        for word in words:
            pat=r"(?<![\w:])"+re.escape(word)+r"(?=(?:에서|으로|에게|의|은|는|을|를|만|에|쪽|도|과|와|이|가)?(?:[^\w:]|$))"
            found.extend(m[0]for m in re.finditer(pat,q))
        targets.append(sorted(set(found)))
    fixed=[m[0]for m in re.finditer(r"한\s*번만|딱\s*한\s*번|한\s*차례만|기본(?:금|료|요금|점수)|고정(?:금|비|액|요금)|\bonce\b|\bflat fee\b",q)]
    per=[]
    for axis in axes:
        stems={axis}
        if len(axis)>1 and axis.endswith("수"):stems.add(axis[:-1])
        for tail in ("시간","거리","기간","횟수","일수","분수","개수"):
            if axis.endswith(tail):stems.add(tail)
        if "개수"in stems:stems.add("개")
        if "일수"in stems or "기간"in stems:stems.update(("일","하루"))
        if "분수"in stems:stems.add("분")
        if "횟수"in stems:stems.add("회")
        found=[]
        for s in stems:
            a=re.escape(s)
            for pat in (r"(?<!\w)(?:한\s*|매\s*)?"+a+r"(?:당|마다|에\s*비례|씩\s*늘(?:어날|릴)\s*때마다)",
                        r"(?<!\w)매\s*"+a+r"(?!\w)",r"\bper\s+"+a+r"\b"):
                found.extend(m.span()for m in re.finditer(pat,q))
        per.append(sorted(set(found)))
    groups=[fixed,[],[],[]]
    if all(per):
        # Two separate unit markers only mean product if joined explicitly.
        for a,b in per[0]:
            for c,d in per[1]:
                if b<=c or d<=a:
                    mid=q[min(b,d):max(a,c)]
                    if re.fullmatch(r"[\s·×*]*",mid):
                        groups[3].append(q[min(a,c):max(b,d)])
    else:
        for k,spans in enumerate(per,1):groups[k]=[q[a:b]for a,b in spans]
    return targets,groups

def interpret(q,meta,index,image,invoke,quotes=None):
    if len(q)>512 or q!=normalize("NFC",q)or any(ord(x)<32 for x in q):return hold("text")
    if re.search(r"말고|대신|아니|않|마세요|말아|빼고|제외|취소|보류|하지\s*마|\b(?:not|except|instead|don't)\b",q,re.I):
        return hold("exclusion")
    targets,groups=signals(q,meta,index)
    t,b=q,q
    if quotes is not None:
        try:
            obj=json.loads(quotes,object_pairs_hook=unique)
            if type(obj)!=dict or set(obj)!={"target","basis"}:return hold("shape")
            t,b=obj["target"],obj["basis"]
            if any(type(x)!=str or x==q or x not in q for x in (t,b)):return hold("quote")
        except (ValueError,TypeError):return hold("quote")
    side,k=native(invoke,image,"구분",q,t,b,targets,groups)
    if not side:return ask("ask-target")
    if not k:return ask("ask-basis")
    amounts=re.findall(r"[0-9]+",q)
    if len(amounts)!=2 or any(len(x)>100 or str(int(x))!=x for x in amounts)or re.search(r"[-+.,]\d",q):
        return hold("amount")
    # Accept an explicit old-to-new direction. Never infer it from two
    # unrelated numerals or from a reversed target-first request.
    pattern=r"(?<![0-9])"+amounts[0]+r"\s*(원|점|개|분|초|단위|장|건|회|달러)?(?:에서|을|를|부터|\s+to)\s*"+amounts[1]+r"\s*(원|점|개|분|초|단위|장|건|회|달러)?(?:으로|로|(?=\s|[.!?]|$))"
    pair=re.search(pattern,q)
    if not pair or pair[1]!=pair[2]:return hold("units")
    old,new=map(int,amounts)
    if old==new or re.search(r"올려|인상|늘려|높여|increase",q,re.I)and new<old or re.search(r"내려|인하|줄여|낮춰|decrease",q,re.I)and new>old:
        return hold("direction")
    return dict(status="intent",role=meta["roles"][side-1],rule=k,old=old,new=new,
                evidence=[targets[side-1],groups[k-1]])

def checks(meta,role,k,delta):
    args=[]
    for name in meta["roles"]:
        if name==role:
            for x,y in POINTS:
                args+=["--case",name,"--arg",str(x),"--arg",str(y),"--by",meta["rules"][k-1][0],"--with",str(delta)]
        else:args+=["--case",name,"--arg","2","--arg","3","--protect"]
    return args

def preview(a,meta,listing,intent,image,invoke,actions):
    if intent["status"]!="intent":return intent
    name,k,old,new=[intent[key]for key in ("role","rule","old","new")]
    delta=new-old
    spec=checks(meta,name,k,delta)
    actions.append("verify")
    g=invoke("goals",*a,*spec)
    if g["session"]!=listing["session"]:return hold("stale")
    expected=native(invoke,image,"차이",k,delta,*zip(*POINTS))
    observed=[int(r["goal"])-int(r["before"]) for r in g["cases"]if r["entry"]==name]
    if expected!=observed or len(expected)!=len(POINTS):return hold("bad-rule")
    actions.append("find")
    hits=invoke("find-goals",a[0],"--basis",g["basis"],"--replace",old,new,*a[1:],*spec)
    if hits["matches"]!=1:return dict(hold(hits["status"]),matches=hits["matches"])
    row,=[r for r in hits["candidates"]if r["pass"]]
    args=[a[0],"--basis",g["basis"],*a[1:],"--session",g["session"],"--set",row["site"],old,new,"--at",row["position"]]
    actions.append("edit")
    plan=invoke("preview-goals",*args,*spec)
    if not plan["checksPassed"]:return hold("check")
    return dict(status="review",plan=plan,kind="goals",args=args,checks=spec)

def main():
    parser=argparse.ArgumentParser(description="Inspect a request. No file is written.")
    parser.add_argument("folder",type=Path)
    parser.add_argument("request")
    args=parser.parse_args()
    def invoke(*parts):
        r=subprocess.run([HERE/"omnis.exe",*map(str,parts)],capture_output=True,timeout=30)
        if r.returncode:raise ValueError(r.stderr.decode("utf8"))
        return json.loads(r.stdout)
    a=flags(args.folder)
    meta=read(args.folder/"goals.json")
    listing=invoke("literals",*a,"--context",1,128)
    image=HERE/"요청근거.obc"
    intent=interpret(args.request,meta,discover(meta,listing),image,invoke)
    result=preview(a,meta,listing,intent,image,invoke,[])
    print(json.dumps({"interpretation":intent,"status":result["status"],"detail":result.get("reason"),
        "question":result.get("question"),"observations":result.get("plan",{}).get("contract",{}).get("cases",[])},ensure_ascii=False,indent=2))
if __name__=="__main__":main()
