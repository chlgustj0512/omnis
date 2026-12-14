"""Generate a local-only explorer from the task and projection results."""
from review_restore_columns import OUT,ROOT,QUESTIONS,MODELS,ARMS,SEEDS,request,wire,get,digest,save,json
from itertools import product
PAGE=OUT/"OMNIS_AI검토표.html"
TEMPLATE=ROOT/"tests/restore_columns.html"

def data():
    scored=get("scores");p=get("projection")
    pairs=[]
    for i,m,s in product(range(len(QUESTIONS)),MODELS,SEEDS):
        r=dict(index=i,model=m,seed=s,question=QUESTIONS[i][1],views=[])
        for a in ARMS:
            v=next(t for t in scored["trials"] if (t["index"],t["model"],t["seed"],t["arm"])==(i,m,s,a))
            msg=request(i,a,m,s)["messages"][1]["content"]
            assert len(v["commands"])>0 and bool(v["candidate"])==(v["outcome"]=="edited")
            r["views"].append(dict(content=msg,answer=v["reply"]["answer"],outcome=v["outcome"],
                expected=v["expected"],picked=v["picked"],tokens=v["reply"]["input"]+v["reply"]["output"],
                audit=v["tokens"]["o200k_base"],calls=len(v["commands"]),candidate=v["candidate"]))
        assert r["views"][0]["expected"]==r["views"][1]["expected"]
        pairs.append(r)
    assert len(pairs)==48
    return dict(pairs=pairs,models=MODELS,seeds=SEEDS,totals=p["totals"],cost=get("cost")["summary"],
                summary=[scored["summary"][a] for a in ARMS],records=p["records"],refused=p["refused"])

def render(d):
    return TEMPLATE.read_text(encoding="utf8").replace("/*DATA*/",wire(d).replace("<",r"\u003c")).encode()

if __name__=="__main__":
    d=data()
    PAGE.write_bytes(render(d))
    print(digest(PAGE))
