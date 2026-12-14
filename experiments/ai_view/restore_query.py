"""Translate a checked menu and an untrusted request into Omnis DATA only.
This module has no file, execution, approval or change capability.
"""
import json
import re
from task_audit import fields
from restore_selection import check

COLUMNS=("입력","함수","왼쪽","오른쪽","문장","동작","현재","이전")

class DecimalToken(str):
    """Preserve -0 and unbounded base-10 spelling, including in an AI answer."""

def literal(x):
    k,v,*tail=x
    if k=="unary":
        check(v in ("+","-") and len(tail)==1 and tail[0][0]=="integer")
        return "i:"+v+tail[0][1]
    check(not tail)
    if k=="integer":return "i:"+v
    if k=="text":return "s:"+v
    check(k=="boolean" and type(v) is bool)
    return "b:true" if v else "b:false"

def row(r):
    return [r["input"]["name"],r["target"]["name"],str(r["left"]),str(r["right"]),
            r["statement"]["id"],r["operation"],literal(r["input"]["value"]),literal(r["restore"])]

def encode(value):
    return json.dumps(value,ensure_ascii=False,separators=(",",":"))

def scalar(k,v):
    if type(v) is str:check("\x00" not in v)
    if k in ("이전","현재"):
        if type(v) is DecimalToken:return "i:"+v
        if type(v) is bool:return "b:true" if v else "b:false"
        check(type(v) is str)
        return "s:"+v
    if k in ("왼쪽","오른쪽","개수"):
        check(type(v) is DecimalToken and re.fullmatch("[1-9][0-9]{0,8}",v))
        return str(v)
    check(type(v) is str and bool(v))
    return v

def clause(group,model):
    check(type(group) is dict and {"입력","개수"}<=group.keys())
    allowed=("입력","왼쪽","오른쪽","현재","이전") if model else COLUMNS
    check(group.keys()<=set(allowed)|{"개수"})
    n=scalar("개수",group["개수"])
    terms=['일치(열:'+encode(k)+',내용:'+encode(scalar(k,group[k]))+')' for k in COLUMNS if k in group]
    return "정확히(개수:"+n+",조건들:["+",".join(terms)+"])"

def arguments(view,key,answer,*,model=True):
    check(key==view.key and type(answer) is str and len(answer)<=8192)
    rows=[row(r) for r in view.rows()]
    obj=json.loads(answer,object_pairs_hook=fields,parse_int=DecimalToken)
    check(type(obj) is dict and set(obj)=={"찾기"} and type(obj["찾기"]) is list)
    if not obj["찾기"]:return None
    terms=[clause(g,model) for g in obj["찾기"]]
    args=["--arg",encode(COLUMNS),"--arg",encode(rows),"--arg","["+",".join(terms)+"]"]
    check(sum(len(s.encode("utf-16le"))//2+s.count('"')+s.count("\\") for s in args)<30000)
    return args

def selection(view,key,reply):
    check(key==view.key and type(reply) is str)
    if re.fullmatch(r'실패\("E_QUERY_(?:MANY|FEW|OVERLAP)"\)',reply):
        return ()
    check(re.fullmatch(r"성공\(\[[1-9][0-9]*(?:, [1-9][0-9]*)*\]\)",reply))
    ids=tuple(map(int,reply[4:-2].split(", ")))
    check(tuple(sorted(set(ids)))==ids and ids[-1]<=len(view.rows()))
    return ids
