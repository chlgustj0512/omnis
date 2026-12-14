"""Plan one scoped change. Project dimensions and goal checks are mandatory.
Models may name a criterion and quote evidence, never a file, identity or value."""
import argparse
import json
from pathlib import Path
import re
import subprocess
import sys
import unicodedata
if __name__=="__main__":sys.dont_write_bytecode=True
import omnis_quantities as prior
from omnis_quantities import core,bindings,digest,bound_target,scope

HERE=Path(__file__).resolve().parent
LABELS=("고정","첫째","둘째","곱")
PROMPT="""이 요청의 적용 조건을 고르세요. 파일 위치나 코드를 추측하지 마세요.
choice는 후보 이름 하나, evidence는 적용 조건 전체가 담긴 원문의 연속 구절입니다.
한 번만이면 고정, 각각 두 수량에 비례하면 곱입니다. 불분명하면 질문과 빈 문자열을 답하세요."""

def project_args(folder):
    a=core.flags(folder)
    return [*a,"--app",folder/"app.units",*[x for f in a[4::2]for x in ("--check",f.with_suffix(".units"))]]

def validate_graph(folder,graph,files):
    lock=core.read(folder/"omnis.lock")
    expected={r["packageId"]:r["revision"] for r in lock["imports"]}
    expected["app"]=files["program.omni"]
    table={"app":"app.units"}
    for pkg in folder.glob("*.ons"):
        table[core.read(pkg)["packageId"]]=pkg.with_suffix(".units").name
    docs=graph["documents"]
    return (graph["format"]=="omnis-project-units/1" and graph["lock"]==files["omnis.lock"]
        and len(docs)==len(expected) and set(table)==set(expected)
        and {d["package"]:d["revision"]for d in docs}==expected
        and all(d["contract"]==files[table[d["package"]]] for d in docs))

def query(q,axes,allowed):
    a,b=[" / ".join(x["words"])for x in axes]
    choices={LABELS[i-1]:s for i,s in enumerate(("전체에 한 번",a+"마다",b+"마다",a+" × "+b),1)if i in allowed}
    data=[dict(role="system",content=PROMPT+"\n후보\n"+"\n".join(k+" = "+v for k,v in choices.items())),
          dict(role="user",content=q)]
    schema=dict(type="object",properties=dict(choice=dict(type="string",enum=[*choices,"질문"]),
        evidence=dict(type="string")),required=["choice","evidence"],additionalProperties=False)
    return data,schema

def candidate_sets(listing,report,graph,old):
    doc,=[x for x in graph["documents"]if x["package"]==report["package"]]
    if doc["revision"]!=report["revision"] or doc["contract"]!=report["contract"]:raise ValueError("stale contract")
    positions={(r["statement"]["id"],path) for r in listing["rows"]if r["functionId"]==report["functionId"]
        for path,value in zip(r["paths"],r["values"],strict=True)if value==str(old)}
    bank={}
    for k in range(1,5):
        powers={report["output"]:1}
        for i,x in enumerate(report["axes"]):
            if (k-1)&(1<<i):powers[x["unit"]]=-1
        matches=[dict(id=s["node"],path=s["path"],value=s["value"])for s in doc["sites"]
            if s.get("value")==str(old) and (s["node"],s["path"])in positions and s["powers"]==powers]
        if matches:bank[k]=matches
    return bank

# Surrounding words are accounted for; no arbitrary text may be discarded
# before or after the cited phrase. This is deliberately a small language.
TAIL=re.compile(r"(?P<text>.+?)\s+(?P<old>0|[1-9]\d{0,99})(?P<unit>원|점)(?:에서|을|를|부터|인\s*걸)\s*"
    r"(?P<new>0|[1-9]\d{0,99})(?P=unit)(?:으로|로)\s*"
    r"(?P<verb>고쳐|바꿔|변경해|인상해|인하해|올려|내려|낮춰|높여|조정해)(?:\s*(?:주세요|줘요|줘|줄래))?[.!?]?",re.ASCII)
ROLE=re.compile(r"(?:\s*(?:쪽|가격|요금표|요금|비용))?(?:에서|은|는|을|를|의|만)?\s+")
DETAIL=re.compile(r"(?:(?:이용 시|이용할 때|계산할 때|지금 받는|청구하는|받는|매번|기존에|현재) )?"
    r"(?P<phrase>.+?)(?: (?:받는|붙는|내는|부과하는|드는|매기는|계산하는|책정된|청구하는|지급하는))?"
    r"(?: (?:금액|단가|비용|가격|요금|점수|돈|값|기본요금|기본료)(?:을|를|은|는)?)?")

