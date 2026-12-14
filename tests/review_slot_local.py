"""Independent targets fixed before inference. A correct location alone is insufficient."""
EXPECTED=(1,2,2,0,2,1,3,0,3,3,4,0)
INTENT=(("왼쪽",1),("오른쪽",1),("명령",17),("발급",1),("왼쪽",2),("오른쪽",3),
        ("명령",25),("명령",24),("왼쪽",3),("오른쪽",2),("명령",33),("읽음",0))

import opt_release as rel
rel.setup()
import trial_slot_local as trial
import test_slot_intent as old
import slot_query_controls as controls
from test_slot_intent import (ROOT,source,open_case,Selection,select,TOOL,Counts,refuse,tempfile,Path,
                              packed,panel,tools,read,digest,json,sha,wire,patch,replace,launch_edit,Review,save)
from slot_local import LocalReview,seal
from review_slot_trials import summarize
from review_fold_file import sample

def audit(tabs,key,consent):
    def view(by,n):return LocalReview(Review(tabs,key,wire(dict(by=by,n=n))))
    first=view("왼쪽",1)
    card=first.proposal.preview()
    a={**consent,"by":"왼쪽","n":1,"key":card["site"]["key"]}
    sig=wire(first.receipt())
    n=0
    def no(f,*args,**kwargs):
        nonlocal n
        refuse(f,*args,**kwargs);n+=1
    with patch.object(launch_edit,"run",side_effect=AssertionError("invalid input ran a command")):
        for bad in (None,1,{},'null','[]','{}','{"review":true}',sig+' '*129,
                    '{"review":"abc","review":"abc"}',wire({"review":a["key"]}),wire({"review":key}),
                    wire({**first.receipt(),"approve":True}),wire(view("왼쪽",2).receipt())):
            no(first.expand,bad);no(first.confirm,bad,**a)
        for by,value in (("오른쪽",len(tabs)),("명령",a["command"]),("읽음",0),("발급",1),("보류",0)):
            other=view(by,value)
            no(other.expand,sig)
            no(other.confirm,wire(other.receipt()),**a)
        for k,v in (("path","1"),("new",8),("old",False),("slot",True),("key",key),("by","명령"),
                    ("n",1.0),("read",1),("command",0),("issued",0),("scope",""),("approve",True)):
            no(first.confirm,sig,**{**a,k:v})
        no(first.confirm,sig)
        hold=view("발급",1)
        card=hold.receipt()["review"]
        for change in ({"matches":True},{"by":"읽음"},{"site":{}},{"n":1.0},{"total":0}):
            no(hold.expand,wire(dict(review={**card,**change})))
        p=first.proposal
        for alt in (replace(p,views=tabs[::-1]),replace(p,key="0"*64),
                    replace(p,reply='{"by":"왼쪽","n":1,"approve":true}')):
            no(LocalReview(alt).confirm,sig,**a)
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
            bad=Path(folder)/"rev.ons";bad.write_bytes(tabs[0].package+b" ")
            stale=LocalReview(replace(p,views=tuple(replace(t,origin=bad) for t in tabs)))
            no(stale.expand,sig);no(stale.confirm,sig,**a)
    return n

def totals(items):
    out=summarize(items)
    count=out["edits"]
    out["exactIntent"]=sum(r["intentMatched"] for r in items)
    out["accidentalHolds"]=sum(r["outcome"]=="correctHold" and not r["intentMatched"] for r in items)
    out["wrongIntentSameSlot"]=sum(r["expected"] and r["chosen"]==r["expected"] and not r["intentMatched"] for r in items)
    out["modelPerEdit"]=round((out["modelInput"]+out["modelOutput"])/count,2) if count else None
    for key in ("expanded","alwaysSealed","requestTokens","commandTokens","contextTokens"):
        d={enc:sum(t[key][enc] for t in items) for enc in items[0][key]}
        out[key]=dict(total=d,perEdit={k:round(v/count,2) if count else None for k,v in d.items()})
    out["increases"]=sum(r["tokens"]["o200k_base"]>r["expanded"]["o200k_base"] for r in items)
    return out

