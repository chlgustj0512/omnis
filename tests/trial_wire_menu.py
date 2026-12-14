"""Matched comparison. Selection refers only to this question, snapshot and ordered panel."""
from trial_wire_query import (CASES,view,shared,wire,check,key,unique,json,OUT,patch,sys,Path,digest)
import trial_operand_terms as terms
import re
ARMS=("all","focused")
def options(v,q,arm):
    labels=terms.menu(v)
    check(arm in ARMS)
    if arm=="all":return labels
    # Literal numbers only. Preserve every matching label and all of its sites.
    # Do not equate e.g. 001, 1 and 0b001. No match is a valid panel.
    tokens=re.findall(r"(?<![a-zA-Z0-9_.+\-])(?:0b[01]+|[0-9]+)(?![a-zA-Z0-9_.])",q)
    if len(tokens)!=1 or not any(x in q for x in ("정수","숫자","비트열")):return labels
    token=tokens[0]
    def matches(triple):
        kind,t,value=triple
        return kind=="상수" and (t=="정수" or t.startswith("bits<")) and value==token
    return [terms.NONE,*(x for x in labels[1:]if matches(json.loads(x)))]
def panel(v,q,arm):
    items=options(v,q,arm)
    return key(wire([v.stamp,q,items])),items
def request(i,arm,model,seed):
    name,q=CASES[i];v=view(name)
    stamp,items=panel(v,q,arm)
    with patch.multiple(terms,CASES=CASES,view=view,menu=lambda x:items):
        req=terms.request(i,"terms",model,seed)
    user=req["messages"][1];data=json.loads(user["content"])
    assert data["key"]==v.stamp
    data["key"]=stamp;user["content"]=wire(data)
    return req
def resolve(v,q,arm,stamp,raw):
    expected,items=panel(v,q,arm)
    check(stamp==expected and type(raw)is str and len(raw)<=256)
    d=json.loads(raw,object_pairs_hook=unique)
    check(type(d)is dict and set(d)=={"pick"}and type(d["pick"])is int)
    n=d["pick"];check(0<=n<len(items))
    full_index=terms.menu(v).index(items[n])
    return terms.resolve(v,v.stamp,wire(dict(pick=full_index)))
def collect(live=False):
    def source(p):return digest(OUT/"operand-view.json" if p==OUT/"lookup.json"else p)
    with patch.multiple(shared,CASES=CASES,OUT=OUT,digest=source,GOLD_FILE=Path(__file__).with_name("wire_expected.py")):
        return shared.collect(live,arms=ARMS,make=request,folder="wire-menu")
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    print("PASS",len(collect("--live"in sys.argv)))