def evidence(text,axes):
    """Only a full, unique reading of the complete phrase is acceptable."""
    matches=set()
    fixed=("기본요금","기본료","한 번만","고정액","딱 한 번","고정 요금","한 번만 내는 기본요금","한 번만 받는 기본요금")
    if text in fixed:matches.add(1)
    for i,axis in enumerate(axes):
        for w in axis["words"]:
            if text in (w+"당",w+"마다","per "+w,"each "+w,w+" 하나당",w+" 한 개당",
                    w+" 한 단위당",w+"에 비례해서",w+" 한 개 늘 때마다",w+" 하나 늘 때마다",
                    w+"이 하나 늘 때마다",w+"가 하나 늘 때마다","매 "+w,"한 "+w+"마다",
                    w+" 한 개에",w+" 하나에",w+" 기준으로 매번",w+" 한 단위마다",
                    w+"씩 늘어날 때마다",w+"이 늘어날 때마다",w+"가 늘어날 때마다"):
                matches.add(2+i)
            for v in axes[1-i]["words"]:
                for join in ("와","과"," 수와"," 수에","에"):
                    if any(text==v+join+" "+ex+" "+w+"당"for ex in ("무관하게","상관없이","관계없이")):
                        matches.add(2+i)
                if text in (w+"당 한 "+v+"마다",w+" 한 개당 매 "+v,w+"당 매 "+v,
                            w+"당 "+v+"당",w+"마다 "+v+"마다",w+"당 "+v+"마다"):
                    matches.add(4)
    return matches

def determine(q,meta,listing,idx,graph,folder,files,image,invoke,actions,model):
    targets,groups=core.signals(q,meta,idx)
    side,_=core.native(invoke,image,"구분",q,q,q,targets,[[],[],[],[]])
    if not side:return core.ask("ask-target")
    name=meta["roles"][side-1];alias=meta["names"][side-1]
    target=max(targets[side-1],key=len)
    tail=TAIL.fullmatch(q)
    if not tail or not q.startswith(target):return core.ask("ask-basis")
    old,new=int(tail["old"]),int(tail["new"])
    if old==new or (new<old and tail["verb"]in ("인상해","올려","높여"))or (new>old and tail["verb"]in ("인하해","내려","낮춰")):
        return core.hold("direction")
    rest=tail["text"][len(target):]
    prefix=ROLE.match(rest)
    if not prefix:return core.ask("ask-basis")
    detail=DETAIL.fullmatch(rest[prefix.end():])
    if not detail:return core.ask("ask-basis")
    phrase=detail["phrase"]
    if "기본" in detail[0] and "기본" not in phrase and phrase not in ("한 번만","딱 한 번"):
        return core.hold("conflict")
    link,=[r for r in core.read(folder/"omnis.lock")["imports"]if r["alias"]==alias]
    pkg,=[p for p in folder.glob("*.ons")if core.read(p)["packageId"]==link["packageId"]]
    unit,words=pkg.with_suffix(".units"),pkg.with_suffix(".words")
    actions.append("quantities")
    report=invoke("quantities",pkg,"--check",unit,"--words",words,"--basis",phrase,"--expect",files[words.name])
    if (report["package"]!=link["packageId"] or report["revision"]!=link["revision"] or report["basis"]!=phrase or
        report["dictionary"]!=files[words.name]or report["contract"]!=files[unit.name]or
        report["output"]!=tail["unit"] or [x["name"]for x in report["axes"]]!=meta["axes"]):
        return core.hold("units")
    # Only rows with the verified local alias are considered, even if two
    # libraries happen to reuse function and statement UUIDs.
    local=dict(rows=[r for r in listing["rows"]if r["alias"]==alias])
    bank=candidate_sets(local,report,graph,old)
    if not bank:return core.hold("no-candidate")
    axes=report["axes"]
    explicit=report["rule"]
    recognized=[k for k,g in enumerate(groups,1)if g]
    if len(recognized)>1:return core.hold("conflict")
    direct=recognized[0]if recognized else 0
    text=evidence(phrase,axes)
    if len(text)>1:return core.hold("conflict")
    cited=next(iter(text),0)
    choice=0
    if not explicit and not (direct and cited):
        if not any(w in phrase for x in axes for w in x["words"])and not cited:return core.ask("ask-basis")
        if model is not None:
            actions.append("select")
            msg,schema=query(q,axes,bank)
            try:answer=json.loads(model(msg,schema),object_pairs_hook=core.unique)
            except (TypeError,ValueError):return core.hold("shape")
            if type(answer)!=dict or set(answer)!={"choice","evidence"}or any(type(v)!=str for v in answer.values()):
                return core.hold("shape")
            if answer["choice"]=="질문":return core.ask("ask-basis")
            if answer["choice"]not in LABELS or phrase not in answer["evidence"] or answer["evidence"]not in q or answer["evidence"]==q:
                return core.hold("quote")
            choice=1+LABELS.index(answer["choice"])
        if not cited:return core.ask("ask-basis")
    actions.append("authorize")
    decision=invoke("run",image.with_name("후보판정.obc"),"후보::승인",
        *[a for x in (explicit,direct,cited,choice,list(bank)) for a in ("--arg",core.wire(x))])
    if not decision:return core.hold("conflict")
    k,=decision
    if k not in bank or (explicit and bank[k]!=[s for s in report["candidates"]if s["value"]==str(old)]):
        return core.hold("outside-units")
    return dict(status="intent",role=name,rule=k,old=old,new=new,evidence=[targets[side-1],[phrase]],
        dimensions=dict(report,rule=k,candidates=bank[k]),basisProof=[explicit,direct,cited,choice],available=list(bank))

