
"""Python control with the same visible model choices, local queries, review,
Git application, digest check and execution. Never run content from model output."""
from pathlib import Path
from statistics import median
import json,sys,tempfile
from review_field_controls import ROOT,OUT,Counts,SIZES,LABELS,tools,wire,python_control,answer,digest
from review_field_copies import sample
from trial_field_python import HERE,STYLES,inputs,collect,MODELS,trial,model_trials

def benchmark(count,params):
    data={}
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        for n in SIZES:
            key=str(n)
            data[key]={}
            for kind in STYLES:
                case=python_control(w,n,params[key]["order"],kind=="typed",count)
                p=w/"main.py"
                rows=data[key][kind]={}
                for i,label in enumerate(LABELS):
                    p.write_bytes(case["text"].encode())
                    before=digest(p)
                    change=case["edits"][label]
                    diff=w/"change.diff";diff.write_bytes(change["patch"].encode())
                    events=[dict(args=["python","AST","main.py",before],reply=params[key][kind]),
                            dict(reviewed=case["targets"][label],revision=before,scope="statement",value=3500)]
                    calls=[]
                    rc,raw,err,stats=sample(["git","-C",str(w),"-c","core.autocrlf=false","apply","--unidiff-zero","change.diff"])
                    assert not rc and not err and not raw and digest(p)==change["image"]
                    calls.append(stats)
                    events.extend([dict(args=["git","-c","core.autocrlf=false","apply","--unidiff-zero","change.diff"],
                                        patch=change["patch"],reply=""),
                                   dict(verified=True,sha256=digest(p))])
                    # Use a trusted regenerated program, checked above, independent of the saved log.
                    code="import main,json; print(json.dumps(main.주함수()))"
                    rc,raw,err,stats=sample([sys.executable,"-B","-X","utf8","-c",
                        "import sys; sys.path.insert(0,sys.argv[1]); "+code,w])
                    assert not rc and not err and json.loads(raw)==answer(i)
                    calls.append(stats)
                    events.append(dict(args=["python","-B","-X","utf8","-c",code],reply=raw.decode().strip()))
                    rows[label]=dict(events=events,calls=calls,ms=sum(r["ms"] for r in calls),
                                     peak=max(r["peakWorkingSet"] for r in calls),tokens=count(wire(events)))
    return data

def replay(count,data,params):
    omni=trial(True)
    records=[]
    for m in MODELS:
        rows=collect(m,None,params,True,root=HERE,styles=STYLES)
        for kind in STYLES:
            for r in [v for v in rows if v["key"][2]==kind]+[v for v in omni[m] if v["key"][2]=="field"]:
                n,i,style,seed=r["key"];n=str(n)
                trace=data[n][kind][LABELS[i] if i<3 else LABELS[0]]["events"]
                query=dict(args=trace[0]["args"],reply=params[n][style])
                calls=[dict(request=dict(model=m,options={**model_trials.OPTIONS,"seed":a["seed"]},
                                       format=a["schema"],messages=a["messages"],stream=False,keep_alive="5m"),
                          answer=a["response"]["answer"]) for a in r["attempts"]]
                if r["approved"]:
                    assert i<3 and params[n]["order"][int(r["attempts"][-1]["choice"])]==i
                    suffix=trace[1:]
                else:suffix=[{"decision":"hold" if r["correct"] else "rejected"}]
                records.append(dict(key=r["key"],model=m,version=kind,style=style,success=r["correct"],
                                    modelWire=count(wire(calls)),allEvents=count(wire([query,*calls,*suffix]))))
    groups={}
    for kind in STYLES:
        for style in (kind,"field"):
            for task,include in [("change",lambda i:i<3),("hold",lambda i:i>=3),("all",lambda i:True)]:
                rows=[r for r in records if r["version"]==kind and r["style"]==style and include(r["key"][1])]
                good=sum(r["success"] for r in rows)
                item=dict(tasks=len(rows),success=good)
                for k in ("modelWire","allEvents"):
                    item[k]={}
                    for enc in rows[0][k]:
                        amount=sum(r[k][enc] for r in rows)
                        item[k][enc]=dict(total=amount,perSuccess=round(amount/good,2) if good else None)
                groups[f"{kind}/{style}/{task}"]=item
    return records,groups

def main():
    count=Counts();params=inputs()
    data=benchmark(count,params)
    measures,groups=replay(count,data,params)
    result=dict(toolSha256=tools(),cases=data,measurements=measures,summary=groups)
    (HERE/"transcripts.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    for k,v in groups.items():
        if k.endswith("change"):print(k,v["success"],v["allEvents"]["o200k_base"],v["modelWire"]["o200k_base"])
if __name__=="__main__":main()
