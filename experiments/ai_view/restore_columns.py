"""Optional read-only second projection of one trusted restore trace.

Never executes a command or creates an approval. Only the trusted sender encodes
a trace. Receivers check a digest obtained separately, not one supplied by the wire.
"""
import restore_trace as prior
from launch_edit import check, digest, parse
from restore_query import encode

RULE=(prior.RULE+" 열2. diff 판본은 첫 명령, 키는 메뉴 SHA256. "
      "행=[번호,동작,왼쪽,오른쪽,함수,문장,입력,현재,복구]. 함수·문장·입력의 숫자는 같은 열의 첫 등장 행.")
LIMIT=2*1024*1024

def _length(text):
    check(type(text) is str and len(text)<=LIMIT)
    n=len(text.encode())
    check(n<=LIMIT)
    return n

def _project(record):
    first=record["tools"][0]
    original=parse(first["result"])
    menu=original["menu"]
    check(list(menu)==["format","packageId","before","current","scope","changes"])
    check(original["key"]==digest(encode(menu).encode()))
    seen=[{} for _ in range(3)]
    rows=[]
    for i,r in enumerate(menu["changes"],1):
        field=r["input"].copy()
        current=field.pop("value")
        item=[r["number"],r["operation"],r["left"],r["right"]]
        for by_name,value in zip(seen,(r["target"],r["statement"],field)):
            check(type(value) is dict)
            key=encode(value)
            index=by_name.setdefault(key,i)
            item.append(value if index==i else index)
        rows.append(item+[current,r["restore"]])
    first["result"]=dict(format=menu["format"],packageId=menu["packageId"],scope=menu["scope"],changes=rows)

def _restore(record):
    first=record["tools"][0]
    cmd=first["command"]
    check(type(cmd) is list and len(cmd)==5 and cmd[0]=="diff-args")
    menu=first["result"];items=menu["changes"]
    check(type(items) is list and bool(items))
    rows=[]
    # Charge each occurrence. Never expand an arbitrarily long run of large references.
    budget=LIMIT
    lengths={}
    for i,row in enumerate(items,1):
        check(type(row) is list and len(row)==9 and type(row[0]) is int and row[0]==i)
        fields=[]
        for j in (4,5,6):
            x=row[j]
            if type(x) is int:
                check(1<=x<i and (x,j) in lengths)
                budget-=lengths[x,j]
                check(budget>=0)
                x=items[x-1][j]
            else:
                check(type(x) is dict)
                lengths[i,j]=_length(encode(x))
            fields.append(x)
        target,statement,field=fields
        check("value" not in field)
        rows.append(dict(operation=row[1],left=row[2],right=row[3],target=target,number=i,
                         statement=statement,input=dict(field,value=row[7]),restore=row[8]))
    full=dict(format=menu["format"],packageId=menu["packageId"],before=cmd[2],current=cmd[4],
              scope=menu["scope"],changes=rows)
    body=encode(full)
    _length(body)
    first["result"]=encode(dict(key=digest(body.encode()),menu=full))

def _compact(raw,pin):
    data=parse(prior.shrink(raw,pin))
    _project(data["record"])
    data["rule"]=RULE
    return encode(dict(sha256=pin,data=data))

def receive(wire,pin):
    """Accept existing whole/v1 records or v2. Reject alternate spellings of v2."""
    try:
        _length(wire)
        envelope=parse(wire)
        check(type(pin) is str and len(pin)==64 and envelope["sha256"]==pin)
        data=envelope["data"]
        if data.get("rule")!=RULE:
            return prior.receive(wire,pin)
        check(encode(envelope)==wire)
        _restore(data["record"])
        data["rule"]=prior.RULE
        original=prior.expand(encode(data),pin)
        _length(original)
        check(_compact(original,pin)==wire)
        return original
    except (AttributeError,KeyError,IndexError,RecursionError,TypeError,OverflowError) as err:
        raise ValueError("E_RESTORE_COLUMNS") from err

def choose(raw,pin,count):
    """Trial v2 only after the previous selector accepts the exact, pinned source."""
    _length(raw)
    old,base,v1,used=prior.choose(raw,pin,count)
    _length(old)
    before=v1 if used else base
    try:
        trial=_compact(raw,pin)
        check(receive(trial,pin)==raw)
    except (AttributeError,KeyError,IndexError,RecursionError,TypeError,ValueError,OverflowError):
        return old,before,None,False
    after=count(trial)
    check(before.keys()==after.keys() and bool(before))
    use=all(after[k]<before[k] for k in before)
    return (trial if use else old),before,after,use

# A separate experiment for the live question, never the authority for an edit.
def common_panel(view):
    panel=view.panel()
    rows=panel["rows"]
    keys=list(rows[0])
    check(all(list(r)==keys for r in rows))
    common={k:rows[0][k] for k in keys if k!="번호" and all(encode(r[k])==encode(rows[0][k]) for r in rows)}
    varying=[{k:r[k] for k in keys if k not in common} for r in rows]
    return dict(key=panel["key"],scope=panel["scope"],모든행=common,rows=varying)

def reopen_panel(view,body):
    expected=view.panel()
    check(type(body) is str and encode(common_panel(view))==body)
    panel=parse(body)
    cols=list(expected["rows"][0])
    merged=[]
    for r in panel["rows"]:
        check(not r.keys()&panel["모든행"].keys())
        merged.append({k:(r if k in r else panel["모든행"])[k] for k in cols})
    restored=dict(key=panel["key"],scope=panel["scope"],rows=merged)
    check(encode(restored)==encode(expected))
    return restored
