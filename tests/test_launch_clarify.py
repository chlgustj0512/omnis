"""One explicit observation versus another model guess. All users are simulated."""
import logic_release as rel
if __name__=="__main__":rel.setup()
from logic_release import OUT
from test_build_routes import (ROOT,TOOL,Counts,read,save,tools,digest,sha,wire,Path,json,tempfile,ok)
from test_write_history import refuse
from launch_board import board
from launch_scope import prepare
from launch_preview import approve
from launch_clarify import clarify,Facts
from dataclasses import replace
from unittest.mock import patch
from review_fold_file import sample
import launch_edit

def args(n):
    p=OUT/"launches"/f"send{n}.ons"
    r=read("launch")["cases"][str(n)]
    assert digest(p)==r["package"]
    return p,p.with_suffix(".jsonl").read_bytes(),dict(scope="문장 전체",new=4,**r["context"])

def guards():
    panels=[board(prepare(TOOL,p,c,**pins)) for p,c,pins in map(args,(3,24,97))]
    checks={}
    def no(tag,fn,*args,**kw):
        refuse(fn,*args,**kw)
        checks[tag]=checks.get(tag,0)+1
    for i,pan in enumerate(panels):
        q=clarify(pan)
        assert q.field=="read" and q.answer(key=q.key,value="보류") is None
        assert q.answer(key=q.key,value=0).label=="없음"
        assert "key" not in clarify(pan,Facts(read=99)).message()
        for j,value in enumerate((True,False,-1,99,None,0.0,"0","전부",[],{},[0])):
            no("malformed",q.answer,key=q.key,value=value)
        for facts in (Facts(True),Facts(issued=0),Facts(-1),Facts(issued=2.0),Facts(ratio="1/2"),
                      Facts(ratio=(1,0)),Facts(ratio=(-1,2)),Facts(ratio=(3,2)),Facts(ratio=(True,2))):
            no("facts",clarify,pan,facts)
        for foreign in (clarify(panels[(i+1)%3]),clarify(board(replace(pan.request,new=5))),
                        clarify(pan,Facts(issued=pan.cards[0].issued))):
            no("differentQuestion",q.answer,key=foreign.key,value=0)
        no("reorder",replace(q,indices=q.indices[::-1]).answer,key=q.key,value=0)
        assert clarify(pan,Facts(read=0,ratio=(1,2))).field=="hold"
        for card in pan.cards:
            selected=q.answer(key=q.key,value=card.read)
            assert card==selected
            expected=dict(statement=card.statement,scope=card.scope,expected_read=card.read,expected_issued=card.issued,new=card.new)
            one=clarify(pan,Facts(read=card.read,issued=card.issued))
            assert one.field=="single" and one.message()=={"preview":card.__dict__}
            no("noQuestion",one.answer,key=one.key,value=card.read)
            for key,val in [("scope","특정 회차"),("expected_read",card.read+1),("expected_issued",True),("new",5)]:
                no("mismatch",approve,pan.request,card,**{**expected,key:val})
            for other in pan.cards:
                if other!=card:no("wrongCandidate",approve,pan.request,other,**expected)
    # 1 out of 2 is a ratio, not a statement that exactly one was read.
    assert clarify(panels[2],Facts(read=1)).field=="hold"
    assert clarify(panels[2],Facts(ratio=(1,2))).message()["preview"]["read"]==2
    assert clarify(panels[1],Facts(ratio=(1,2))).field=="hold"
    assert clarify(panels[1],Facts(ratio=(2,3))).field=="single"
    assert clarify(panels[1],Facts(ratio=(666667,1000000))).field=="hold"
    # Small non-uniform fixtures exercise alternative questions. These are
    # UI-only objects and cannot be used to create or publish a candidate.
    req=panels[0].request
    for counts,field in [([(1,3),(0,2),(1,1)],"issued"),([(1,2),(0,2),(1,1)],"label")]:
        rows=tuple(replace(row,seen=x,issued=y) for row,(x,y) in zip(req.view.rows,counts))
        q=clarify(board(replace(req,view=replace(req.view,rows=rows))))
        assert q.field==field
        assert q.answer(key=q.key,value=q.choices()[0]).read==1
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as f:
        p,c,pins=args(3);tmp=Path(f)/p.name;tmp.write_bytes(p.read_bytes())
        pan=board(prepare(TOOL,tmp,c,**pins));q=clarify(pan)
        card=q.answer(key=q.key,value=1)
        tmp.write_bytes(args(24)[0].read_bytes())
        no("staleReview",approve,pan.request,card,statement=card.statement,scope=card.scope,
           expected_read=card.read,expected_issued=card.issued,new=card.new)
    return checks

def trials(measure=False):
    count=Counts();cases={}
    for n,case in read("launch")["cases"].items():
        cases[n]={}
        for name,edit in case["edits"].items():
            p,c,pins=args(n);calls=[]
            def execute(tool,*args):
                args=list(map(str,args))
                rc,out,err,cost=sample([tool,*args])
                assert not rc and not err
                msg=dict(args=[Path(tool).name,*[Path(x).name if Path(x).is_absolute() else x for x in args]],
                         reply=out.decode().strip())
                calls.append(dict(command=args[0],localBytes=len(wire(msg).encode()),tokens=count(wire(msg)),
                                  **({"cost":cost} if measure else {})))
                return out
            with patch.object(launch_edit,"run",execute):
                req=prepare(TOOL,p,c,**pins)
                panel=board(req);q=clarify(panel)
                answer=dict(key=q.key,value=edit["reads"])
                picked=q.answer(**answer)
                assert picked.statement==edit["statement"]
                ack=dict(statement=edit["statement"],scope=pins["scope"],expected_read=edit["reads"],
                         expected_issued=edit["issued"],new=4)
                data=approve(req,picked,**ack)
                assert sha(data)==edit["candidate"] and digest(p)==case["package"]
            assert [u["command"] for u in calls]==["build","replace-task-int","build"]
            assert picked==panel.propose(key=panel.key,index=edit["pick"])
            base=[dict(open=pins)]
            result=[dict(preview=picked.__dict__),dict(approve=ack),dict(candidate=sha(data),build="checked")]
            # Same preview + independent acknowledgement in both arms.
            traces={"full":base+[panel.display(),dict(key=panel.key,index=edit["pick"])]+result,
                    "one":base+[q.message(),answer]+result}
            cases[n][name]=dict(calls=calls,traces=traces,tokens={k:count(wire(v)) for k,v in traces.items()})
    return cases

def average(cases):
    rows=[entry for group in cases.values() for entry in group.values()]
    return {mode:{tok:round(sum(r["tokens"][mode][tok] for r in rows)/len(rows),2) for tok in fields}
            for mode,fields in rows[0]["tokens"].items()}

if __name__=="__main__":
    checked=guards();cases=trials(True)
    print(checked,average(cases))
    save("clarify",dict(toolSha256=tools(),modelCalls=0,blocked=checked,cases=cases,average=average(cases)))