def inspect(folder,q,image,invoke,actions,mode="search",model=None):
    if mode not in ("search","select","units","quote-units"):raise ValueError("mode")
    if len(q)>512 or q!=unicodedata.normalize("NFC",q)or any(ord(x)<32 for x in q):return core.hold("text")
    files=bindings(folder);registered=core.read(folder/"quantities.json")
    if registered.get("files")!=files or registered.get("format")!="omnis-quantity-bindings/1":
        return core.hold("stale-registration")
    actions.append("project-units")
    graph=invoke("project-units",*project_args(folder))
    if not validate_graph(folder,graph,files):return core.hold("stale-project")
    if mode in ("units","quote-units"):
        result=prior.inspect(folder,q,image,invoke,actions,mode,model)
    else:
        a=core.flags(folder);meta=core.read(folder/"goals.json");policy=scope(folder)
        actions.append("list")
        listing=invoke("literals",*a,"--context",1,128)
        if registered["session"]!=listing["session"] or (policy and policy["session"]!=listing["session"]):
            return core.hold("stale-policy")
        idx=core.discover(meta,listing)
        binding=bound_target(q,listing,meta["roles"])
        if binding is False:return core.hold("shared-or-unknown")
        if mode=="select"and model is None:raise ValueError("missing responder")
        actions.append("interpret")
        intent=determine(q,meta,listing,idx,graph,folder,files,image,invoke,actions,model if mode=="select"else None)
        if intent["status"]=="ask":actions.append("ask")
        if intent["status"]!="intent":return intent
        if binding and binding["role"]!=intent["role"]:return core.hold("scope")
        result=prior.preview(folder,a,intent,image,invoke,actions,meta,listing,policy,binding)
    if bindings(folder)!=files or registered!=core.read(folder/"quantities.json"):return core.hold("stale-registration")
    return result

def main():
    parser=argparse.ArgumentParser(description="사용처와 단위가 일치하는 수정 후보만 조회합니다.")
    parser.add_argument("folder",type=Path);parser.add_argument("request")
    args=parser.parse_args()
    def invoke(*parts):
        r=subprocess.run([HERE/"omnis.exe",*map(str,parts)],capture_output=True,timeout=40)
        if r.returncode:raise ValueError(r.stderr.decode())
        return json.loads(r.stdout)
    try:
        result=inspect(args.folder,args.request,HERE/"근거확장.obc",invoke,[])
        print("읽기 전용 · 저장하지 않았습니다.")
        if result["status"]!="review":
            print(result.get("question","검토 보류"),result.get("reason"));return 0
        item,=result["plan"]["plan"]["changes"]
        intent=result["intent"]
        print("사용처",intent["role"],"· 근거",intent["evidence"][1][0])
        print("바뀌는 기준",LABELS[intent["rule"]-1],"·",item["old"],"→",item["new"])
        for x,y in zip(result["plan"]["contract"]["cases"],result["plan"]["results"],strict=True):
            print(x["entry"],*x["args"],x["before"],"→",y["actual"])
    except (ValueError,KeyError,TypeError,IndexError,OSError,subprocess.SubprocessError)as e:
        print("확인할 수 없어 중단했습니다.",e,file=sys.stderr);return 2
    return 0
if __name__=="__main__":sys.exit(main())
