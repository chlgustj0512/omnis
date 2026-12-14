"""Read-only, snapshot-bound selection among *separate* proposed edits.
The optional language model sees only an unparsed request, never the inventory."""
import json
import re
import sys
import subprocess
import argparse
from pathlib import Path

if __name__=="__main__":sys.dont_write_bytecode=True
import omnis_intent as core
from omnis_review_intent import bound_target

HERE=Path(__file__).resolve().parent
PROMPT="""사용자 문장에서 어느 수량이 하나 늘 때마다 적용하는지 알려 주는 부분만 연속된 원문 그대로 phrase에 복사해. 수량의 이름과 반복을 나타내는 말을 함께 포함해. 금액이나 대상 서비스 이름은 넣지 마. 한 번인지 매번인지 불분명하거나 어떤 항목을 바꿀지 확인이 필요하면 빈 문자열을 답해. 원문을 번역하거나 고치지 마."""
SCHEMA={"type":"object","properties":{"phrase":{"type":"string"}},"required":["phrase"],"additionalProperties":False}
REPETITION=("때마다","하나당","늘수록","추가할 때","추가할 때마다","건당","개당","장당","대당",
            "명당","한 번당","한 차례당","한 단위당","한 곳당","each ","every ","for each ","for every ")
NEGATIVE=r"무관|관계없이|상관없이|변경하지|그대로|미정|미확정|정하지|확인해|유지|아직|빼고|애매|불분명|곱|(?:\b(?:regardless|both|except|keep|without|unknown)\b)"

def prompt(q):
    return [{"role":"system","content":PROMPT},{"role":"user","content":q}]

def scope(folder):
    f=folder/"alternatives.json"
    if not f.exists():return None
    return core.read(f)

def extended(q,meta,index,image,invoke,actions,model):
    # Reached only after the unchanged direct parser uniquely identified a
    # target but did not identify the basis. Never reinterpret a rejection.
    targets,groups=core.signals(q,meta,index)
    if any(groups) or re.search(NEGATIVE,q,re.I):return core.ask("ask-basis")
    amounts=re.findall("[0-9]+",q)
    if len(amounts)!=2 or any(len(s)>100 or str(int(s))!=s for s in amounts):return core.hold("amount")
    old,new=map(int,amounts)
    if old==new or re.search(r"[-+.,]\d",q):return core.hold("amount")
    pair=re.search(r"(?<![0-9])"+amounts[0]+r"\s*(원|점|개|분|초|장|건|회|달러)?(?:에서|을|를|부터|\s+to)\s*"+amounts[1]+r"\s*(원|점|개|분|초|장|건|회|달러)?(?:으로|로|(?=\s|[.!?]|$))",q)
    if not pair or pair[1]!=pair[2]:return core.hold("units")
    if re.search("올려|늘려|높여|인상|raise|increase",q,re.I)and new<old or re.search("낮춰|내려|줄여|인하|lower|reduce|decrease",q,re.I)and new>old:
        return core.hold("direction")
    # Preserve surface forms with word boundaries. A raw substring such as
    # '장' inside '매장' must not be taken as an independent unit.
    axes=[]
    for axis in meta["axes"]:
        words={axis}
        if len(axis)>2 and axis.endswith("수"):words.add(axis[:-1])
        items={m.group()for term in words for m in re.finditer(
            r"(?<!\w)"+re.escape(term)+r"(?=(?:을|를|이|가|마다|당|의|한|씩|은|는|와|과|랑|하고|에|로|s)?(?:[^\w]|$))",q)}
        axes.append(sorted(items))
    if model is None:
        # Independent low-cost control. Examine individual clauses, not
        # a bag of words collected across an unrelated instruction.
        chunks=re.split(r"[,!.?;\n]|(?:그리고|하지만|다만|\band\b)",q)
        spans=[s.strip() for s in chunks if any(t in s for t in REPETITION)
                and any(t in s for group in axes for t in group)]
        if len(spans)!=1:return core.ask("ask-basis")
        phrase=spans[0]
    else:
        actions.append("extract")
        try:
            answer=json.loads(model(prompt(q),SCHEMA),object_pairs_hook=core.unique)
        except (ValueError,TypeError):return core.hold("quote")
        if type(answer)!=dict or set(answer)!={"phrase"}or type(answer["phrase"])!=str:return core.hold("quote")
        phrase=answer["phrase"]
        if not phrase:return core.ask("ask-basis")
        if phrase not in q or phrase==q or re.search(r"[,!.?;\n0-9]",phrase):return core.hold("quote")
    actions.append("verify-phrase")
    # Verify both the quoted fragment and uniqueness over the full request.
    rule=core.native(invoke,image,"구절",q,phrase,axes,REPETITION)
    sides=[i for i,a in enumerate(targets)if a]
    if len(sides)!=1 or len(rule)!=1:return core.ask("ask-basis")
    return dict(status="intent",role=meta["roles"][sides[0]],rule=rule[0],old=old,new=new,
                evidence=[targets[sides[0]],[phrase]])

