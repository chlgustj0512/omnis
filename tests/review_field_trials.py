
"""Recount the actual local model logs. Recompose tool transcripts separately,
with and without exposing local receipts. Never dispatch raw model strings."""
from statistics import median
from trial_field_routes import trial,model_trials,MODELS,OUT,ROOT,STYLES,SIZES,wire,tools,digest,json,tempfile,Path
from review_field_copies import (Counts,fixture,LABELS,review_field,TOOL,revision,answer,ok,QUERY,queries)
from test_write_history import refuse

def totals(rows):
    n=len(rows);good=sum(r["correct"] for r in rows)
    edits=sum(r["approved"] for r in rows)
    result=dict(tasks=n,first=sum(r["firstCorrect"] for r in rows),correct=good,
                wrong=n-good,edits=edits,retries=sum(r["retries"] for r in rows),
                modelMs=round(sum(r["ms"] for r in rows),2),medianMs=round(median(r["ms"] for r in rows),2),
                input=sum(r["input"] for r in rows),output=sum(r["output"] for r in rows))
    def metric(total):
        return dict(total=total,perSuccess=round(total/good,2) if good else None,
                    perEdit=round(total/edits,2) if edits else None)
    result["reported"]=metric(result["input"]+result["output"])
    for key in ("allEvents","modelWire","localOnly","visible"):
        result[key]={enc:metric(sum(r[key][enc] for r in rows)) for enc in rows[0][key]}
    return result

def record(m,r,cost,count):
    n,index,style,seed=r["key"]
    case=cost["cases"][str(n)]
    trace=case[str(index if index<3 else 0)][style]["events"]
    queries=trace[:2]
    # Attach the separately authorized verified edit only after a matching answer.
    suffix=trace[2:] if r["approved"] else [{"decision":"hold" if r["correct"] else "rejected"}]
    if r["approved"]:
        assert suffix[0]["reviewed"]==case["options"][LABELS[index]][0]
        assert json.loads(suffix[-1]["reply"])==answer(index)
    calls=[]
    for attempt in r["attempts"]:
        calls.append(dict(request=dict(model=m,options={**model_trials.OPTIONS,"seed":attempt["seed"]},
                                       format=attempt["schema"],messages=attempt["messages"],stream=False,keep_alive="5m"),
                          answer=attempt["response"]["answer"]))
    responses=[a["response"] for a in r["attempts"]]
    return dict(key=r["key"],firstCorrect=r["firstCorrect"],correct=r["correct"],approved=r["approved"],
                retries=len(calls)-1,input=sum(v["input"] for v in responses),output=sum(v["output"] for v in responses),
                ms=round(sum(v["ms"] for v in responses),2),
                modelWire=count(wire(calls)),allEvents=count(wire([*queries,*calls,*suffix])),
                localOnly=count(wire([*queries,*suffix])),visible=count(calls[0]["request"]["messages"][-1]["content"]))

def groups(rows):
    return {mode:{group:totals([row for row in rows if row["key"][2]==mode and include(row["key"][1])])
                  for group,include in (("all",lambda i:True),("change",lambda i:i<3),("hold",lambda i:i>=3))}
            for mode in STYLES}

def replay(data,cost):
    # Re-apply each authorized decision to a fresh temp destination. Reference
    # approvals belong to the fixture, never derive them from returned numbers.
    successes=blocks=holds=0
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        for n in SIZES:
            p,_,tag,order,roots=fixture(w,n);rev=revision(p);sha=digest(p)
            proof=cost["cases"][str(n)]
            assert proof["sha256"]==sha
            for model,entries in data.items():
                for row in entries:
                    size,index,style,seed=row["key"]
                    if size!=n:continue
                    pick=row["attempts"][-1]["choice"]
                    accepted=roots[LABELS[index]][0] if index<3 else None
                    if pick not in ("0","1","2"):
                        assert not row["approved"]
                        if row["correct"]:holds+=1
                        else:blocks+=1
                        continue
                    selected=list(roots.values())[int(pick)]
                    def respond(menu,schema):
                        last=row["attempts"][-1]
                        assert last["schema"]==schema
                        assert json.loads(last["messages"][1]["content"])["후보"]==menu
                        return last["response"]["answer"]
                    def resolve():
                        return review_field(TOOL,p,rev,"주함수","주문","배송비",into="접수",value=3500,
                                            scope="statement",destination_id=(roots[LABELS[index]][1] if style=="field" else selected[1]),
                                            ask=respond if style=="field" else None)
                    if not row["approved"] and style=="field":
                        assert index<3
                        refuse(resolve);blocks+=1;continue
                    review=resolve()
                    approval=dict(statement=accepted,revision=rev,scope="statement")
                    if not row["approved"]:
                        refuse(review.confirmed,**approval);blocks+=1;continue
                    dest=w/f"{successes}.ons";image=dest.with_suffix(".obc")
                    args=review.confirmed(**approval).arguments(dest)
                    stamp=ok(TOOL,"edit-members",*args).decode().strip()
                    assert json.loads(ok(TOOL,"verify-members",*args))==dict(verified=True,revision=stamp,count=1)
                    ok(TOOL,"build",dest,image);ok(TOOL,"check",image)
                    assert json.loads(ok(TOOL,"run",image))==answer(index)
                    assert digest(dest)==proof[str(index)]["images"][0]
                    successes+=1
            assert sha==digest(p)
    return dict(edits=successes,unresolved=blocks,holds=holds)

def main():
    count=Counts();cost=json.loads((OUT/"cost.json").read_bytes())
    data=trial(True)
    results={};combined=[]
    for m,log in data.items():
        rows=[record(m,r,cost,count) for r in log]
        combined+=rows
        results[m]=dict(measurements=rows,summary=groups(rows))
    result=dict(toolSha256=tools(),byModel=results,combined=groups(combined),
                sizes={n:groups([r for r in combined if r["key"][0]==n]) for n in SIZES},
                replay=replay(data,cost))
    (OUT/"trials.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print(result["replay"])
    for k,v in result["combined"].items():
        print(k,v["all"]["reported"],v["all"]["allEvents"]["o200k_base"],v["change"]["reported"])
if __name__=="__main__":main()
