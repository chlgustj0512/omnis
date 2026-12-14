"""Ambiguous launch histories. Compare complete products, not just equal totals."""
import reread_release as rel
if __name__=="__main__":rel.setup()
from reread_release import OUT,FRESH,STRESS
from test_build_routes import (ROOT,TOOL,Counts,save,tools,digest,sha,wire,Path,json,tempfile,ok,demo,packed,parsed)
from test_launch_edit import open_case,uid
from test_write_history import refuse
from launch_scope import prepare
from launch_location import locate,Facts
from launch_board import board
from dataclasses import replace
from unittest.mock import patch
from review_fold_file import sample
import launch_edit

SPECS=[
 (3,"two",(1,1,2),("거짓,거짓","참,거짓","참,참"),"작업.시작",Facts(read=1)),
 (24,"mid",(2,0,2),("거짓,거짓","참,거짓","거짓,참,참"),"task.scope",Facts(read=2)),
 (97,"many",(0,1,2),("참,거짓","거짓,참","참,참,거짓,거짓"),"작업.시작",Facts(ratio=(1,2)))]

def evaluate(w,verify=False):
    count=Counts();cases={};blocked={}
    def no(tag,fn,*args,**kw):
        refuse(fn,*args,**kw)
        blocked[tag]=blocked.get(tag,0)+1
    for n,tag,order,pat,word,facts in SPECS:
        root=w/tag
        def src(change=None):return demo(n,order,templates=pat,word=word,replace=change)
        p,flow,raw,log,pins=open_case(root,tag,src())
        ref=p.read_bytes()
        dest=OUT/"siblings"
        if not verify:dest.mkdir(exist_ok=True)
        for suffix,data in (("ons",ref),("jsonl",raw),("obc",(root/"before.obc").read_bytes())):
            f=dest/(tag+"."+suffix)
            if verify:assert f.read_bytes()==data
            else:f.write_bytes(data)
        before=sum(pat[i].count("참") for i in order)*3
        assert log.end["value"]==f"성공({before})"
        opts=dict(scope="문장 전체",new=4,**pins)
        req=prepare(TOOL,p,raw,**opts)
        no("label",req.view.select,"일부");no("board",board,req)
        panel=locate(req,facts,"일부")
        assert panel.indices==((0,1) if n==3 else (0,2) if n==24 else (0,1,2))
        if n==97:assert locate(req,Facts(read=1)).indices==(0,1)
        assert "hold" in locate(req,Facts(read=99)).display()
        for value in (True,0,-1,1.0,None,"1",len(panel.indices)+1):
            no("index",panel.propose,key=panel.key,index=value)
        for other in (locate(req,facts),locate(req,label="일부"),locate(replace(req,new=5),facts,"일부")):
            no("wrongList",panel.propose,key=other.key,index=1)
        no("reorder",replace(panel,indices=panel.indices[::-1]).propose,key=panel.key,index=1)
        no("scope",locate,replace(req,scope="특정 회차"))
        edits={}
        for index,i in enumerate(panel.indices,1):
            j=i+3;row=flow["sites"][i]["start"];pattern=pat[order[i]]
            seen=pattern.count("참");issued=len(pattern.split(","))
            pick=dict(key=panel.key,index=index)
            card=panel.propose(**pick)
            assert card.statement==uid(f"3-{j}-1",tag)==row["id"] and card.command==row["pc"]
            ack=dict(key=panel.key,path=row["path"],read=seen,issued=issued,scope="문장 전체",old=3,new=4)
            other=panel.propose(key=panel.key,index=index%len(panel.indices)+1)
            wrong={**ack,"path":other.path}
            no("otherPosition",panel.confirm,other,**ack)
            for k,v in (("key","0"*64),("read",True),("read",seen+1),("issued",issued+1),("scope","특정 회차"),("old",4),("new",5)):
                no("ack",panel.confirm,card,**{**ack,k:v})
            for k,v in (("statement",other.statement),("command",other.command),("read",True),("index",True)):
                no("card",panel.confirm,replace(card,**{k:v}),**ack)
            p.write_bytes(ref+b" ")
            no("stale",panel.confirm,card,**ack)
            p.write_bytes(ref)
            calls=[]
            def execute(tool,*args):
                args=list(map(str,args))
                rc,out,err,cost=sample([tool,*args])
                assert not rc and not err
                msg=dict(args=[Path(tool).name,*[Path(x).name if Path(x).is_absolute() else x for x in args]],reply=out.decode().strip())
                calls.append(dict(command=args[0],localBytes=len(wire(msg).encode()),tokens=count(wire(msg)),
                                  **({} if verify else {"cost":cost})))
                return out
            with patch.object(launch_edit,"run",execute):
                menu=locate(prepare(TOOL,p,raw,**opts),facts,"일부")
                assert menu.propose(**pick)==card
                no("retry",menu.confirm,card,**wrong)
                data=menu.confirm(card,**ack)
            assert [x["command"] for x in calls]==["build","replace-task-int","build"]
            sub=root/str(index);sub.mkdir()
            expected=packed(sub,tag,src((j,4)))
            assert data==expected.read_bytes() and p.read_bytes()==ref
            for k,exe in enumerate((FRESH,STRESS)):
                out=sub/f"seed{k}.ons"
                ok(exe,"replace-task-int",p,pins["revision"],out,card.statement,str(card.command),req.view.target,req.view.formal,"3","4")
                assert out.read_bytes()==data
            b=sub/"after.obc";ok(TOOL,"build",expected,b)
            end=parsed(ok(TOOL,"audit-tasks",b,"--events","--responsibility"),b).end
            assert end["value"]==f"성공({before+seen})" and end["reads"]==log.end["reads"]
            traces={}
            for mode in ("full","compact"):
                prefix=[dict(open=opts,facts=facts.__dict__,label="일부"),menu.display(compact=mode=="compact"),pick,dict(preview=card.__dict__)]
                result=[dict(approve=ack),dict(candidate=sha(data),build="checked")]
                traces[mode]=prefix+result
                traces[mode+"Retry"]=prefix+[dict(approve=wrong),dict(hold="확인 위치 불일치")]+result
            edits[str(index)]=dict(candidate=sha(data),image=digest(b),answer=end["value"],path=card.path,
                              calls=calls,traces=traces,tokens={k:count(wire(v)) for k,v in traces.items()})
        assert len({r["candidate"] for r in edits.values()})==len(edits)
        if n==3:assert len({r["answer"] for r in edits.values()})==1
        cases[str(n)]=dict(package=digest(p),before=log.end["value"],edits=edits)
    rows=[r for c in cases.values() for r in c["edits"].values()]
    average={m:{k:round(sum(r["tokens"][m][k] for r in rows)/len(rows),2) for k in fields}
             for m,fields in rows[0]["tokens"].items()}
    return json.loads(wire(dict(toolSha256=tools(),modelCalls=0,cases=cases,blocked=blocked,perSuccess=average)))

if __name__=="__main__":
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        data=evaluate(Path(folder));save("locations",data)
        print("PASS",sum(data["blocked"].values()),data["perSuccess"])
