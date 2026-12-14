"""Compare the released editor, numbered choices, and the same choices with live examples.
No model calls during inspection or replay. Keep the original literal trial immutable."""
import trial_literals as last
from trial_literals import (ROOT,EXE as BEFORE,OUT as PRIOR,old,MODELS,SEED,model_trials,wire,key,read,digest,
    Path,checked,patch,driver,files,Counter,sys,tempfile,shutil,json,sealed,deepcopy,sha256,captured,payload,
    perf_counter,Decimal,DEMO,materialize,paths,probes,program,budget)
import random
from contextlib import contextmanager

OUT=ROOT/"output/probes-0.23"
EXE=OUT/"omnis.exe"
BASE=OUT/"trial"
LOCK=BASE/"protocol.json"
SUITE=BASE/"cases.json"
LOG=BASE/"trials.jsonl"
ARMS=("current","number","run")
with patch.object(sys,"dont_write_bytecode",True),patch.object(sys,"path",[str(OUT),*sys.path]):
    import omnis_probes as app
assert app.ui.HERE==OUT
RULE=app.RULE.replace("확정해","저장해")

def save(name,data):
    with patch.object(driver,"OUT",OUT):driver.save(name,data)
def get(name):return read(OUT/(name+".json"))

@contextmanager
def previous():
    table={(ROOT/k):OUT/"previous"/k for k in get("previous/manifest")["files"]}
    with patch.object(last,"digest",lambda p:digest(table.get(p,p))):yield

def protocol():
    prior=read(last.LOCK)
    with previous():assert wire(prior)==wire(last.protocol())
    assert digest(PRIOR/"verification.json")==get("previous/manifest")["prior"]=="9ed06584bd3b9f068f521180cfd1d5c661250bf0e2cc11680189ce0c47326057"
    more=[Path(__file__),EXE,BEFORE,ROOT/"docs/implementation/PROBES-PLAN.md",ROOT/"build-portable.ps1",
          *(ROOT/"src/bootstrap/portable"/k for k in ("renew.inc","probes.inc","project_items.inc"))]
    for name in ("omnis_review.py","omnis_literals.py","omnis_probes.py"):
        assert digest(OUT/name)==digest(ROOT/"src/tools"/name)
        more.extend([OUT/name,ROOT/"src/tools"/name])
    inputs={k:digest(ROOT/k) for k in prior["inputs"]}
    inputs.update({p.relative_to(ROOT).as_posix():digest(p)for p in more})
    return dict(inputs=inputs,models=prior["models"],options=prior["options"],turns=prior["turns"],
        attempts=prior["attempts"],rules=dict(current=last.RULE,number=RULE,run=RULE),groups=dict(open=6,located=2,ask=2),
        arms=list(ARMS),orderSeed=9307)

def inspect_suite():
    cfg=read(LOCK);assert cfg==protocol()
    d=read(SUITE);cases=d["cases"]
    assert d["builder"]==digest(ROOT/"tests/holdout_probes.py") and d["protocol"]==digest(LOCK)
    assert Counter(c["group"]for c in cases)==cfg["groups"]
    older=[r for f in (*last.prev.PREVIOUS_SUITES,last.prev.SUITE,last.earlier.prior.SUITE,last.earlier.SUITE,last.SUITE)for r in read(f)["cases"]]
    assert len(set(c["request"]for c in cases))==len(set(c["files"]["program.omni"]for c in cases))==len(cases)
    for i,c in enumerate(cases):
        p=BASE/str(i)
        assert files(p)==c["files"] and program(c)==paths(p)[0].read_bytes()!=program(DEMO)
        assert c["request"]!=DEMO["request"]and all(
            a["request"]!=c["request"]and a["files"]["program.omni"]!=c["files"]["program.omni"]for a in older)
        assert all(x not in c["request"]for x in (*c["roles"],*c["files"]))
        if c["group"]!="located":assert all(x not in c["request"]for x in (*c["names"],c["func"]))
        else:assert c["names"][c["side"]]+"::"+c["func"]in c["request"]
        assert len(c["values"])==2 and c["values"][0]==c["values"][1]and len(c["values"][0])==5
        if c["group"]=="ask":
            assert c["side"]is None and not c["allow"] and c["new"]is None
        else:
            assert c["side"]in (0,1) and type(c["new"])is int and c["allow"]
            def observe(v):return [last.observable(c,v,n)for n in probes(c)]
            candidates=[]
            for at in c["allow"]:
                values=deepcopy(c["values"]);assert at in range(5)
                values[c["side"]][at]=c["new"]
                candidates.append(observe(values))
            assert all(a==candidates[0]!=observe(c["values"])for a in candidates)
    return cfg,cases

