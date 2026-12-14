"""Replay the same 48 query responses with a condition-bound preview.
No model calls. Expected intent is in the scorer only, not the client."""
import small_release as rel
rel.setup()
import review_slot_query as old
from review_slot_query import (ROOT,RESULT,QUESTIONS,INTENT,EXPECTED,source,open_case,Selection,select,TOOL,Counts,
                               refuse,tempfile,Path,packed,panel,tools,read,digest,json,sha,wire,patch,replace,launch_edit)
from test_build_routes import save
from slot_intent import Review

def audit(views,key,base_approval):
    size=len(views);blocked=0
    def no(f,*a,**kw):
        nonlocal blocked
        refuse(f,*a,**kw);blocked+=1
    def review(by,n):return Review(views,key,wire(dict(by=by,n=n)))
    v=review("왼쪽",1);card=v.preview()
    a=dict(**base_approval,by="왼쪽",n=1)
    a["key"]=card["site"]["key"]
    with patch.object(launch_edit,"run",side_effect=AssertionError("bad approval issued a command")):
        for k,value in (("by","오른쪽"),("by",False),("n",True),("n",1.0),("n",2),("key",key),
                        ("key",base_approval["key"]),("path","wrong"),("new",8),("slot",2),("old",0)):
            no(v.confirm,**{**a,k:value})
        for by,n in (("명령",card["site"]["command"]),("오른쪽",size)):
            same=review(by,n);other=same.preview()
            assert other["site"]["slot"]==1 and other["site"]["key"]!=a["key"]
            no(same.confirm,**{**a,"by":by,"n":n})
            no(same.confirm,**{**a,"key":other["site"]["key"]})
        for by,n,why,count in (("발급",1,"여러 곳",size),("읽음",0,"여러 곳",size),("읽음",1,"일치 없음",0),
                              ("명령",23,"일치 없음",0),("오른쪽",size+1,"순서 범위 밖",0),("보류",0,"보류 요청",None)):
            hold=review(by,n);preview=hold.preview()
            assert preview==dict(by=by,n=n,total=size,reason=why,matches=count)
            no(hold.confirm,**{**a,"by":by,"n":n})
        no(replace(v,reply='{"by":"왼쪽","n":1,"approve":true}').preview)
        no(replace(v,reply='{"by":"왼쪽","n":1,"n":2}').preview)
        no(replace(v,key="0"*64).preview)
        no(replace(v,views=views[::-1]).confirm,**a)
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
            p=Path(folder)/"stale.ons";p.write_bytes(views[0].package+b" ")
            stale=replace(v,views=tuple(replace(t,origin=p) for t in views))
            no(stale.preview);no(stale.confirm,**a)
    return blocked

def collect(w):
    meta=json.loads((RESULT/"verification.json").read_bytes())
    for name,h in meta["files"].items():assert digest(ROOT/name)==h,name
    prior=json.loads((RESULT/"analysis.json").read_bytes())
    queries=[x for x in prior["trials"] if x["arm"]=="query"]
    assert len(queries)==len(set((x["question"],x["model"],x["seed"]) for x in queries))==48
    cases=rel.prior("slots")["cases"]
    count=Counts();trials=[];blocked=0
    for n,m,op in ((3,2,"task.start"),(24,3,"task.scope"),(97,4,"작업.시작")):
        tag=f"list{n}"
        p,_,log,_,_=open_case(w/tag,tag,source(n,m,op))
        original=p.read_bytes()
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
        for r in queries:
            i=r["question"]
            if QUESTIONS[i][0]!=n:continue
            baseline=r["trace"]
            assert baseline[0]["open"]["key"]==book.key
            assert r["expected"]==EXPECTED[i]
            trace=baseline[:2]
            assert trace[1]["request"]==old.request(cases,i,"query",r["model"],r["seed"])
            assert trace[1]["answer"]==r["reply"]["answer"]
            review=Review(tabs,book.key,trace[1]["answer"])
            card=review.preview()
            slot=card.get("site",{}).get("slot",0)
            assert slot==r["chosen"]
            matches=(card["by"],card["n"])==INTENT[i]
            assert matches==r["intentMatched"]
            if slot:trace.append(baseline[2])
            trace.append(dict(review=card))
            if r["outcome"]=="edited":
                assert slot==EXPECTED[i] and matches
                by,number=INTENT[i]
                consent=dict(**approvals[slot],by=by,n=number)
                consent["key"]=card["site"]["key"]
                candidate=review.confirm(**consent)
                assert candidate==refs[slot] and sha(candidate)==baseline[-1]["candidate"]
                trace.extend([dict(approve=consent),baseline[-1]])
            else:
                assert not slot or r["outcome"]=="denied"
                trace.append(baseline[-1])
            assert p.read_bytes()==original
            trials.append(dict(**{k:r[k] for k in ("model","question","seed","expected","chosen","outcome","intentMatched")},
                         trace=trace,tokens=count(wire(trace)),original=r["tokens"]))
    success=sum(r["outcome"]=="edited" for r in trials)
    assert success==26 and blocked==81
    assert sum(r["outcome"]=="correctHold" and not r["intentMatched"] for r in trials)==4
    totals={k:{enc:sum(t[k][enc] for t in trials) for enc in trials[0][k]} for k in ("tokens","original")}
    assert totals["original"]==prior["summary"]["query"]["both"]["total"]
    return dict(toolSha256=tools(),modelCalls=0,source=digest(RESULT/"analysis.json"),replayed=48,
                refused=blocked,edits=success,totals=totals,
                perEdit={k:{e:round(v/success,2) for e,v in d.items()} for k,d in totals.items()},trials=trials)

def replay(w):
    """Use the current tools on the complete hashed slot studies, retaining exact earlier input."""
    for name,h in json.loads((RESULT/"verification.json").read_bytes())["files"].items():
        assert digest(ROOT/name)==h,name
    assert read("slots")["cases"]==rel.prior("slots")["cases"]
    saved=json.loads((RESULT/"analysis.json").read_bytes())
    items=[json.loads(line) for p in sorted(RESULT.glob("*/replies.jsonl")) for line in p.read_bytes().splitlines()]
    lookup={(r["model"],*r["key"]):r for r in items}
    assert len(lookup)==len(items)==144
    ordered=[]
    for r in saved["trials"]:
        row=lookup[(r["model"],r["question"],r["arm"],r["seed"])]
        assert sha(wire(r["trace"][1]["request"]).encode())==row["request"]
        assert row["reply"]==r["reply"]
        ordered.append(row)
    older=w/"archive";older.mkdir()
    with patch.object(old,"collect",return_value=ordered):
        current=dict(**old.evaluate(w),previous=old.archived(older))
    # Sizes are integer dictionary keys before JSON serialization.
    assert wire(current)==wire({**saved,"toolSha256":tools()})
    return dict(toolSha256=tools(),replayed=144+96,source=digest(RESULT/"verification.json"))

if __name__=="__main__":
    import sys
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        if "--replay" in sys.argv:
            result=replay(Path(folder));save("slot-replay",result)
            print("PASS replies",result["replayed"])
        else:
            result=collect(Path(folder));save("intent",result)
            print("PASS",result["refused"],result["edits"],result["perEdit"])
