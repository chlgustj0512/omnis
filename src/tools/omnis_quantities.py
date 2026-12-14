"""Read-only editing adapter. The compiler binds dimensions, the project
chooses equivalents, and goals verify behavior. No location is a prompt input."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata
if __name__=="__main__":sys.dont_write_bytecode=True
import omnis_checked_alternatives as guard
from omnis_alternatives import bound_target, choose, scope, core

HERE=Path(__file__).resolve().parent
def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()

def bindings(folder):
    return {p.name:digest(p) for p in folder.iterdir() if p.is_file() and
            (p.suffix in (".units",".words",".ons") or p.name in
             ("omnis.lock","program.omni","goals.json","alternatives.json"))}

def prompt(q):
    return [{"role":"system","content":core.PROMPT},{"role":"user","content":q}]

# Full match around the basis: dropping a word from a two-axis request
# must not turn it into a valid one-axis request.
FRAME=re.compile(
    r"(?:\s*(?:쪽|요금|요금표|가격|비용))?(?:은|는|의|에서|을|를|만)?\s+"
    r"(?P<basis>.+?)(?:\s+(?:받는|내는|쓰는|붙는|나가는|드는|부과하는|매기는))?"
    r"(?:\s+(?:요금|금액|가격|단가|비용|점수|값|돈)(?:을|를|은|는)?)?\s+"
    r"(?P<before>0|[1-9][0-9]{0,99})(?P<unit>원|점)(?:에서|을|를|부터)\s*"
    r"(?P<after>0|[1-9][0-9]{0,99})(?P=unit)(?:으로|로)\s*"
    r"(?P<verb>바꿔|올려|내려|고쳐|변경해|조정해|높여|낮춰)(?:\s*(?:줘|주세요|줄래|줘요))?[.!?]?")

def read_basis(folder,q,meta,listing,targets,side,quote,invoke,actions):
    target=max(targets[side],key=len)
    frame=FRAME.fullmatch(q[len(target):]) if q.startswith(target) else None
    if not frame:return core.ask("ask-basis")
    phrase=frame["basis"]
    if quote is not None and (not quote or quote not in q or phrase not in quote or quote==q):
        return core.ask("ask-basis")
    old,new=int(frame["before"]),int(frame["after"])
    if old==new or (new<old and frame["verb"]in ("올려","높여")) or (new>old and frame["verb"]in ("내려","낮춰")):
        return core.hold("direction")
    alias=meta["names"][side]
    link,=[r for r in core.read(folder/"omnis.lock")["imports"] if r["alias"]==alias]
    files=bindings(folder)
    registration=core.read(folder/"quantities.json")
    if registration!={"format":"omnis-quantity-bindings/1","session":listing["session"],"files":files}:
        return core.hold("stale-registration")
    libs=[p for p in folder.glob("*.ons")if core.read(p)["packageId"]==link["packageId"]]
    pkg,=libs
    contract,words=pkg.with_suffix(".units"),pkg.with_suffix(".words")
    actions.append("quantities")
    report=invoke("quantities",pkg,"--check",contract,"--words",words,"--basis",phrase,"--expect",files[words.name])
    if (report["format"]!="omnis-quantities/1" or report["basis"]!=phrase or
        report["package"]!=link["packageId"] or report["revision"]!=link["revision"] or
        report["contract"]!=files[contract.name] or report["dictionary"]!=files[words.name] or
        [x["name"]for x in report["axes"]]!=meta["axes"] or report["output"]!=frame["unit"]):
        return core.hold("units")
    if not report["rule"]:return core.ask("ask-basis")
    return dict(status="intent",role=meta["roles"][side],rule=report["rule"],old=old,new=new,
                evidence=[targets[side],[phrase]],dimensions=report)

def eligible(r,report,old):
    return (r["packageId"]==report["package"] and r["functionId"]==report["functionId"] and
            {"id":r["statement"]["id"],"path":r["literalPath"],"value":str(old)} in report["candidates"])

def preview(folder,a,intent,image,invoke,actions,meta,listing,policy,binding):
    traced={}
    def query(*parts):
        answer=invoke(*parts)
        if parts[0]in ("goals","find-goals"):traced[parts[0]]=answer
        return answer
    review=core.preview(a,meta,listing,intent,image,query,actions)
    proof=None
    if review["status"]!="review"and review.get("reason")!="ambiguous":return review
    matches=traced["find-goals"]
    rows=[r for r in matches["candidates"]if r["pass"]]
    if len(rows)!=matches["matches"] or not rows:return core.hold("incomplete")
    old,new=intent["old"],intent["new"]
    report=intent.get("dimensions")
    if report and not all(eligible(r,report,old)for r in rows):return core.hold("outside-units")
    if len(rows)>1:
        choice=choose(policy,a,listing,rows,old,new,invoke,image,actions)
        if not choice:return review
        row,proof=choice
        g=traced["goals"]
        spec=core.checks(meta,intent["role"],intent["rule"],new-old)
        args=[a[0],"--basis",g["basis"],*a[1:],"--session",g["session"],"--set",row["site"],old,new,"--at",row["position"]]
        actions.append("edit")
        receipt=invoke("preview-goals",*args,*spec)
        if not receipt["checksPassed"]:return core.hold("check")
        review=dict(status="review",plan=receipt,kind="goals",args=args,checks=spec)
    else:row,=rows
    if review["status"]!="review":return review
    change,=review["plan"]["plan"]["changes"]
    if (any(change[k]!=row[k]for k in ("alias","packageId","functionId","literalPath","position"))
        or change["statement"]["id"]!=row["statement"]["id"] or
        (binding and any(change[k]!=binding[k]for k in ("alias","function","functionId")))):
        return core.hold("scope")
    if meta!=core.read(folder/"goals.json") or policy!=scope(folder):return core.hold("stale-policy")
    return dict(review,proof=proof,intent=intent)

def inspect(folder,q,image,invoke,actions,mode="units",model=None):
    if mode=="guard":return guard.inspect(folder,q,image,invoke,actions,"clauses")
    if mode not in ("units","quote","quote-units"):raise ValueError("mode")
    if len(q)>512 or q!=unicodedata.normalize("NFC",q) or any(ord(x)<32 for x in q):return core.hold("text")
    dimensions=mode!="quote"
    start=(bindings(folder),digest(folder/"quantities.json")) if dimensions else None
    a=core.flags(folder);meta=core.read(folder/"goals.json");policy=scope(folder)
    actions.append("list")
    listing=invoke("literals",*a,"--context",1,128)
    if policy is not None and policy["session"]!=listing["session"]:return core.hold("stale-policy")
    index=core.discover(meta,listing)
    binding=bound_target(q,listing,meta["roles"])
    if binding is False:return core.hold("shared-or-unknown")
    target=q;basis=None
    if mode.startswith("quote"):
        actions.append("extract")
        raw=model(prompt(q),core.SCHEMA)
        try:
            answer=json.loads(raw,object_pairs_hook=core.unique)
            if type(answer)!=dict or set(answer)!={"target","basis"}:return core.hold("shape")
            target,basis=answer["target"],answer["basis"]
            if any(type(v)!=str or v==q or v not in q for v in (target,basis)):return core.hold("quote")
        except (ValueError,TypeError):return core.hold("shape")
    actions.append("interpret")
    if dimensions:
        targets,_=core.signals(q,meta,index)
        side,_=core.native(invoke,image,"구분",q,target,q,targets,[[],[],[],[]])
        intent=read_basis(folder,q,meta,listing,targets,side-1,basis,invoke,actions)if side else core.ask("ask-target")
    elif guard.conflict(q,meta["roles"]):intent=core.hold("multiple-quantities")
    else:intent=core.interpret(q,meta,index,image,invoke,raw)
    if intent["status"]=="ask":actions.append("ask")
    if intent["status"]!="intent":return intent
    if binding and binding["role"]!=intent["role"]:return core.hold("scope")
    result=preview(folder,a,intent,image,invoke,actions,meta,listing,policy,binding)
    if dimensions and start!=(bindings(folder),digest(folder/"quantities.json")):return core.hold("stale-registration")
    return result

def main():
    p=argparse.ArgumentParser(description="수량 근거를 대조합니다. 파일을 쓰지 않습니다.")
    p.add_argument("folder",type=Path)
    p.add_argument("request")
    args=p.parse_args()
    def invoke(*parts):
        r=subprocess.run([HERE/"omnis.exe",*map(str,parts)],capture_output=True,timeout=30)
        if r.returncode:raise ValueError(r.stderr.decode())
        return json.loads(r.stdout)
    try:
        r=inspect(args.folder,args.request,HERE/"근거확장.obc",invoke,[])
        print("읽기 전용 · 저장하지 않았습니다.")
        if r["status"]!="review":
            print(r.get("question","검토 보류"),r.get("reason"));return 0
        d=r["intent"]["dimensions"];rule=d["rule"]
        print("근거",d["basis"],"→",d["output"]+"".join("/"+x["unit"]for i,x in enumerate(d["axes"])if (rule-1)&(1<<i)))
        if d["excluded"]:print("제외한 입력",d["axes"][d["excluded"]-1]["name"])
        item,=r["plan"]["plan"]["changes"]
        print("후보",r["intent"]["role"],item["alias"]+"::"+item["function"],item["old"],"→",item["new"],item["literalPath"])
        for test,result in zip(r["plan"]["contract"]["cases"],r["plan"]["results"],strict=True):
            print(test["entry"],*test["args"],test["before"],"→",result["actual"])
    except (OSError,ValueError,KeyError,TypeError,IndexError,AttributeError,subprocess.SubprocessError) as e:
        print("확인할 수 없어 중단했습니다.",e,file=sys.stderr);return 2
    return 0
if __name__=="__main__":sys.exit(main())