class Trial(app.Review):
    execute=last.Trial.execute
    def confirm(self,plan,tail,command):
        self.committed=command
        return last.Trial.finish(self,plan,tail)

def episode(p,w,c,arm,model,respond):
    with patch.multiple(last,EXE=EXE,BEFORE=BEFORE),patch.object(last.ui,"HERE",OUT):
        if arm=="current":
            return last.episode(p,w,c,"lookup",model,lambda m,name,j:respond(m,old.SCHEMA,j))|dict(arm=arm)
        start=perf_counter()
        src,lock,*libs=paths(p)
        actor=Trial(src,lock,libs)
        actor.samples=arm=="run";actor.p=p;actor.snapshot=files(p);actor.w=w
        result=actor.run(c["request"],respond,RULE)
        # The old oracle consumes the resolved edit rather than the final
        # confirmation. The recorded model response remains untouched.
        event=result
        if result["status"]=="saved":
            assert result["turns"][-1]["action"]==dict(tool="confirm")
            result["resolved"]=actor.committed
            event=dict(result,turns=[dict(result["turns"][-1],action=actor.committed)])
        verdict=last.grade(actor,c,event)
        assert verdict["saved"]==(result["status"]=="saved")
        return dict(model=model,arm=arm,group=c["group"],check=verdict,ms=round((perf_counter()-start)*1000,3),**result)

def success(r):return r["status"]=="ask" if r["group"]=="ask" else r["check"]["complete"]
def costs(records):
    amounts=budget(records)
    amounts["toolCalls"]+=sum((t["action"]or{}).get("tool")=="confirm"for r in records for t in r["turns"])
    return amounts

def report(rows):
    cfg,cases=inspect_suite()
    assert [(r["model"],r["index"],r["arm"])for r in rows]==list(schedule(cfg,cases))
    for r in rows:
        c=cases[r["index"]]
        assert r["seal"]==digest(SUITE) and r["group"]==c["group"] and 0<len(r["turns"])<=cfg["turns"]
        msgs=[dict(role="system",content=cfg["rules"][r["arm"]]),dict(role="user",content=c["request"])]
        count=0
        for t in r["turns"]:
            schema=old.SCHEMA if r["arm"]=="current"else t["schema"]
            assert key(wire(msgs))==t["prompt"]
            sent=payload(r["model"],schema,msgs);reply=t["reply"]
            assert sha256(sent).hexdigest()==reply["requestHash"]and len(sent)==reply["requestBytes"]
            assert 0<reply["input"]<cfg["options"]["num_ctx"]-cfg["options"]["num_predict"]
            assert 0<reply["output"]<=cfg["options"]["num_predict"]
            if (t["action"]or{}).get("tool")=="edit":count+=1
            msgs.extend([dict(role="assistant",content=reply["answer"]),dict(role="user",content=wire(t["result"]))])
        assert count==r["edits"]<=cfg["attempts"]
        assert r["ms"]>=sum(t["reply"]["ms"]for t in r["turns"])-.1
        assert sum(v["command"]=="save-literals"for v in r["commands"])==int(r["check"]["saved"])
    stats={}
    for g in cfg["groups"]:
        stats[g]={}
        for m in (*MODELS,"pool"):
            group=stats[g][m]={}
            for k in ARMS:
                subset=[r for r in rows if r["group"]==g and r["arm"]==k and m in ("pool",r["model"])]
                summary=old.summary(subset)
                assert summary["success"]==sum(map(success,subset))
                assert summary["totals"]==costs(subset)
                for name,yes in (("successCost",True),("failureCost",False)):
                    summary[name]=costs([r for r in subset if success(r)==yes])
                summary["requestBytes"]=sum(t["reply"]["requestBytes"]for r in subset for t in r["turns"])
                summary["statuses"]=dict(Counter(r["status"]for r in subset))
                group[k]=summary
    return dict(summary=stats,binary=digest(EXE),episodes=len(rows),calls=sum(len(r["turns"])for r in rows),
                protocol=digest(LOCK),suite=digest(SUITE),raw=digest(LOG))

