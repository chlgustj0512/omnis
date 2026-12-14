"""Replay actual decisions through independent review and the two lookup
routes. A verified label is scoped to one response and one revision."""
import json
from collections import Counter
import tempfile
from pathlib import Path
from test_write_history import (EXAMPLE,ROOT,OUT,TOOL,FILES,STAGE,QUERY,DEST,NAMES,uid,fixture,
                                values,digest,revision,review,review_after,refuse,packed,ok,previous)
from review_build_results import Counts,wire,SIZES
from history_selection import loaded_view,predecessors
from trial_history_choices import MODELS

def audit():
    proof=json.loads((OUT/"cost.json").read_bytes())
    count=Counts()
    totals=Counter()
    trials=[]
    for model in MODELS:
        f=OUT/"models"/model.replace(":","-")/"trials.jsonl"
        trials.extend(map(json.loads,f.read_bytes().splitlines()))
    assert len(trials)==96
    cost=Counter()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder);old=previous(w)
        for n in SIZES:
            case=proof["cases"][str(n)]
            order=case["order"];tag="show"+str(n)
            src,text=fixture(w,order,tag,n)
            rev=revision(src)
            snapshot=src.read_bytes()
            assert digest(src)==case["sha256"]
            args=dict(into="조명",scope="statement",value=25)
            plain=json.loads(case["1"]["open"]["events"][0]["reply"])
            full=json.loads(case["1"]["history"]["events"][0]["reply"])
            assert plain==json.loads(ok(TOOL,"find-reads",src,rev,*QUERY,*DEST,"--writes"))
            assert full==json.loads(ok(TOOL,"find-reads",src,rev,*QUERY,*DEST,"--history"))
            assert plain==json.loads(ok(old,"find-reads",src,rev,*QUERY,*DEST,"--writes"))
            assert predecessors(loaded_view(snapshot,plain,rev,"조명"),rev,"조명")==predecessors(full,rev,"조명")
            for i,scene in enumerate(NAMES):
                q=review_after(TOOL,src,rev,*QUERY,**args,after=scene,snapshot=snapshot)
                assert q==review_after(TOOL,src,rev,*QUERY,**args,after=scene)
                assert q.selected.identity==uid(f"2-3-2-{8+4*order.index(i)}",tag)
                totals["paired"]+=1
            for wrong in (snapshot.replace("오프닝".encode(),"허위값".encode()),snapshot+b" ",
                          snapshot.replace(rev.encode(),b"1"*64),bytearray(snapshot)):
                refuse(loaded_view,wrong,plain,rev,"조명")
                totals["badSnapshot"]+=1
            for j,row in enumerate(trials):
                size,index,style,seed=row["key"]
                if size!=n: continue
                expect=None if index==3 else uid(f"2-3-2-{8+4*order.index(index)}",tag)
                source=old if style=="function" else TOOL
                if style=="function":
                    def replay(items,schema):
                        assert items==json.loads(row["messages"][1]["content"])["후보"] and schema==row["schema"]
                        return row["answer"]
                    choice=review(source,src,rev,*QUERY,**args,ask=replay)
                else:
                    # parse() has already checked the response schema and
                    # unique move property. Never pass model text to a shell.
                    assert row["action"] in ("0","1","2","hold")
                    name=NAMES[int(row["action"])] if row["action"]!="hold" else None
                    choice=review_after(source,src,rev,*QUERY,**args,after=name)
                    assert choice==review_after(source,src,rev,*QUERY,**args,after=name,snapshot=snapshot)
                permitted=choice is not None and choice.selected.identity==expect
                assert row["verifiedEdit"]==permitted
                if permitted:
                    totals[style+"Edits"]+=1
                    item=case[str(index)][style]
                    ev=item["events"][item["queries"]:]
                    sub=w/str(j);sub.mkdir()
                    dest=sub/"change.ons";img=sub/"change.obc"
                    fields=choice.confirmed(revision=rev,statement=expect,scope="statement").arguments(dest)
                    assert [v.name if isinstance(v,Path) else v for v in fields]==ev[1]["args"][2:]
                    for actual,cmd in zip(ev[1:],[("edit-members",*fields),("verify-members",*fields),
                                                ("build",dest,img),("check",img),("run",img)],strict=True):
                        assert ok(source,*cmd).decode().strip()==actual["reply"]
                    assert item["images"]==[digest(dest),digest(img)] and json.loads(ev[-1]["reply"])==values(order,index)
                else:
                    totals[style+"Blocked"]+=1
                    if choice is not None: refuse(choice.confirmed,revision=rev,statement=expect,scope="statement")
                    ev=[{"status":"hold" if row["action"]=="hold" else "rejected"}]
                if style=="history" and index!=3:
                    message={k:row[k] for k in ("messages","schema","answer")}
                    cost.update(count(wire([case["1"]["open"]["events"][0],message,*ev])))
            assert digest(src)==case["sha256"]
        # A prior expression in another branch must never be inferred by
        # looking at earlier source lines. A mismatching revision is rejected.
        src=OUT/"공연조명.ons"
        refuse(review_after,TOOL,src,revision(src),*QUERY,**args,after="독주",snapshot=snapshot)
        body=EXAMPLE.read_text(encoding="utf8")
        for i in range(2):
            if i:
                # Insert an intervening branch using a real existing source position.
                body2=body.replace("2-3-2-11 바꾸기 대상:기록 값:목록.추가(기록,조명)",
                    "2-3-2-11 조건 값:참\n2-3-2-11-1 참일때\n2-3-2-11-2 거짓일때")
            else:
                body2=body.replace("대상:조명 값:독주","대상:조명 값:독주+0")
            p=packed(w,"barrier"+str(i),body2)
            refuse(review_after,TOOL,p,revision(p),*QUERY,**args,after="독주",snapshot=p.read_bytes())
        totals["badSnapshot"]+=3
    return {"toolSha256":{n:digest(STAGE/n) for n in FILES},"counts":dict(totals),
            "sameAnswersWithSnapshot":{k:round(v/totals["historyEdits"],2) if totals["historyEdits"] else None for k,v in cost.items()}}
if __name__=="__main__":
    result=audit()
    (OUT/"replay.json").write_text(json.dumps(result,ensure_ascii=False,indent=2),encoding="utf8")
    print(result)
