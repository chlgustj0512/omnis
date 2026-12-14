
"""Same two local models, tasks, function sizes, candidate metadata and retry protocol.
The AST destination view is byte-identical, so reuse the observed responses there."""
from trial_field_routes import (OUT,tools,SIZES,LABELS,MODELS,json,wire,model_trials,TASKS,RULE,SCHEMA,
                               server,collect,trial,run_one,argparse)
from review_field_copies import Counts
from statistics import median
HERE=OUT/"python"
STYLES=("plain","typed")

def inputs():
    control=json.loads((OUT/"controls.json").read_bytes())
    base=json.loads((OUT/"requests.json").read_bytes())
    cases={}
    for n,program in control["cases"].items():
        view=base["cases"][n]
        data=cases[n]=dict(order=view["order"])
        for k in STYLES:
            fields=program[k]["targets"]
            assert list(fields)==[LABELS[i] for i in data["order"]]
            menu=[dict(번호=str(i),위치=str(num),**{"현재 연결":"기본비","동작":"대입","반복문 안":False})
                  for i,num in enumerate(fields.values())]
            data[k]={"후보":menu,"함수":program[k]["deps"].strip()}
            direct={"후보":[{"번호":str(i),"배송비가 전달되는 곳":name} for i,name in enumerate(fields)]}
            assert wire(direct)==wire(view["field"])
            data["field"]=direct
    HERE.mkdir(exist_ok=True)
    target=HERE/"requests.json"
    config=dict(toolSha256=tools(),rule=RULE,tasks=TASKS,schema=SCHEMA,cases=cases)
    if target.exists():assert json.loads(target.read_bytes())==config
    else:target.write_bytes(wire(config).encode())
    return cases

def summary(rows):
    first=sum(r["firstCorrect"] for r in rows)
    good=sum(r["correct"] for r in rows)
    retries=sum(len(r["attempts"])-1 for r in rows)
    total=sum(a["response"]["input"]+a["response"]["output"] for r in rows for a in r["attempts"])
    return dict(tasks=len(rows),first=first,correct=good,retries=retries,reported=total,
                perSuccess=round(total/good,2) if good else None,
                medianMs=round(median(sum(v["response"]["ms"] for v in r["attempts"]) for r in rows),2))

def main(replay):
    cases=inputs()
    prior=trial(True)
    if not replay:
        with server() as tags:
            for m in MODELS:
                assert tags[m]==json.loads((OUT/"models"/m.replace(":","-")/"config.json").read_bytes())["modelDigest"]
                collect(m,tags[m],cases,False,root=HERE,styles=STYLES)
                model_trials.api("/api/generate",{"model":m,"keep_alive":0})
    result=dict(toolSha256=tools(),models={},calls=0)
    for m in MODELS:
        logs=collect(m,None,cases,True,root=HERE,styles=STYLES)
        result["calls"]+=sum(len(row["attempts"]) for row in logs)
        for r in prior[m]:
            if r["key"][2]=="field":
                assert run_one(r["key"],cases,m,r)==r
                logs.append(r)
        report={}
        for k in (*STYLES,"field"):
            group=[r for r in logs if r['key'][2]==k]
            assert len(group)==30
            report[k]=dict(all=summary(group),change=summary([r for r in group if r["key"][1]<3]),
                            hold=summary([r for r in group if r["key"][1]>=3]))
            print(m,k,report[k]["change"],flush=True)
        result["models"][m]=report
    (HERE/"summary.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--replay",action="store_true")
    main(p.parse_args().replay)
