"""Join a prior immutable execution with a fresh compiler view. Replay old choices without a model."""
from copy import deepcopy
from test_build_flowcheck import (ROOT,TOOL,OUT,LAST,MAIN,sys,Path,tools,digest,ok,execute,packed,json,wire,read,
                                 save,tempfile,cases,prior)
from ticket_review import lookup,answer,inspect,report,combine,as_table,expand
from task_audit import TaskAudit
from review_build_paths import Counts,SIZES
from review_task_audit import source
from trial_task_audit import KINDS
from trial_task_duty import CHOICES
from test_write_history import refuse

def mismatch(log,flow):
    rejected=[]
    for field,value in [("artifactSha256","f"*64),("format","unknown"),("assumption","always"),("count",3),
            ("entry.id","x"),("entry.path","x"),("entry.unit",False),("sites.0.start.pc",True),("sites.0.start.pc",99),
            ("sites.0.start.path","?"),("sites.0.start.id","?"),("sites.0.operation","task.scope"),
            ("sites.0.target.path","?"),("sites.0.target.id","?"),("sites.0.status","refused")]:
        f=deepcopy(flow);p=f;parts=field.split(".")
        for k in parts[:-1]:p=p[int(k)] if k.isdecimal() else p[k]
        p[parts[-1]]=value
        refuse(combine,log,f);rejected.append(field)
    f=deepcopy(flow);f["sites"]*=2;f["count"]=2
    refuse(combine,log,f);rejected.append("duplicate")
    for value in ("",True,"unread","보류","other",0,{}):
        try:answer(log,confirmed=value)
        except ValueError:pass
        else:raise AssertionError(value)
    a=as_table(combine(log,flow));a["rows"][0].pop();refuse(expand,a)
    a=as_table(combine(log,flow));a["columns"].reverse();refuse(expand,a)
    return rejected

def cli(b,capture,log,rows):
    args=[sys.executable,"-X","utf8",ROOT/"experiments/ai_view/ticket_review.py",TOOL,b,capture,
          "--artifact-sha256",digest(b),"--sha256",log.digest]
    for opts,kwargs in (([],{}),(["--index"],dict(index=True)),(["--sites"],dict(detail=True)),(["--table"],dict(detail=True,table=True)),
                         (["--confirmed-view","denials"],dict(confirmed="denials"))):
        assert json.loads(ok(*args,*opts))==report(log,rows,**kwargs)
    where=rows[0]["site"]["start"];at={k:where[k] for k in ("unit","path","pc")}
    target=["--at",str(at["unit"]),at["path"],str(at["pc"])]
    assert json.loads(ok(*args,*target))["response"]==lookup(rows,at)
    assert "count" not in lookup(rows,at)
    assert json.loads(ok(*args,*target,"--confirmed-metric","reads"))["response"]==dict(at=at,metric="reads",count=1)
    for wrong in [dict(at,unit=False),dict(at,path="other"),dict(at,pc=10**8)]:
        refuse(lookup,rows,wrong,confirmed="reads")
    refuse(lookup,rows+rows,at,confirmed="reads")
    refuse(lookup,rows,at,confirmed="auto")
    for cmd in (args+target+["--sites"],args+["--confirmed-metric","reads"],args+target+target,args[:-1]+["0"*64],args[:-3]+["0"*64,*args[-2:]],args+["--sites","--table"],
                args+["--confirmed-view","unsettled"]*2,args+["--confirmed-view","unread"],args+["--entry","접수"]):
        r=execute(*cmd);assert r.returncode and not r.stdout

