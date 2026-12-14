"""Post-hoc crossover on both frozen response streams. Not new trial observations."""
from trial_quantities import *
from hashlib import sha256
def crossover():
    cfg,cs=inspect_suite()
    data=[json.loads(s)for s in LOG.read_bytes().splitlines()]
    assert report(data,cfg,cs)==read(OUT/"trial.json")
    pairs={(r["model"],r["arm"],r["index"]):r for r in data if r["turns"]}
    checks=[]
    for (model,arm,i),r in pairs.items():
        other="quote" if arm=="quote-units" else "quote-units"
        paired=pairs[model,other,i]
        reply=r["turns"][0]["reply"]
        def replay(messages,schema,j):
            assert j==0 and sha256(driver.payload(model,schema,messages)).hexdigest()==reply["requestHash"]
            return reply
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as tmp:
            x=episode(BASE/str(i),Path(tmp),cs[i],other,model,replay)
        assert x["turns"]==r["turns"]
        if paired["turns"][0]["reply"]["answer"]==reply["answer"]:
            assert (x["check"],x["status"],x["result"])==(paired["check"],paired["status"],paired["result"])
        variants={arm:r,other:x}
        checks.append(dict(model=model,source=arm,index=i,group=cs[i]["group"],
            answer=reply["answer"],compared={k:dict(complete=v["check"]["complete"],saved=v["check"]["saved"],
            status=v["status"],reason=v["result"].get("reason"))for k,v in variants.items()}))
    groups={}
    for model in MODELS:
        groups[model]={}
        for source in ARMS[2:]:
            rows=[v for v in checks if v["model"]==model and v["source"]==source and v["group"]=="open"]
            assert len(rows)==GROUPS["open"]
            groups[model][source]={k:dict(hits=sorted(r["index"]for r in rows if r["compared"][k]["complete"]),
                wrong=sorted(r["index"]for r in rows if r["compared"][k]["saved"]and not r["compared"][k]["complete"]))
                for k in ARMS[2:]}
    return dict(log=digest(LOG),newModelCalls=0,groups=groups,checks=checks)
if __name__=="__main__":
    assert __debug__
    result=crossover()
    if "--record"in sys.argv:driver.sealed(OUT/"crossover.json",result)
    assert result==read(OUT/"crossover.json")
    print("PASS",len(result["checks"]),result["groups"])
