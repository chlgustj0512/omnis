"""Re-score all three arms with the same independent reference files and approval check."""
EXPECTED=(2,1,2,0,2,1,3,0,2,4,3,0)

from trial_slot_query import (ROOT,RESULT,rel,prior,MODELS,ARMS,QUESTIONS,request,collect,slot_query,
                               tools,read,digest,json,sha,wire,sys)
from review_slot_trials import (source,open_case,Selection,select,TOOL,Counts,refuse,tempfile,Path,packed,panel,
                                summarize,rows,grouped)
import review_slot_trials as archive
from unittest.mock import patch
from dataclasses import replace
import launch_edit
from review_fold_file import sample

# The outcome and the reason are distinct. A wrong interpretation can still point at the same row.
INTENT=[("오른쪽",1),("왼쪽",1),("명령",17),("발급",1),("오른쪽",2),("명령",9),("왼쪽",3),
        ("명령",23),("오른쪽",3),("왼쪽",4),("명령",25),("읽음",0)]

def controls(tabs):
    book=panel(tabs)
    def ask(by,n):
        return slot_query.locate(tabs,key=book.key,reply=wire(dict(by=by,n=n)))
    size=len(tabs)
    for i,t in enumerate(tabs,1):
        assert ask("왼쪽",i)==ask("오른쪽",size+1-i)==ask("명령",t.preview()["command"])==i
    for by,n in (("읽음",0),("발급",1),("읽음",1),("발급",0),("보류",0),
                 ("명령",23),("왼쪽",0),("오른쪽",0),("오른쪽",size+1),("왼쪽",size+1)):
        assert ask(by,n)==0
    good=wire(dict(by="왼쪽",n=1))
    invalid=[None,"", "[]","null","{}","{"+" "*520+"}",'{"by":"명령","n":9,"n":17}',
             '{"by":"왼쪽","n":1,"approve":true}','{"by":"왼쪽","n":1,"key":"a"}',
             *[wire(dict(by="왼쪽",n=n)) for n in (None,True,1.0,"1",-1,{})],
             *[wire(dict(by=b,n=1)) for b in ("보류",False,None,"slot",[],"명령 ")]]
    for r in invalid:refuse(slot_query.locate,tabs,key=book.key,reply=r)
    refuse(slot_query.locate,tabs,key="0"*64,reply=good)
    refuse(slot_query.locate,tabs[::-1],key=book.key,reply=good)
    refuse(slot_query.locate,(tabs[0],)*size,key=book.key,reply=good)
    refuse(slot_query.locate,(replace(tabs[0],key="0"*64),*tabs[1:]),key=book.key,reply=good)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        v=tabs[0];p=Path(folder)/"changed.ons";p.write_bytes(v.package+b" ")
        refuse(slot_query.locate,tuple(replace(t,origin=p) for t in tabs),key=book.key,reply=good)
    return dict(rejected=len(invalid)+5,held=10,resolved=size*3)

def archived(w):
    old=json.loads((prior.RESULT/"verification.json").read_bytes())
    assert old["modelCalls"]==96
    for name,h in old["files"].items():assert digest(ROOT/name)==h,name
    base=json.loads((prior.RESULT/"analysis.json").read_bytes())
    # Bind the exact prior request bodies and recorded replies to the current compiler.
    data=[dict(model=r["model"],key=(r["question"],r["arm"],r["seed"]),reply=r["reply"]) for r in base["trials"]]
    with patch.object(archive,"collect",return_value=data):
        replay=archive.evaluate(w)
    assert replay=={**base,"toolSha256":tools()}
    return dict(replayed=96,guards=replay["guards"],source=digest(prior.RESULT/"analysis.json"))