def run(w,count):
    baseline=read("flow")["programs"];data={};logs={};rejects=None
    receipts=prior.read("verification")["receipts"]
    for tag,txt in {**cases(),"linked":None,**{f"batch{n}":source(n) for n in SIZES}}.items():
        if txt is None:
            b=LAST/"audit/작업연결.obc"
        else:
            b=w/f"{tag}.obc"
            ok(TOOL,"build",packed(w,tag,txt),b)
        capture=prior.capture(tag)
        stamp=receipts["captures/"+tag+".jsonl"]
        assert stamp==digest(capture)
        log,rows=inspect(TOOL,b,capture,stamp=stamp,artifact=digest(b))
        flow=json.loads(ok(TOOL,"check-tasks",b))
        assert rows==combine(log,flow)
        if tag in baseline:assert baseline[tag]["flow"]==flow
        if tag=="linked":
            wait=rows[0]["site"]["evidence"]["wait"]
            read_event,=[r for r in log.tickets[1]["activity"] if r["event"]=="read"]
            site=log.sites[read_event["site"]]
            assert wait["unit"]==site["unit"]==1 and wait["id"]==site["id"] and read_event["pc"]==wait["pc"]
        if tag=="take":
            rejects=mismatch(log,flow)
            cli(b,capture,log,rows)
        if tag=="full":assert rows[-1]["admitted"]==0 and rows[-1]["denied"]=={"capacity":1}
        if tag=="fuel-1":assert rows[0]["denied"]=={"budget":1}
        if tag.startswith("batch"):
            assert len(rows)==2 and sorted(r["readTickets"] for r in rows)==[0,int(tag[5:])]
        logs[tag]=log
        plain=report(log,rows,detail=True)
        table=report(log,rows,detail=True,table=True)
        enc=wire(table);back=json.loads(enc)
        back["ticketSites"]=expand(back["ticketSites"])
        assert wire(back)==wire(plain)
        costs={}
        for key,payload in (("sites",plain),("table",table),("index",report(log,rows,index=True))):
            costs[key]=dict(reply=count(wire(payload)),roundTrip=count(wire([{"query":key},payload,{"verified":True}])))
        data[tag]=dict(view=plain,costs=costs)
    assert rejects
    save("joins",dict(toolSha256=tools(),rejects=rejects,cases=data))
    return logs

def replay(logs,count):
    summary=prior.read("trials");receipts=prior.read("verification")["receipts"]
    assert digest(LAST/"trials.json")==receipts["trials.json"]
    rows=[];attempts=0
    for v in summary["measurements"]:
        i,seed=v["key"];name,question,choice,wanted=summary["cases"][i]
        assert name==v["case"] and (v["choice"]==CHOICES[choice])==v["correct"]
        a=logs[name];unconfirmed=answer(a)
        assert unconfirmed["status"]=="needs-choice" and "count" not in unconfirmed
        trace=[dict(open=a.digest,artifact=a.header["artifactSha256"],reply="ready"),
               dict(question=question),unconfirmed]
        row=dict(model=v["model"],key=[i,seed],priorChoice=v["choice"],priorCorrect=v["correct"],priorCalls=v["calls"],
                 hold=choice==4,unconfirmed=count(wire(trace)))
        if choice!=4:
            # This input is provided by the test harness. It does not measure user intent recognition.
            confirmed=KINDS[choice];v2=answer(a,confirmed=confirmed)
            assert v2==dict(view=confirmed,count=wanted)
            confirmed_trace=[{"confirmed":confirmed},v2,{"verified":True}]
            row.update(confirmed=v2,directTokens=count(wire([trace[0],*confirmed_trace])),
                       withMenuTokens=count(wire([*trace,*confirmed_trace])))
        attempts+=v["calls"];rows.append(row)
    known=[r for r in rows if not r["hold"]];unclear=[r for r in rows if r["hold"]]
    assert len(known)==84 and len(unclear)==24 and len(rows)==108
    assert sum(not r["priorCorrect"] for r in unclear)==22
    assert len({(r["model"],*r["key"]) for r in rows})==len(rows)
    def total(kind):
        return {e:sum(v[kind][e] for v in known) for e in known[0][kind]}
    return dict(toolSha256=tools(),source=digest(LAST/"trials.json"),previousCalls=attempts,modelCalls=0,
                previousOverselections=sum(not r["priorCorrect"] for r in unclear),unconfirmed=len(rows),
                automaticAnswers=0,explicitInputs=len(known),directTotals=total("directTokens"),menuTotals=total("withMenuTokens"),
                replay=rows)
def main():
    count=Counts()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp") as folder:logs=run(Path(folder),count)
    out=replay(logs,count)
    save("decisions",out)
    print("PASS",len(logs),"captures",out["unconfirmed"],"choices",out["directTotals"],out["menuTotals"])
if __name__=="__main__":main()
