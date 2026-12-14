"""Only development tasks. Charge neither the diagnostic nor its replies to the main trial."""
from intent_lab import *
DIAG=OUT/"order.jsonl"
QUEST=(DEVQ,"퇴근 요금에서 인원당 거리마다 27원을 31원으로 올려 주세요.")
def test(live=False):
    prev=read(old.PROTOCOL)
    assert not live or not DIAG.exists()
    lines=[]if live else [json.loads(s)for s in DIAG.read_bytes().splitlines()]
    c=development();meta=lab.book(c)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w:
        p=Path(w)/"dev";build(p,c)
        index=ui.discover(meta,go("literals",*flags(p),"--context",1,128))
        def run(tags):
            rows=[]
            for m in MODELS:
                if live:
                    assert prev["models"][m]==tags[m]
                    driver.model_trials.api("/api/generate",dict(model=m,prompt="",stream=False,keep_alive="5m",options=prev["options"]))
                for arm in ARMS:
                    for j,q in enumerate(QUEST):
                        for rev in (bool(j),not j):
                            msg,schema,choices=messages(q,meta,index,arm,rev)
                            r=driver.captured(msg,lab.SEED,m,schema)if live else lines[len(rows)]["reply"]
                            assert sha256(driver.payload(m,schema,msg)).hexdigest()==r["requestHash"]
                            if arm=="number":
                                parsed=driver.app.parse(r["answer"],list(choices)+list(lab.QUESTIONS))
                                key=parsed["tool"] if parsed else "invalid"
                                decision=list(choices[key]) if key in choices else key
                            else:
                                v=ui.interpret(q,meta,index,IMAGE,go,r["answer"])
                                decision=[v["role"],v["rule"]]if v["status"]=="intent"else v["reason"]
                            row=dict(model=m,arm=arm,task=j,reverse=rev,decision=decision,reply=r)
                            if live:
                                with DIAG.open("ab")as f:f.write(wire(row).encode()+b"\n")
                            rows.append(row)
            assert live or rows==lines
            return {a:[rows[i]["decision"]!=rows[i+1]["decision"] for i in range(0,len(rows),2)if rows[i]["arm"]==a]for a in ARMS}
        if live:
            with driver.old.server() as tags:return run(tags)
        return run(None)
if __name__=="__main__":
    assert __debug__
    result=test("--live"in sys.argv)
    if "--record"in sys.argv:save("order",result)
    assert result==read(OUT/"order.json")
    print(result)
