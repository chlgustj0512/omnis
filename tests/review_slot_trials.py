"""Score an immutable set of replies with independent answers and rebuilt candidate files."""
from trial_launch_slot import (ROOT,OUT,RESULT,collect,MODELS,SEEDS,QUESTIONS,ARMS,model_trials,SCHEMA,
                               messages,read,digest,json,tools,wire,sha,rows)
from test_launch_slot import source,open_case,Selection,select,TOOL,Counts,refuse,tempfile,Path,packed
from slot_pick import panel,grouped
from statistics import median
import sys

# Evaluation only. No access to this key in the model requests.
EXPECTED=(1,2,0,1,2,3,0,1,2,3,4,0)

def summarize(items):
    success=sum(i["outcome"]=="edited" for i in items)
    total={k:sum(i["tokens"][k] for i in items) for k in items[0]["tokens"]}
    return dict(edits=success,editTasks=sum(i["expected"]>0 for i in items),
                holds=sum(i["outcome"]=="correctHold" for i in items),
                holdTasks=sum(i["expected"]==0 for i in items),
                wrong=sum(i["outcome"]=="denied" for i in items),
                missed=sum(i["outcome"]=="miss" for i in items),
                invalid=sum(i["outcome"]=="invalid" for i in items),
                total=total,perEdit={k:round(v/success,2) if success else None for k,v in total.items()},
                modelInput=sum(i["reply"]["input"] for i in items),
                modelOutput=sum(i["reply"]["output"] for i in items),
                medianModelMs=median(i["reply"]["ms"] for i in items))

def evaluate(w):
    records=collect()
    assert len(records)==len(set((r["model"],*r["key"]) for r in records))==96
    cases=read("slots")["cases"]
    count=Counts();items=[];blocked=0
    for n,m,op in ((3,2,"task.start"),(24,3,"task.scope"),(97,4,"작업.시작")):
        tag=f"list{n}"
        p,_,log,_,_=open_case(w/tag,tag,source(n,m,op))
        base=p.read_bytes()
        tabs=[];refs={};common=None
        for k in range(1,m+1):
            trace=cases[f"{n}-{k}"]["traces"]["direct"]
            opts=trace[0]["open"].copy()
            click=opts["selection"].copy()
            selection=Selection(**click);del click["slot"]
            opening={**opts,"selection":click}
            if common is None:common=opening
            assert opening==common
            del opts["scope"]
            v=select(TOOL,p,log,**{**opts,"selection":selection})
            assert v.preview()==trace[1]["preview"]
            tabs.append(v)
            d=w/tag/str(k);d.mkdir()
            candidate=packed(d,tag,source(n,m,op,k)).read_bytes()
            assert sha(candidate)==trace[-1]["candidate"]
            refs[k]=candidate
        tabs=tuple(tabs)
        book=panel(tabs)
        retained={**common,"key":book.key}
        assert "slot" not in retained["selection"]
        for msg in ('{}','{"pick":true}','{"pick":"1"}','{"pick":1.0}','{"pick":1,"pick":2}',
                    '{"pick":1,"approve":true}','[]','{"pick":-1}','{"pick":99}',None):
            refuse(book.propose,key=book.key,reply=msg);blocked+=1
        refuse(book.propose,key="0"*64,reply='{"pick":1}');blocked+=1
        refuse(panel,tabs[::-1]);blocked+=1
        table=tabs[0].menu()
        assert [dict(zip(table["fields"],r,strict=True)) for r in table["rows"]]==rows(cases,n)
        for row in records:
            model=row["model"];i,arm,s=row["key"]
            if QUESTIONS[i][0]!=n:continue
            expected=EXPECTED[i];reply=row["reply"]
            prompt=messages(cases,i,arm)
            assert json.loads(prompt[1]["content"])["menu"]==(rows(cases,n) if arm=="rows" else grouped(rows(cases,n)))
            request=dict(model=model,options={**model_trials.OPTIONS,"seed":s},format=SCHEMA,
                         messages=prompt,stream=False,keep_alive="5m")
            trace=[dict(open=retained),dict(request=request,answer=reply["answer"])]
            try:choice=book.propose(key=book.key,reply=reply["answer"])
            except ValueError:choice=-1
            if choice>0:
                proposal=tabs[choice-1]
                trace.extend([dict(key=book.key,slot=choice),dict(preview=proposal.preview())])
                if expected>0:approved=cases[f"{n}-{expected}"]["traces"]["direct"][-2]["approve"]
                if choice==expected:
                    raw=proposal.confirm(**approved)
                    assert raw==refs[choice]
                    trace.extend([dict(approve=approved),dict(candidate=sha(raw),build="checked")])
                    status="edited"
                else:
                    if expected:refuse(proposal.confirm,**approved)
                    trace.append(dict(denied="다른 호출" if expected else "대상 미정"))
                    status="denied"
            else:
                status="invalid" if choice<0 else "miss" if expected else "correctHold"
                trace.append(dict(hold="형식 오류" if choice<0 else "보류"))
            assert p.read_bytes()==base
            items.append(dict(model=model,arm=arm,seed=s,question=i,expected=expected,chosen=choice,
                              outcome=status,trace=trace,reply=reply,tokens=count(wire(trace))))
    assert len(items)==96 and blocked==36
    summary={}
    for arm in ARMS:
        group=[r for r in items if r["arm"]==arm]
        assert len(group)==48
        summary[arm]={k:summarize([r for r in group if k=="both" or r["model"]==k]) for k in ("both",*MODELS)}
    return dict(toolSha256=tools(),modelCalls=len(items),guards=blocked,summary=summary,trials=items)

def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        result=evaluate(Path(folder))
    p=RESULT/"analysis.json";f=RESULT/"verification.json"
    if "--record" in sys.argv:
        data=wire(result).encode()
        if p.exists():assert p.read_bytes()==data
        else:p.write_bytes(data)
    assert json.loads(p.read_bytes())==result
    files=[p,OUT/"slots.json",OUT/"verification.json",ROOT/"tests/trial_launch_slot.py",
           ROOT/"tests/review_slot_trials.py",ROOT/"experiments/ai_view/slot_pick.py",
           ROOT/"experiments/ai_view/launch_slot.py",ROOT/"experiments/ai_view/launch_edit.py",
           *sorted(RESULT.glob("*/config.json")),*sorted(RESULT.glob("*/replies.jsonl"))]
    receipt=dict(toolSha256=tools(),modelCalls=96,files={q.relative_to(ROOT).as_posix():digest(q) for q in files})
    if "--record" in sys.argv:
        if f.exists():assert json.loads(f.read_bytes())==receipt
        else:f.write_bytes(wire(receipt).encode())
    assert json.loads(f.read_bytes())==receipt
    for arm,record in result["summary"].items():print(arm,record["both"])
    print("PASS",len(files),"files, 96 replies and 36 refusals")
if __name__=="__main__":main()