def evaluate(w):
    records=collect()
    assert len(records)==len(set((r["model"],*r["key"]) for r in records))==144
    cases=read("slots")["cases"]
    count=Counts();items=[];guards={}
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
        guards[n]=controls(tabs)
        table=tabs[0].menu()
        assert [dict(zip(table["fields"],r,strict=True)) for r in table["rows"]]==rows(cases,n)
        for row in records:
            model=row["model"];i,arm,s=row["key"]
            if QUESTIONS[i][0]!=n:continue
            expected=EXPECTED[i];reply=row["reply"]
            req=request(cases,i,arm,model,s)
            body=json.loads(req["messages"][1]["content"])
            assert body["request"]==QUESTIONS[i][1]
            if arm=="query":
                assert set(body)=={"request"}
                by,number=INTENT[i]
                assert slot_query.locate(tabs,key=book.key,reply=wire(dict(by=by,n=number)))==expected
            else:assert body["menu"]==(rows(cases,n) if arm=="rows" else grouped(rows(cases,n)))
            trace=[dict(open=retained),dict(request=req,answer=reply["answer"])]
            intent=None
            try:
                if arm=="query":
                    choice=slot_query.locate(tabs,key=book.key,reply=reply["answer"])
                    obj=json.loads(reply["answer"])
                    intent=(obj["by"],obj["n"])==INTENT[i]
                else:choice=book.propose(key=book.key,reply=reply["answer"])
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
                              outcome=status,trace=trace,reply=reply,tokens=count(wire(trace)),intentMatched=intent))
    assert len(items)==144
    summary={}
    for arm in ARMS:
        group=[r for r in items if r["arm"]==arm]
        assert len(group)==48
        summary[arm]={k:summarize([r for r in group if k=="both" or r["model"]==k]) for k in ("both",*MODELS)}
    return dict(toolSha256=tools(),modelCalls=len(items),guards=guards,summary=summary,trials=items)

def main():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        older=w/"prior";older.mkdir()
        calls=[]
        def timed(tool,*args):
            rc,out,err,usage=sample([tool,*map(str,args)])
            assert not rc and not err
            calls.append(dict(cmd=args[0],**usage))
            return out
        with patch.object(launch_edit,"run",side_effect=timed):
            result=evaluate(w)
        result["previous"]=archived(older)
        commands=[]
        for n,m in ((3,2),(24,3),(97,4)):
            commands.extend(["build"]*m)
            for row in result["trials"]:
                if QUESTIONS[row["question"]][0]==n and row["outcome"]=="edited":
                    commands.extend(["replace-task-int","build"])
        assert [r["cmd"] for r in calls]==commands
        costs=RESULT/"costs.json"
        if "--record" in sys.argv and not costs.exists():
            costs.write_bytes(wire(dict(toolSha256=tools(),calls=calls)).encode())
        saved=json.loads(costs.read_bytes())
        assert tools()==saved["toolSha256"]
        assert [r["cmd"] for r in saved["calls"]]==commands
        assert all(v["ms"]>0 and v["peakWorkingSet"]>0 for v in saved["calls"])
    p=RESULT/"analysis.json";f=RESULT/"verification.json"
    def keep(p,data):
        raw=wire(data).encode()
        if "--record" in sys.argv and not p.exists():p.write_bytes(raw)
        assert p.read_bytes()==raw,p
    for arm,record in result["summary"].items():print(arm,record["both"])
    print(result["guards"])
    keep(p,result)
    files=[p,costs,RESULT/"controls.json",ROOT/"tests/slot_query_controls.py",rel.OUT/"slots.json",rel.OUT/"verification.json",prior.RESULT/"verification.json",
           ROOT/"tests/trial_slot_query.py",ROOT/"tests/review_slot_query.py",ROOT/"tests/review_slot_trials.py",
           ROOT/"tests/trial_launch_slot.py",ROOT/"tests/test_launch_slot.py",
           *[ROOT/"experiments/ai_view"/n for n in ("slot_query.py","slot_pick.py","launch_slot.py","launch_edit.py")],
           *sorted(RESULT.glob("*/config.json")),*sorted(RESULT.glob("*/replies.jsonl"))]
    keep(f,dict(toolSha256=tools(),modelCalls=144,replayed=96,files={q.relative_to(ROOT).as_posix():digest(q) for q in files}))
    print("PASS",len(files),"files, 144 new replies and 96 replayed")
if __name__=="__main__":main()