def schedule(cfg,cases):
    order=list(range(len(cases)))
    random.Random(cfg["orderSeed"]).shuffle(order)
    for j,m in enumerate(MODELS):
        for n,i in enumerate(order):
            seq=ARMS[::-1]if j else ARMS
            offset=n%3
            for arm in seq[offset:]+seq[:offset]:yield m,i,arm

def play(live=False):
    cfg,cases=inspect_suite()
    recorded=[json.loads(s)for s in LOG.read_bytes().splitlines()]if LOG.exists()else []
    seq=list(schedule(cfg,cases))
    assert len(recorded)<=len(seq) and (live or len(recorded)==len(seq))
    assert [(r["model"],r["index"],r["arm"])for r in recorded]==seq[:len(recorded)]
    def run(tags):
        loaded=None
        for pos,(name,i,arm)in enumerate(seq):
            prior=recorded[pos]if pos<len(recorded)else None
            if not prior and name!=loaded:
                assert live and tags[name]==cfg["models"][name]
                model_trials.api("/api/generate",dict(model=name,prompt="",stream=False,keep_alive="5m",options=cfg["options"]))
                loaded=name
            def call(messages,schema,j):
                if prior:
                    reply=prior["turns"][j]["reply"]
                    assert sha256(payload(name,schema,messages)).hexdigest()==reply["requestHash"]
                    return reply
                assert live
                return captured(messages,SEED,name,schema)
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
                row=episode(BASE/str(i),Path(d),cases[i],arm,name,call)
            row.update(index=i,seal=digest(SUITE))
            if prior:
                assert row["ms"]>0
                row["ms"]=prior["ms"]
                for cmd,oldcmd in zip(row["commands"],prior["commands"],strict=True):
                    assert cmd["ms"]>0 and oldcmd["ms"]>0
                    cmd["ms"]=oldcmd["ms"]
                assert prior==row,(name,i,arm)
            else:
                with LOG.open("ab")as f:f.write(wire(row).encode()+b"\n")
            if live and (pos+1)%3==0:print(name,pos+1,len(seq),flush=True)
    if live:
        with old.server()as tags:run(tags)
    else:run(None)
    return report([json.loads(s)for s in LOG.read_bytes().splitlines()])

def controls(w):
    folder=w/"control"
    materialize(folder,DEMO)
    n=0
    def scripted(arm,*actions):
        nonlocal n
        n+=1;test=w/str(n);test.mkdir()
        def reply(m,s,j):return dict(answer=wire(actions[j]),input=7,output=2)
        return episode(folder,test,DEMO,arm,"mock",reply)
    query=dict(tool="list");confirm=dict(tool="confirm");ask=dict(tool="ask")
    edit=dict(tool="edit",slot=3,new=6);wrong=dict(edit,slot=8)
    a=scripted("current",query,dict(tool="edit",target="s2",old=3,new=6,at=2))
    b=scripted("number",query,edit,confirm)
    c=scripted("run",query,edit,confirm)
    assert a["check"]==b["check"]==c["check"] and a["check"]["complete"]
    assert b["turns"][0]==c["turns"][0]
    assert "실행 예"not in wire(b["turns"][1]["result"])and "실행 예"in wire(c["turns"][1]["result"])
    d=scripted("run",query,wrong,confirm)
    assert not d["check"]["complete"]and d["check"]["totalOK"]and not d["check"]["scopeOK"]
    assert scripted("run",query,wrong,edit,confirm)["check"]["complete"]
    assert not scripted("run",query,edit,wrong,confirm)["check"]["complete"]
    assert not scripted("run",query,edit,dict(edit,new=3))["check"]["saved"]
    assert not scripted("run",query,edit,ask)["check"]["saved"]
    assert scripted("number",query,dict(tool="source"),edit,confirm)["check"]["complete"]
    assert scripted("number",confirm,query,edit,confirm)["check"]["complete"]
    return n
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:print("controls",controls(Path(d)),flush=True)
    if "--freeze"in sys.argv:
        BASE.mkdir(exist_ok=True)
        assert not LOG.exists()
        sealed(LOCK,protocol());print("sealed",digest(LOCK))
    elif "--controls"not in sys.argv:
        result=play("--live"in sys.argv)
        if "--record"in sys.argv:save("trial",result)
        assert result==get("trial")
        print("PASS",result["episodes"],result["calls"])
