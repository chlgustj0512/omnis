"""Four-way, offline comparison of verified local trials. Never execute replies."""
import args_release as rel
rel.setup()
from test_build_routes import read,tools,Path,json,digest,ROOT,save
from trial_arguments import MODELS,ARMS,SEEDS,QUESTIONS,request
PATH=rel.OUT/"OMNIS_입력되돌리기.html"

def render():
    data=[read("argument-model"+s) for s in ("","-clean")]
    assert all(d["toolSha256"]==tools() for d in data)
    modes=("named","columns")
    table={}
    for idx,g in enumerate(data):
        for r in g["trials"]:
            i,m,s,a=(r[k] for k in ("index","model","seed","arm"))
            tag,q=QUESTIONS[i]
            entry=table.setdefault((i,m,s),dict(index=i,title=q,model=m,seed=s,tag=tag,
                                expected=r["expected"],trials={}))
            assert r["expected"]==entry["expected"]
            messages=request(i,a,m,s,omit=bool(idx))["messages"]
            k=str(idx)+a
            assert k not in entry["trials"]
            entry["trials"][k]=dict(messages=messages,**{name:r[name] for name in
                    ("reply","outcome","picked","tokens","reduced","candidate","commands","approval")})
    assert len(table)==48 and all(len(e["trials"])==4 for e in table.values())
    obj=dict(rows=[table[i,m,s] for i in range(len(QUESTIONS)) for m in MODELS for s in SEEDS],
             total=[group["summary"] for group in data])
    base=Path(__file__).with_name("slot_local.html").read_text(encoding="utf8")
    css=base.split("<style>")[1].split("</style>")[0]
    page=Path(__file__).with_name("argument_history.html").read_text(encoding="utf8")
    return page.replace("/*STYLE*/",css).replace("/*DATA*/",json.dumps(obj,ensure_ascii=False,separators=(",",":")).replace("<",r"\u003c"))

if __name__=="__main__":
    PATH.write_bytes(render().encode())
    print(PATH.name,digest(PATH))
