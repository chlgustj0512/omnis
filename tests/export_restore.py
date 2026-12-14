"""Bundle a fully offline explorer. Every offered ONS file comes from the native editor."""
import undo_release as rel
rel.setup()
from test_argument_restore import (ROOT,OUT,TOOL,Path,wire,json,read,save,tools,call,ok,digest,sha,
                                   tempfile,restore_expected)
from trial_restore import QUESTIONS,MODELS,SEEDS,ARMS,request
from base64 import b64encode
PATH=OUT/"OMNIS_선택복구.html"
def programs(w):
    programs={}
    tested=read("restore")["cases"]["orders"]
    panel=tested["panel"]
    p=OUT/"두주문.ons";q=OUT/"바꾼주문.ons"
    base=[p,panel["menu"]["before"],q,panel["menu"]["current"],panel["key"]]
    assert call(TOOL,"diff-args",*base[:4])==panel
    for k in ["",*tested["sets"]]:
        selected=[int(v) for v in k.split(".")] if k else []
        if k:
            d=w/k;d.mkdir();candidate=d/"candidate.ons"
            plan=tested["sets"][k]["plan"]
            args=[*base,candidate,plan["ticket"],*map(str,selected)]
            rev=ok(TOOL,"undo-args",*args).decode().strip()
            assert rev==plan["plan"]["revision"] and call(TOOL,"verify-undo",*args)==dict(verified=True,revision=rev,count=len(selected))
            assert digest(candidate)==tested["sets"][k]["candidate"]
            assert candidate.read_bytes()==restore_expected(base,panel,selected)
        else:
            d=w/"same";d.mkdir();candidate=d/"candidate.ons"
            candidate.write_bytes(q.read_bytes())
        obc=d/"run.obc"
        ok(TOOL,"build",candidate,obc)
        if k:assert digest(obc)==tested["sets"][k]["image"]
        value=ok(TOOL,"run",obc).decode().strip()
        item="우유" if 3 in selected else "차"
        n=2 if 2 in selected else 3
        wrap=1 not in selected
        price=2000*n+500*wrap
        assert value==('[주문표(상품: "우유", 수량: 2, 포장: 거짓, 금액: 4000), '+
            f'주문표(상품: "{item}", 수량: {n}, 포장: {"참" if wrap else "거짓"}, 금액: {price})]')
        programs[k]=dict(item=item,n=n,wrap=wrap,price=price,result=value,sha256=digest(candidate),
                         revision=json.loads(candidate.read_bytes())["revision"],
                         bytes=b64encode(candidate.read_bytes()).decode("ascii"))
    assert programs["1.2.3"]["sha256"]==digest(p) and programs[""]["sha256"]==digest(q)
    assert len(programs)==len({v["sha256"] for v in programs.values()})==8
    return programs
def render(data):
    results=read("selection")
    assert tools()==results["toolSha256"]==data["toolSha256"]
    trials={}
    for r in results["trials"]:
        i,m,s,a=(r[k] for k in ("index","model","seed","arm"))
        entry=trials.setdefault((i,m,s),dict(i=i,question=QUESTIONS[i][1],model=m,seed=s,expected=r["expected"]))
        assert a not in entry and entry["expected"]==r["expected"]
        messages=request(i,a,m,s)["messages"]
        entry[a]=dict(**{k:r[k] for k in ("outcome","picked","reply","candidate","tokens","approval")},messages=messages)
    pairs=[trials[i,m,s] for i in range(len(QUESTIONS)) for m in MODELS for s in SEEDS]
    assert len(pairs)==48 and all(set(ARMS)<=row.keys() for row in pairs)
    payload=dict(programs=data["programs"],summary=results["summary"],pairs=pairs)
    template=Path(__file__).with_name("restore.html").read_text(encoding="utf8")
    return template.replace("/*OMNIS*/",wire(payload).replace("<",r"\u003c"))

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as d:data=dict(toolSha256=tools(),programs=programs(Path(d)))
    save("restore-files",data)
    PATH.write_bytes(render(data).encode())
    print("PASS",len(data["programs"]),digest(PATH))