def evaluate(w):
    cases=rel.prior("slots")["cases"]
    baseline=read("intent")
    assert baseline["trials"]==rel.prior("intent")["trials"]
    recorded=trial.collect()
    assert len(recorded)==len({(r["model"],*r["key"]) for r in recorded})==96
    count=Counts();items=[];replayed=[];blocked=0
    for n,m,op in ((3,2,"task.start"),(24,3,"task.scope"),(97,4,"작업.시작")):
        tag=f"list{n}"
        p,_,log,_,_=open_case(w/tag,tag,source(n,m,op))
        base=p.read_bytes()
        tabs=[];refs={};approvals={}
        for k in range(1,m+1):
            trace=cases[f"{n}-{k}"]["traces"]["direct"]
            opts=trace[0]["open"].copy();del opts["scope"]
            opts["selection"]=Selection(**opts["selection"])
            v=select(TOOL,p,log,**opts)
            assert v.preview()==trace[1]["preview"]
            tabs.append(v)
            d=w/tag/str(k);d.mkdir()
            refs[k]=packed(d,tag,source(n,m,op,k)).read_bytes()
            approvals[k]=trace[-2]["approve"]
            assert sha(refs[k])==trace[-1]["candidate"]
        tabs=tuple(tabs);book=panel(tabs)
        blocked+=audit(tabs,book.key,approvals[1])
        opening=None
        for r in baseline["trials"]:
            if old.QUESTIONS[r["question"]][0]!=n:continue
            full=r["trace"]
            assert full[0]["open"]["key"]==book.key
            if opening is None:opening=full[0]
            assert opening==full[0]
            local=LocalReview(Review(tabs,book.key,full[1]["answer"]))
            receipt=local.receipt()
            parts=local.expand(wire(receipt))
            short=full[:2]+[receipt]+full[2+len(parts):]
            assert wire(short[:2]+parts+short[3:])==wire(full) and count(wire(full))==r["tokens"]
            if r["outcome"]=="edited":
                assert local.confirm(wire(receipt),**short[-2]["approve"])==refs[r["expected"]]
            assert p.read_bytes()==base
            replayed.append(dict(question=r["question"],model=r["model"],seed=r["seed"],outcome=r["outcome"],
                                 trace=short,tokens=count(wire(short)),expanded=r["tokens"],
                                 alwaysSealed=count(wire(short[:2]+[dict(review=seal(book.key,parts[-1]["review"]))]+short[3:]))))
        for row in recorded:
            i,arm,seed=row["key"]
            if trial.QUESTIONS[i][0]!=n:continue
            reply=row["reply"];model=row["model"];expected=EXPECTED[i]
            req=trial.request(i,arm,model,seed)
            proposal=Review(tabs,book.key,reply["answer"])
            local=LocalReview(proposal)
            baselineQuery=Review(tabs,book.key,wire(dict(by=INTENT[i][0],n=INTENT[i][1])))
            gold=baselineQuery.preview()
            assert gold.get("site",{}).get("slot",0)==expected
            head=[opening,dict(request=req,answer=reply["answer"])]
            try:card=proposal.preview()
            except ValueError:card=None
            compact=[];parts=[];tail=[]
            if card is None:
                choice=-1;matches=False;status="invalid"
                tail.append(dict(hold="형식 오류"))
            else:
                matches=(card["by"],card["n"])==INTENT[i]
                choice=card.get("site",{}).get("slot",0)
                receipt=local.receipt()
                parts=local.expand(wire(receipt))
                assert parts==([dict(key=book.key,slot=choice)] if choice else [])+[dict(review=card)]
                compact=[receipt]
                if choice and choice==expected and matches:
                    consent={**approvals[choice],"key":gold["site"]["key"],"by":INTENT[i][0],"n":INTENT[i][1]}
                    raw=local.confirm(wire(receipt),**consent)
                    assert raw==refs[choice] and raw==proposal.confirm(**consent)
                    status="edited"
                    tail.extend([dict(approve=consent),dict(candidate=sha(raw),build="checked")])
                elif choice:
                    if expected:
                        consent={**approvals[expected],"key":gold["site"]["key"],"by":INTENT[i][0],"n":INTENT[i][1]}
                        refuse(local.confirm,wire(receipt),**consent)
                    status="denied";tail.append(dict(denied="위치 또는 조건 불일치" if expected else "대상 미정"))
                else:
                    status="miss" if expected else "correctHold";tail.append(dict(hold="보류"))
            sealed=[dict(review=seal(book.key,card))] if card else []
            short=head+compact+tail
            assert p.read_bytes()==base
            items.append(dict(model=model,arm=arm,seed=seed,question=i,expected=expected,chosen=choice,
                outcome=status,intentMatched=matches,trace=short,details=parts,reply=reply,
                tokens=count(wire(short)),alwaysSealed=count(wire(head+sealed+tail)),expanded=count(wire(head+parts+tail)),requestTokens=count(wire(head[1])),
                contextTokens=count(wire(head[0])),commandTokens=count(wire(tail))))
    assert len(replayed)==48 and len(items)==96
    replay={k:{enc:sum(r[k][enc] for r in replayed) for enc in replayed[0][k]} for k in ("tokens","expanded","alwaysSealed")}
    assert replay["expanded"]==baseline["totals"]["tokens"]
    stats={arm:{model:totals([t for t in items if t["arm"]==arm and (model=="both" or model==t["model"])])
              for model in ("both",*trial.MODELS)} for arm in trial.ARMS}
    return dict(toolSha256=tools(),modelCalls=len(items),retries=0,refused=blocked,replay=replay,old=replayed,
                questions=trial.QUESTIONS,intent=INTENT,trials=items,summary=stats)

def run():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as w:
        calls=[]
        def timed(tool,*args):
            rc,out,err,usage=sample([tool,*map(str,args)])
            assert not rc and not err
            calls.append(dict(cmd=args[0],**usage))
            return out
        with patch.object(launch_edit,"run",side_effect=timed):
            data=evaluate(Path(w))
        save("local-cost",dict(toolSha256=tools(),calls=calls))
    print("PASS",data["refused"],data["replay"])
    for arm,v in data["summary"].items():print(arm,v["both"])
    save("local",data)
if __name__=="__main__":run()
