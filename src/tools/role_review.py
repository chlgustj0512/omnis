"""Presentation of checked lexical roles. No answers, example values or user text used."""
from collections import defaultdict
import json
from public_review import PublicReview
from omnis_values import Reject,name

def projection(document,report,sites):
    if (report.get("format")!="omnis-value-roles/1" or report["scope"]!="package"
        or report["packageId"]!=document["packageId"] or report["revision"]!=document["revision"]
        or report["order"]!="statement-preorder-1"
        or [{k:v for k,v in x.items() if k!="steps"} for x in report["sites"]]!=sites):
        raise Reject("E_ROLE")
    nodes={x["id"]:x for x in document["nodes"]}
    ctx={x["statement"]["id"]:x for x in report["contexts"]}
    upstream=defaultdict(list)
    for edge in report["calls"]:
        upstream[edge["callee"]].append((edge["statement"],edge["caller"]))
    def condition(key):
        # Render only directly supported operands. Do not simplify, substitute
        # or guess the meaning of unrecognized or computed expressions.
        def atom(x):
            if x[0]=="ref":return nodes[x[1]]["attributes"].get("name")
            if x[0]=="integer" and len(x[1])<=20:return x[1]
            if x[0]=="boolean":return "참" if x[1] else "거짓"
            if x[0]=="text" and len(x[1])<=24:return json.dumps(x[1],ensure_ascii=False)
        x=nodes[key]["attributes"]["value"]
        if x[0]=="binary" and x[1] in ("=","!=",">","<","<=",">="):
            a,b=atom(x[2]),atom(x[3])
            if a and b:return a+x[1]+b
        return atom(x) or "원문 "+ctx[key]["statement"]["path"]
    def branches(key):
        path=[]
        cur=ctx[key]
        while "parent" in cur:
            cur=ctx[cur["parent"]]
            k=cur["statement"]["kind"]
            if k in ("then","else","unknown"):
                path.append(condition(cur["parent"])+" "+{"then":"참","else":"거짓","unknown":"모름"}[k])
            if k=="case":path.append("경우 "+cur["statement"]["path"])
            if k=="loop":path.append("반복 "+cur["statement"]["path"])
        return " 안의 ".join(reversed(path))
    cache={}
    def callers(owner):
        # A structural call site is evidence of a possible path, not execution.
        if owner in cache:return cache[owner]
        seen=set()
        todo=[owner]
        labels=[]
        for fn in todo:
            if fn in seen:continue
            seen.add(fn)
            for key,caller in upstream[fn]:
                hint=branches(key)
                if hint:
                    label=name(ctx[caller]["statement"])+" "+hint
                    if label not in labels:labels.append(label)
                todo.append(caller)
                if len(labels)>3 or len(todo)>256:
                    cache[owner]="호출 경로 다수 · 원문 확인"
                    return cache[owner]
        cache[owner]="호출 경로 "+" / ".join(labels) if labels else ""
        return cache[owner]
    def describe(x):
        node=x["statement"]
        key=node["id"]
        kind=node["kind"]
        if kind=="if":base="조건식 "+condition(key)
        elif kind in ("const","var"):base=name(node)+" 초기값"
        elif kind=="set":base=name(ctx[key]["target"])+"에 대입"
        elif kind=="loop":
            base={"while":"반복 조건","times":"반복 횟수","each":"반복 대상"}.get(ctx[key]["mode"],"반복")
        else:base={"return":"반환","match":"대조 대상","call":"호출"}.get(kind,"원문 "+node["path"])
        parts=[branches(key),base]
        for step in x["steps"]:
            k=step["part"]
            if k in ("argument","field"):
                target=name(step["declaration"])+" " if "declaration" in step else ""
                parts.append(target+name(step["binding"])+(" 인자" if k=="argument" else " 필드"))
            elif k=="element":parts.append(str(step["position"])+"번째 항목")
            elif k=="replacement":parts.append("교체값")
            elif "operator" in step:
                parts.append(step["operator"]+(" 앞 항" if k=="left" else " 뒤 항"))
            else:parts.append("원문 "+node["path"])
        parts.append(callers(x["owner"]["id"]))
        return " · ".join(x for x in parts if x)
    return [describe(x) for x in report["sites"]]

class RoleReview(PublicReview):
    """Optional additional evidence at list time. All existing proposal checks remain in force."""
    def __init__(self,*args,roles=False,**kwargs):
        super().__init__(*args,**kwargs)
        self.roles=roles
        self.labels=None

    def act(self,action):
        result=super().act(action)
        if self.roles and action["tool"]=="list":
            s=self.engine
            try:
                if self.labels is None:
                    data=json.loads(s.run("value-roles",s.path,s.revision))
                    doc=json.loads(s.path.read_bytes())
                    s.current()
                    self.labels=projection(doc,data,s.known)
                for row,label in zip(result["값목록"],self.labels,strict=True):
                    row["역할"]=label
            except (ValueError,KeyError,TypeError,IndexError,RecursionError) as exc:
                self.closed=True
                self.pending=None
                raise Reject("E_ROLE") from exc
        return result
