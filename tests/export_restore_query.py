"""A local map of verified Omnis results. The browser runs no uploaded code."""
from test_restore_query import get, OUT, read, run, IMAGE, rq, view, exact, wire, digest, ROOT, json, record
from trial_restore_query import MODELS, SEEDS, ARMS
from itertools import product

PAGE=OUT/"OMNIS_조건으로찾기.html"
TEMPLATE=ROOT/"tests/restore_query.html"
def build():
    order=view("orders")
    samples={}
    for side,field in product(["왼쪽","오른쪽"],["수량","포장","상품"]):
        spec=wire(dict(찾기=[exact(field,**{side:1})]))
        response=run(IMAGE,*rq.arguments(order,order.key,spec))
        chosen=rq.selection(order,order.key,response)
        assert bool(chosen)==(side=="오른쪽")
        code=".".join(map(str,chosen))
        example=read("restore-files")["programs"][code]
        if chosen:assert example["sha256"]==read("restore")["cases"]["orders"]["sets"][code]["candidate"]
        samples[side+field]=dict(example=example,reply=response,number=code)
    s=get("scores")
    trials=[]
    for r,p in zip(s["trials"],get("projection")["items"],strict=True):
        assert p["key"]==[r["index"],r["arm"],r["model"],r["seed"]]
        trials.append([r["index"],r["arm"],r["model"],r["seed"],r["outcome"],r["reply"]["answer"],r["picked"],
                       r["reply"]["input"]+r["reply"]["output"],p["full"]["o200k_base"],p["chosen"]["o200k_base"]])
    tasks=get("checks")["direct"]
    for t in tasks:
        t["changes"]=[str(x["number"])+"번 · "+x["input"]["name"]+" · 왼쪽 "+str(x["left"])+" · "+
                       str(x["input"]["value"][1])+" → "+str(x["restore"][1]) for x in view(t["tag"]).rows()]
    return dict(samples=samples,trials=trials,tasks=tasks,arms=ARMS,choices=list(product(MODELS,SEEDS)),
                totals=[s["summary"][a]["both"] for a in ARMS],counts=get("projection")["overall"]["o200k_base"])

def render(data):
    return TEMPLATE.read_text(encoding="utf8").replace("/*RESULTS*/",wire(data).replace("<",r"\u003c")).encode()

if __name__=="__main__":
    PAGE.write_bytes(render(build()))
    print(PAGE,digest(PAGE))
