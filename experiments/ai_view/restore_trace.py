"""Lossless, read-only projection for a single diff/restore transcript.
A trusted digest of the original bytes must be available independently.
"""
from launch_edit import check, digest, parse
from restore_selection import RestoreSelection
from restore_query import arguments, encode

RULE=("복구1. 첫 diff의 전체표 또는 입력표로 질문 복원. 조회는 표와 원답으로 생성. "
      "기준은 첫 두 파일·판본과 목록 키, 선택은 검토 번호, 재검사는 저장 인자 그대로.")

def catalog(view):
    fields=sorted(set((r["input"]["name"],r["input"]["type"]) for r in view.rows()))
    return dict(key=view.key,scope="all-executions",inputs=[dict(입력=k,종류=t) for k,t in fields])

def project(doc,pack):
    check(type(doc) is dict and set(doc)=={"request","response","approval","tools"})
    rows=doc["tools"]
    check(type(rows) is list and 1<=len(rows)<=6)
    for r in rows:
        check(type(r) is dict and set(r)=={"command","result"} and type(r["result"]) is str)
        cmd=r["command"]
        check(type(cmd) is list and cmd and all(type(x) is str for x in cmd))
    commands=[r["command"][0] for r in rows]
    check(commands[0]=="diff-args")
    base=rows[0]["command"][1:]
    check(len(base)==4)
    panel=parse(rows[0]["result"])
    view=RestoreSelection(encode(panel["menu"]),panel["key"])
    check(view.rows() and [base[1],base[3]]==[panel["menu"][s] for s in ("before","current")])
    base.append(view.key)
    # The exact task stays visible. The menu is rebuilt from the recorded local diff.
    msg=doc["request"]["messages"][1]
    if pack:
        obj=parse(msg["content"])
        check(set(obj)=={"menu","request"} and type(obj["request"]) is str)
        mode="전체표" if encode(obj["menu"])==encode(view.panel()) else "입력표"
        if mode=="입력표":check(encode(obj["menu"])==encode(catalog(view)))
        msg["content"]=[mode,obj["request"]]
    else:
        item=msg["content"]
        check(type(item) is list and len(item)==2 and item[0] in ("전체표","입력표") and type(item[1]) is str)
        menu=view.panel() if item[0]=="전체표" else catalog(view)
        msg["content"]=encode(dict(menu=menu,request=item[1]))
    def replace(i,full,short):
        check(rows[i]["command"]==(full if pack else short))
        rows[i]["command"]=short if pack else full
    j=1
    if len(rows)>1 and commands[1]=="run":
        args=arguments(view,view.key,doc["response"])
        check(args)
        replace(1,["run","조건찾기.obc",*args],["run","조회"])
        j+=1
    if j==len(rows):return doc
    check(commands[j:] in (["plan-undo"],["plan-undo","undo-args","verify-undo","build"]))
    proposal=parse(rows[j]["result"])
    plan=proposal["plan"];ids=plan["selected"]
    check(plan["key"]==view.key and digest(encode(plan).encode())==proposal["ticket"])
    check(type(ids) is list and ids and all(type(i) is int for i in ids))
    check(min(ids)>0 and max(ids)<=len(view.rows()) and ids==sorted(set(ids)))
    numbers=list(map(str,ids))
    replace(j,["plan-undo",*base,*numbers],["plan-undo","기준","선택"])
    if len(rows)==j+1:return doc
    dest=rows[j+3]["command"][1]
    args=base+[dest,proposal["ticket"]]+numbers
    replace(j+1,["undo-args",*args],["undo-args","기준",dest,"선택"])
    replace(j+2,["verify-undo",*args],["verify-undo","재검사"])
    return doc

def transform(raw,pin,pack):
    check(type(raw) is str and type(pin) is str)
    if pack:check(digest(raw.encode())==pin)
    doc=parse(raw)
    check(encode(doc)==raw)
    if pack:
        small=encode(dict(rule=RULE,record=project(doc,True)))
        check(transform(small,pin,False)==raw)
        return small
    check(type(doc) is dict and set(doc)=={"rule","record"} and doc["rule"]==RULE)
    original=encode(project(doc["record"],False))
    check(digest(original.encode())==pin)
    return original

def shrink(raw,pin):
    try:return transform(raw,pin,True)
    except (KeyError,IndexError,TypeError,RecursionError) as err:raise ValueError("E_TRACE") from err

def expand(raw,pin):
    try:return transform(raw,pin,False)
    except (KeyError,IndexError,TypeError,RecursionError) as err:raise ValueError("E_TRACE") from err

def choose(raw,pin,count):
    """Compare the actual envelopes, including the rule and the same SHA-256 slot."""
    small=shrink(raw,pin)
    def envelope(body):return encode(dict(sha256=pin,data=parse(body)))
    full,compact=map(envelope,(raw,small))
    before,after=count(full),count(compact)
    check(set(before)==set(after) and bool(before))
    use=all(after[k]<v for k,v in before.items())
    return (compact if use else full),before,after,use

def receive(envelope,pin):
    # Never take the trusted hash from the transport rather than the local review.
    obj=parse(envelope)
    check(type(obj) is dict and set(obj)=={"sha256","data"} and obj["sha256"]==pin)
    check(encode(obj)==envelope and type(obj["data"]) is dict)
    data=encode(obj["data"])
    if "rule" in obj["data"]:return expand(data,pin)
    check(digest(data.encode())==pin)
    return data
