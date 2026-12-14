"""Test the gate, measure actual local CLI calls, replay prior model trials in pairs."""
import isolation_release as rel
if __name__=="__main__":rel.setup()
from unittest.mock import patch
from test_build_routes import ROOT,TOOL,read,save,tools,sha,wire,Counts,Path,tempfile,digest,json
from isolation_release import OUT,LAST
from test_write_history import refuse
import launch_edit
from launch_scope import preflight,prepare,recommendation
from trial_launch_scope import SCOPES,PANEL,summarize
import trial_launch_edit as old
from review_fold_file import sample
from test_build_isolation import DEMO
from test_build_routes import packed,ok

def guards():
    data=read("launch")["cases"]
    def args(n):
        path=OUT/"launches"/f"send{n}.ons"
        return (TOOL,path,path.with_suffix(".jsonl").read_bytes())
    for scope in ("특정 회차","미정",None):
        with patch("launch_scope.review",side_effect=AssertionError("opened")):
            assert prepare(None,None,None,scope=scope,selected="일부",new=4) is None
    for value in ("",1,True,"전체",["문장 전체"],"문장 전체\n","문장 전체,특정 회차"):
        refuse(preflight,value)
    invalid=['{"move":"some","move":"all"}','{"move":"none","scope":"문장 전체"}','{"move":"some","new":4}',
             '{"move":"some","id":2}','{"move":"all","confirmed":true}','{"move":0}','{"move":["none"]}',
             '{"move":"NONE"}','{"move":"none "}','false','{}','null','"some"','not json',None]
    for reply in invalid:refuse(recommendation,reply)
    case=data["3"];ctx=case["context"]
    good=dict(scope="문장 전체",new=4,**ctx)
    s=prepare(*args(3),**good)
    assert s.propose('{"move":"stop"}') is None
    c=s.propose('{"move":"some"}')
    ack=dict(snapshot=case["snapshot"],statement=case["edits"]["일부"]["statement"],label="일부",scope="문장 전체",new=4)
    changes=[("statement",case["edits"]["없음"]["statement"]),("scope","특정 회차"),("scope",None),
             ("scope",True),("new",3),("new",5),("new",True),("snapshot",data["24"]["snapshot"]),("label","전부")]
    for k,v in changes:refuse(s.confirm,c,**{**ack,k:v})
    refuse(s.confirm,None,**ack)
    refuse(s.confirm,s.propose('{"move":"all"}'),**ack)
    direct=prepare(*args(3),selected="전부",**good)
    refuse(direct.propose,'{"move":"all"}')
    refuse(direct.confirm,c,**ack)
    for k,v in (("selected","다"),("new",True),("new",-1),("new",3)):
        refuse(prepare,*args(3),**{**good,k:v})
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:
        w=Path(folder)
        # Even if individual results are precise, a partial scan cannot authorize a structural edit.
        p=packed(w,"partial",DEMO.read_text(encoding="utf8").replace("2-1 output","2-1 input n type:integer\n2-2 output")
                 .replace("2-2 return","2-3 return").replace("task.start(bad())","task.start(bad(n:3))"))
        b=w/"partial.obc"
        f=json.loads(ok(TOOL,"build",p,b,"--review-tasks"))["taskFlow"]
        assert not f["scanComplete"] and f["counts"]["drop"]==1
        log=ok(TOOL,"audit-tasks",b,"--events","--responsibility")
        refuse(prepare,TOOL,p,log,scope="문장 전체",new=4,selected="없음",revision=json.loads(p.read_bytes())["revision"],
               image=digest(b),stamp=sha(log),target="bad",formal="n",old=3)
    return dict(earlyStops=3,badScopes=7,badMessages=len(invalid),confirmationMismatches=len(changes)+4,
                invalidSelections=4,incompleteBlocked=True)

def cli(count):
    # Keep child process replies local. Their serialized cost is accounted for separately.
    rows=[]
    for n,case in read("launch")["cases"].items():
        path=OUT/"launches"/f"send{n}.ons"
        for label,edit in case["edits"].items():
            calls=[]
            def metered(tool,*args):
                args=list(map(str,args))
                rc,out,err,cost=sample([tool,*args])
                assert not rc and not err
                msg=dict(args=[Path(tool).name,*[Path(x).name if Path(x).is_absolute() else x for x in args]],reply=out.decode().strip())
                calls.append(dict(stats=cost,localBytes=len(wire(msg).encode()),tokens=count(wire(msg)),command=args[0]))
                return out
            with patch.object(launch_edit,"run",metered):
                session=prepare(TOOL,path,path.with_suffix(".jsonl").read_bytes(),scope="문장 전체",new=4,
                                selected=label,**case["context"])
                candidate=session.confirm(session.propose(),snapshot=case["snapshot"],label=label,
                                          statement=edit["statement"],scope="문장 전체",new=4)
            assert sha(candidate)==edit["candidate"] and [x["command"] for x in calls]==["build","replace-task-int","build"]
            rows.append(dict(n=n,label=label,candidate=sha(candidate),calls=calls))
    return rows

def replay(count):
    # Isolate scope selection without changing a single word in the old model exchange.
    data=read("launch")["cases"];result={}
    for key in ("trials","scoped"):
        block=rel.prior(key);replayed=[]
        for r in block["rows"]:
            trace=[]
            def log(message):
                trace.extend(json.loads(message))
                return count(message)
            assert old.job(data,r["key"],r["model"],log,r)==r
            scope=SCOPES[r["key"][0]]
            first=dict(prompt=PANEL,scope=scope)
            if preflight(scope)=="검토":
                assert not r["hold"]
                after={**r,"tokens":count(wire([first,*trace]))}
            else:
                assert r["hold"]
                after={**r,"attempts":[],"ms":0,"reported":0,"first":True,"correct":True,
                       "tokens":count(wire([first,dict(hold=preflight(scope))]))}
            replayed.append(after)
        result[key]=dict(source=digest(LAST/(key+".json")),before=summarize(block["rows"]),scopeOnly=summarize(replayed))
    return result

if __name__=="__main__":
    count=Counts()
    data=dict(toolSha256=tools(),guards=guards(),local=cli(count),paired=replay(count))
    save("scope-checks",data)
    print("PASS",data["guards"],data["paired"]["scoped"]["scopeOnly"]["perEdit"])
