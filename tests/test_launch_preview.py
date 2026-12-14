"""Negative tests for the independent confirmation; historical response replay."""
from dataclasses import replace
from unittest.mock import patch
import transfer_release as rel
if __name__=="__main__":rel.setup()
from test_build_routes import Counts,TOOL,read,save,wire,sha,tools,Path,tempfile,ROOT,ok,digest,json,packed
from test_write_history import refuse
from launch_scope import prepare
from launch_preview import approve,preview,interpret
from transfer_release import OUT
from test_build_isolation import DEMO
import test_launch_scope as prior
import trial_launch_scope as scoped

def check_cards():
    data=read("launch")["cases"]
    valid=[];stops=0
    for n,info in data.items():
        path=OUT/"launches"/f"send{n}.ons";stamp=path.read_bytes()
        opts=dict(scope="문장 전체",new=4,**info["context"])
        def request(selected=None):return prepare(TOOL,path,path.with_suffix(".jsonl").read_bytes(),selected=selected,**opts)
        current=request()
        for label,expected in info["edits"].items():
            direct=request(label);card=preview(direct)
            ko=wire({"move":"모두" if label=="전부" else label})
            assert preview(current,language="ko",reply=ko)==card
            args=dict(statement=expected["statement"],scope="문장 전체",expected_read=expected["reads"],
                      expected_issued=expected["issued"],new=4)
            assert sha(approve(current,card,**args))==expected["candidate"]
            assert sha(approve(direct,card,**args))==expected["candidate"]
            for key,v in [("command",card.command+1),("snapshot","0"*64),("old",9),("new",8),
                          ("read",False),("issued",1),("statement","3-3-1"),("scope","미정")]:
                refuse(approve,current,replace(card,**{key:v}),**args);stops+=1
            for key,v in [("scope","특정 회차"),("new",5),("expected_read",card.read+1),
                          ("expected_read",True),("expected_issued",card.issued+1),("statement","3-3-1")]:
                refuse(approve,current,card,**{**args,key:v});stops+=1
            for other in info["edits"]:
                if other!=label:
                    wrong=preview(request(other))
                    refuse(approve,current,wrong,**args);stops+=1
            valid.append(dict(n=n,card=card.__dict__,candidate=expected["candidate"]))
        assert preview(current,reply=wire({"move":"불명확"}),language="ko") is None
        assert path.read_bytes()==stamp
    for invalid in ('{"move":"모두","move":"일부"}','{"move":"모두","confirm":true}','{"move":"all"}',
                    '{"move":"없음","new":5}','{"move":false}','{}','["모두"]'):
        refuse(interpret,invalid,"ko");stops+=1
    # Recreate an incomplete scan using a non-copy body. The unchanged old
    # guard also covers incorrect scopes, messages and confirmation fields.
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as f:
        p=Path(f)/"partial.omni"
        p.write_text(DEMO.read_text(encoding="utf8").replace("const local value:1","const local value:1+0"),encoding="utf8")
        with patch.object(prior,"DEMO",p),patch.object(prior,"OUT",OUT):
            guards=prior.guards()
        assert guards==rel.prior("scope-checks")["guards"]
    return dict(toolSha256=tools(),valid=valid,blocked=stops,oldGuards=guards)

def history():
    count=Counts()
    with patch.object(scoped,"OUT",OUT):
        for r in rel.prior("preflight")["rows"]:
            assert scoped.one(read("launch")["cases"],r["key"],r["model"],count,r)==r
    frozen=ROOT/"output/build-routes-0.23"
    with patch.object(prior.old,"OUT",OUT),patch.object(prior.rel,"LAST",frozen),patch.object(prior,"LAST",frozen):
        assert prior.replay(count)==rel.prior("scope-checks")["paired"]

if __name__=="__main__":
    data=check_cards()
    print("PASS",len(data["valid"]),data["blocked"],flush=True)
    history()
    save("cards",data)
    print("PASS 240 prior recommendation trials")
