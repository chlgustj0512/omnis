"""Re-serialize identical selections through both tested candidate builders.
No new decisions or extrapolated model responses are used."""
import json
from test_build_fills import OUT,FILES,STAGE,digest
from review_build_types import Counts
from trial_fill_choices import wire

def calculate():
    models=json.loads((OUT/"models.json").read_bytes())
    assert models["toolSha256"]=={n:digest(STAGE/n) for n in FILES}
    c=Counts()
    raw=[json.loads(line) for f in sorted(OUT.glob("models/*/trials.jsonl")) for line in f.read_bytes().splitlines()]
    assert len(raw)==72
    results={}
    for style in ("number","label"):
        rows=[x for x in raw if x["key"][2]==style]
        assert len(rows)==36
        active=[x for x in rows if x["expected"]!="hold"]
        yes=sum(x["correct"] for x in active)
        summary={"editsRequested":len(active),"correctEdits":yes,
                 "unnecessaryHolds":sum(x["action"]=="hold" for x in active),
                 "wrongTarget":sum(not x["correct"] and x["action"]!="hold" for x in active),
                 "correctHolds":sum(x["correct"] and x["expected"]=="hold" for x in rows)}
        assert len(active)==24 and yes+summary["unnecessaryHolds"]+summary["wrongTarget"]==len(active)
        for via in ("number","label"):
            records=[]
            for r in rows:
                template={k:r[k] for k in ("messages","schema","answer")}
                case=models["cases"][str(r["key"][0])]
                steps=case["outcomes"][r["action"]][via]["events"]
                tokens=c(wire([*case["initial"],template,*steps]))
                if style==via: assert tokens==r["transcript"]
                records.append(tokens)
            valid=sum(r["correct"] for r in rows)
            totals={enc:sum(x[enc] for x in records) for enc in records[0]}
            active_totals={enc:sum(x[enc] for r,x in zip(rows,records,strict=True) if r["expected"]!="hold") for enc in totals}
            summary[via]={"total":totals,"perCorrect":{k:round(v/valid,2) for k,v in totals.items()},
                          "perCorrectEdit":{k:round(v/yes,2) for k,v in active_totals.items()}}
        results[style]=summary
    return {"toolSha256":models["toolSha256"],"summary":results}

if __name__=="__main__":
    report=calculate()
    (OUT/"routes.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding="utf8")
    print(report["summary"])
