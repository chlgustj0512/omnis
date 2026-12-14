"""Paired serialized traces on identical actions. No language model is called."""
import shifts_release as rel
if __name__=="__main__":rel.setup()
from test_build_routes import Counts,TOOL,read,save,wire,sha,tools,Path,tempfile,ROOT,ok,digest,json,packed
from test_write_history import refuse
from launch_scope import prepare
from launch_preview import approve
from launch_board import board
from shifts_release import OUT
from unittest.mock import patch
from dataclasses import replace
import test_launch_preview as earlier
import trial_launch_preview as trial

def history():
    # Deliberately use an unsupported arithmetic operation to recreate
    # a still incomplete scan, while keeping every old assertion intact.
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as f:
        p=Path(f)/"partial.omni"
        p.write_text(earlier.DEMO.read_text(encoding="utf8").replace("const local value:1","const local value:1*1"),encoding="utf8")
        with patch.object(earlier,"DEMO",p),patch.object(earlier,"OUT",OUT):
            cards=earlier.check_cards()
            earlier.history()
    rows=[]
    for m in trial.MODELS:
        log=rel.LAST/"suggest"/m.replace(":","-")/"responses.jsonl"
        assert digest(log)==rel.prior("verification")["receipts"][log.relative_to(rel.LAST).as_posix()]
        rows.extend(map(json.loads,log.read_bytes().splitlines()))
    with patch.object(trial,"OUT",OUT):scores=trial.score(rows)
    assert len(rows)==120 and scores=={**rel.prior("suggestions"),"toolSha256":tools()}
    assert cards=={**rel.prior("cards"),"toolSha256":tools()}
    return cards,scores

def compare():
    counts=Counts();cases={};blocked=0;verified=0
    for n,item in read("launch")["cases"].items():
        p=OUT/"launches"/f"send{n}.ons"
        args=dict(scope="문장 전체",new=4,**item["context"])
        req=prepare(TOOL,p,p.with_suffix(".jsonl").read_bytes(),**args)
        panel=board(req)
        # No hidden per-row lookup or omitted map: charge both arms for the full display.
        display=panel.display()
        assert display["key"]!=board(replace(req,new=5)).key
        dup=replace(req.view,rows=(*req.view.rows,req.view.rows[0]))
        refuse(board,replace(req,view=dup));blocked+=1
        cases[n]={}
        for label,ref in item["edits"].items():
            call=dict(key=panel.key,index=ref["pick"],label=label,scope=req.scope,
                      read=ref["reads"],issued=ref["issued"],new=req.new)
            card=panel.propose(key=panel.key,index=ref["pick"])
            assert card.statement==ref["statement"] and card.command==int(ref["command"][3])
            full=dict(statement=card.statement,scope=req.scope,expected_read=call["read"],
                      expected_issued=call["issued"],new=req.new)
            for key,value in [("key",board(replace(req,new=5)).key),("label","미정"),("scope","특정 회차"),
                    ("read",call["read"]+1),("read",False),("issued",True),("issued",call["issued"]+1),
                    ("index",True),("index",0),("index",-1),("index",4),("index",call["index"]%3+1),
                    ("index",str(call["index"])),("new",True),("new",5)]:
                refuse(panel.candidate,**{**call,key:value});blocked+=1
            initial=[{"open":args},display]
            outcome={"candidate":ref["candidate"],"build":"checked"}
            traces={}
            for mode in ("card","id","index"):
                for retry in (0,1):
                    trace=list(initial)
                    for bad in ([True,False] if retry else [False]):
                        if mode=="card":
                            params={**full,"expected_read":call["read"]+int(bad)}
                            trace.append(dict(approve=dict(card=card.__dict__,**params)))
                            fn=lambda:approve(req,card,**params)
                        elif mode=="id":
                            # Stronger control: same cached board, no duplicate preview fields.
                            params={k:v for k,v in call.items() if k!="index"}
                            params.update(statement=card.statement,read=call["read"]+int(bad))
                            trace.append(dict(choose=params))
                            def fn():
                                if params["key"]!=panel.key:raise ValueError("판본 불일치")
                                chosen,=[c for c in panel.cards if c.statement==params["statement"]]
                                if params["label"]!=chosen.label:raise ValueError("대상 불일치")
                                return approve(req,chosen,statement=params["statement"],scope=params["scope"],
                                         expected_read=params["read"],expected_issued=params["issued"],new=params["new"])
                        else:
                            params={**call,"read":call["read"]+int(bad)}
                            trace.append(dict(choose=params))
                            fn=lambda:panel.candidate(**params)
                        if bad:
                            refuse(fn);trace.append({"error":"확인 불일치"});blocked+=1
                        else:
                            assert sha(fn())==ref["candidate"];trace.append(outcome);verified+=1
                    code=mode+str(retry)
                    traces[code]=dict(trace=trace,tokens=counts(wire(trace)),calls=len(trace)//2,
                                      command=counts(wire(trace[-2])))
            cases[n][label]=traces
        assert digest(p)==item["package"]
    totals={}
    for method in ("card0","id0","index0","card1","id1","index1"):
        trials=[c[method] for case in cases.values() for c in case.values()]
        totals[method]=dict(success=len(trials),calls=sum(t["calls"] for t in trials),
          perSuccess={k:round(sum(t["tokens"][k] for t in trials)/len(trials),2) for k in trials[0]["tokens"]})
    return dict(toolSha256=tools(),modelCalls=0,verified=verified,blocked=blocked,totals=totals,cases=cases)

if __name__=="__main__":
    data=compare();save("board",data)
    print(data["totals"],flush=True)
    cards,scores=history()
    save("cards",cards);save("suggestions",scores)
    print("PASS 360 frozen replies, no live model")