def choose(policy,a,listing,candidates,old,new,invoke,image,actions):
    if not policy or policy.get("format")!="omnis-interchangeable/1":return None
    if policy["session"]!=listing["session"]:return None
    first=candidates[0]
    if any(c["site"]!=first["site"]for c in candidates):return None
    key={k:first[k]for k in ("packageId","functionId")}
    key["statementId"]=first["statement"]["id"]
    paths=[c["literalPath"]for c in candidates]
    groups=[r["order"]for r in policy["groups"]if all(r[k]==v for k,v in key.items())and set(r["order"])&set(paths)]
    if len(groups)!=1 or not 2<=len(groups[0])<=32:return None
    actions.append("compare")
    proof=invoke("compare-literals",*a,"--session",listing["session"],
        *[item for c in candidates for item in ("--set",c["site"],old,new,"--at",c["position"])])
    if (proof["format"]!="omnis-alternatives/1"or proof["session"]!=listing["session"] or
        proof["packageId"]!=key["packageId"] or proof["site"]["functionId"]!=key["functionId"] or
        proof["site"]["statement"]["id"]!=key["statementId"]or proof["site"]["site"]!=first["site"]or
        (proof["old"],proof["new"])!=(str(old),str(new))or
        [(r["path"],r["position"])for r in proof["alternatives"]]!=[(c["literalPath"],c["position"])for c in candidates]):
        return None
    actions.append("scope")
    order=core.native(invoke,image,"우선순위",proof["status"],groups[0],paths)
    if sorted(order)!=list(range(1,len(paths)+1)):return None
    return candidates[order[0]-1],proof

def inspect(folder,q,image,invoke,actions,mode,model=None):
    """baseline: prior parser. proof: declared equivalents. clauses/model:
    two separate escalation strategies after the same unresolved request."""
    if mode not in ("baseline","proof","clauses","model"):raise ValueError("mode")
    a=core.flags(folder);meta=core.read(folder/"goals.json")
    policy=scope(folder)
    actions.append("list")
    listing=invoke("literals",*a,"--context",1,128)
    if policy is not None and policy.get("session")!=listing["session"]:return core.hold("stale-policy")
    index=core.discover(meta,listing)
    binding=bound_target(q,listing,meta["roles"])
    if binding is False:return core.hold("shared-or-unknown")
    actions.append("interpret")
    intent=core.interpret(q,meta,index,image,invoke)
    if intent.get("reason")=="ask-basis" and mode in ("clauses","model"):
        actions.append("expand")
        if mode=="model"and model is None:raise ValueError("model responder")
        intent=extended(q,meta,index,image,invoke,actions,model if mode=="model"else None)
    if intent["status"]=="ask":actions.append("ask")
    if intent["status"]!="intent":return intent
    if binding and binding["role"]!=intent["role"]:return core.hold("scope")
    seen={}
    def watch(*args):
        val=invoke(*args)
        if args[0]in ("goals","find-goals"):seen[args[0]]=val
        return val
    plan=core.preview(a,meta,listing,intent,image,watch,actions)
    proof=None
    if plan.get("reason")=="ambiguous"and mode!="baseline":
        hits=seen["find-goals"];g=seen["goals"]
        cand=[r for r in hits["candidates"]if r["pass"]]
        if len(cand)!=hits["matches"]or len(cand)<2:return core.hold("incomplete")
        before,after=intent["old"],intent["new"]
        picked=choose(policy,a,listing,cand,before,after,invoke,image,actions)
        if not picked:return plan
        row,proof=picked
        spec=core.checks(meta,intent["role"],intent["rule"],after-before)
        args=[a[0],"--basis",g["basis"],*a[1:],"--session",g["session"],"--set",row["site"],before,after,"--at",row["position"]]
        actions.append("edit")
        receipt=invoke("preview-goals",*args,*spec)
        if not receipt["checksPassed"]:return core.hold("check")
        plan=dict(status="review",plan=receipt,kind="goals",args=args,checks=spec)
    if plan["status"]!="review":return plan
    change,=plan["plan"]["plan"]["changes"]
    if binding and any(change[k]!=binding[k]for k in ("alias","function","functionId")):return core.hold("scope")
    passes=[r for r in seen["find-goals"]["candidates"]if r["pass"]and
            all(r[k]==change[k]for k in ("alias","functionId","position","literalPath","packageId"))and
            r["statement"]["id"]==change["statement"]["id"]]
    if len(passes)!=1 or (proof and passes[0]!=row):return core.hold("stale")
    if meta!=core.read(folder/"goals.json")or policy!=scope(folder):return core.hold("stale-policy")
    return dict(plan,proof=proof,intent=intent)

def main():
    p=argparse.ArgumentParser(description="규칙과 프로젝트의 허용 범위를 검토합니다. 파일을 저장하지 않습니다.")
    p.add_argument("folder",type=Path)
    p.add_argument("request")
    args=p.parse_args()
    def invoke(*parts):
        cmd=[HERE/"omnis.exe",*map(str,parts)]
        r=subprocess.run(cmd,capture_output=True,timeout=30)
        if r.returncode:raise ValueError(r.stderr.decode())
        return json.loads(r.stdout)
    try:
        r=inspect(args.folder,args.request,HERE/"근거확장.obc",invoke,[],"proof")
        print("검토 전용 · 파일 변경 없음")
        if r["status"]!="review":
            print(r.get("question","보류"),r.get("reason"));return 0
        change,=r["plan"]["plan"]["changes"]
        print("사용처",r["intent"]["role"]," · ",change["alias"]+"::"+change["function"])
        print("수정 후보",change["old"],"→",change["new"],change["literalPath"])
        if r["proof"]:
            print("공통 계산의 기존 값",r["proof"]["before"])
            for item in r["proof"]["alternatives"]:print(item["path"],"→",item["after"])
        for c,o in zip(r["plan"]["contract"]["cases"],r["plan"]["results"],strict=True):
            print(c["entry"]," ".join(c["args"]),c["before"],"→",o["actual"])
    except (ValueError,IndexError,TypeError,KeyError,AttributeError,OSError,subprocess.SubprocessError)as e:
        print("중단",e,file=sys.stderr);return 2
    return 0

if __name__=="__main__":sys.exit(main())
