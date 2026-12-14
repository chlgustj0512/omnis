"""First-use paired tasks. Freeze the tools before constructing test projects.
Only explicit --live invokes the local models. Replay re-runs the actual compiler."""
from unseen_edit import (BASE,ROOT,EXE,BEFORE,MODELS,model_trials,ARMS,SEED,TURNS,ATTEMPTS,
    digest,wire,key,read,json,Path,SCHEMA,RULE,episode,files,random,server,infer,fixture,Editor,grade,parse)
from test_project_items import sys,tempfile,save,get
import inspect
LOCK=BASE/"protocol.json"
SUITE=BASE/"cases.json"
LOG=BASE/"trials.jsonl"

def sealed(path,data):
    if not path.exists():path.write_bytes(wire(data).encode())
    assert path.read_bytes()==wire(data).encode()

def protocol():
    sources=[ROOT/"tests"/f for f in ("unseen_edit.py","trial_unseen.py","trial_list_edit.py","project_market.py","source_fixture.py")]
    sources+=[Path(inspect.getfile(inspect.unwrap(fn)))for fn in (infer,server,wire)]
    sources+=[ROOT/"docs/implementation/AI-EDIT-PLAN.md",EXE,BEFORE]
    return dict(inputs={p.relative_to(ROOT).as_posix():digest(p)for p in sources},rules=RULE,schema=SCHEMA,
        models={m:read(BASE.parent/"trial"/m.replace(":","-")/"request.json")["modelDigest"]for m in MODELS},
        options={**model_trials.OPTIONS,"seed":SEED},arms=ARMS,turns=TURNS,attempts=ATTEMPTS,
        groups=dict(open=10,located=2,ask=2),orderSeed=8724)

def summary(rows):
    n=len(rows);assert n>0 and len({r["group"]for r in rows})==1
    ask=rows[0]["group"]=="ask"
    hits=sum(r["status"]=="ask" if ask else r["check"]["complete"]for r in rows)
    turns=[t for r in rows for t in r["turns"]]
    total=dict(input=sum(t["reply"]["input"]for t in turns),output=sum(t["reply"]["output"]for t in turns),
        modelCalls=len(turns),toolCalls=sum(t["action"]is not None and t["action"]["tool"]!="ask"for t in turns),
        nativeCalls=sum(len(r["commands"])for r in rows),ms=round(sum(r["ms"]for r in rows),3))
    total["tokens"]=total["input"]+total["output"]
    saves=[r["check"]for r in rows if r["check"]["saved"]]
    return dict(tasks=n,success=hits,rate=round(hits/n,5),kind="defer"if ask else"complete",
       saved=len(saves),wrongSaved=sum(not c["complete"]for c in saves),
       sameTotalWrongScope=sum(c["totalOK"]and not c["scopeOK"]for c in saves),
       sourceCalls=sum((t["action"]or{}).get("tool")=="source"for t in turns),
       retries=sum(max(0,r["edits"]-1) for r in rows),errors=sum(isinstance(t["result"],dict)and "error"in t["result"]for t in turns),
       held=sum(r["status"]=="ask"for r in rows),totals=total,
       perSuccess={k:round(x/hits,3)if hits else None for k,x in total.items()})

def report(data):
    result={}
    for group in protocol()["groups"]:
        result[group]={}
        for model in [*MODELS,"pool"]:
            items=[r for r in data if r["group"]==group and (model=="pool"or r["model"]==model)]
            outcomes={}
            for arm in ARMS:
                rows=[r for r in items if r["arm"]==arm]
                outcomes[arm]=summary(rows)
            a,b=[{(r["model"],r["index"]):(r["status"]=="ask"if group=="ask"else r["check"]["complete"])
                  for r in items if r["arm"]==arm}for arm in ARMS]
            assert a.keys()==b.keys()and len(a)*2==len(items)
            outcomes["pairs"]={k:sum((a[i],b[i])==v for i in a)for k,v in
                dict(both=(True,True),namesOnly=(True,False),callersOnly=(False,True),neither=(False,False)).items()}
            result[group][model]=outcomes
    return dict(protocol=digest(LOCK),suite=digest(SUITE),raw=digest(LOG),binary=digest(EXE),summary=result,episodes=len(data))

def audit():
    cfg=read(LOCK);assert wire(cfg)==wire(protocol())
    suite=read(SUITE);cases=suite["cases"]
    assert suite["protocol"]==digest(LOCK)
    assert {k:sum(t["group"]==k for t in cases)for k in cfg["groups"]}==cfg["groups"]
    assert len(cases)==sum(cfg["groups"].values())==len({t["request"]for t in cases})
    for i,c in enumerate(cases):
        p=BASE/str(i)
        assert c["files"]==files(p)
        assert all(f not in c["request"]for f in [*c["roles"],*c["files"]])
        if c["group"]!="located":assert all(name not in c["request"]for name in [*c["names"],c["func"]])
        if c["group"]!="ask":assert c["delta"]and c["allow"]and c["side"]in (0,1)
    return cfg,cases

def play(live=False):
    cfg,cases=audit()
    records=[json.loads(x)for x in LOG.read_bytes().splitlines()]if LOG.exists()else []
    rows=[]
    def run(model):
        order=list(range(len(cases)))
        random.Random(cfg["orderSeed"]).shuffle(order)
        for j,i in enumerate(order):
            for arm in (ARMS if (j+MODELS.index(model))%2 else ARMS[::-1]):
                index=len(rows)
                prev=records[index]if index<len(records)else None
                def respond(messages,m,turn):
                    assert m==model
                    if prev:
                        t=prev["turns"][turn]
                        assert t["prompt"]==key(wire(messages))
                        return t["reply"]
                    assert live
                    return infer(messages,SEED,m,SCHEMA)
                with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
                    rec=episode(BASE/str(i),Path(d),cases[i],arm,model,respond)
                rec.update(index=i,seal=digest(SUITE))
                if prev:
                    assert rec["ms"]>0 and prev["ms"]>=sum(t["reply"]["ms"]for t in prev["turns"])-.1
                    rec["ms"]=prev["ms"]
                    for x,y in zip(rec["commands"],prev["commands"]):
                        assert y["ms"]>0
                        x["ms"]=y["ms"]
                    assert rec==prev
                else:
                    with LOG.open("ab")as f:f.write(wire(rec).encode()+b"\n")
                rows.append(rec)
            if live:print(model,j+1,len(rows),flush=True)
    if live:
        with server()as tags:
            for model in MODELS:
                assert tags[model]==cfg["models"][model]
                # Load the weights without supplying any task before starting either arm.
                model_trials.api("/api/generate",dict(model=model,prompt="",stream=False,keep_alive="5m",options=cfg["options"]))
                run(model)
    else:
        for model in MODELS:run(model)
    assert len(rows)==len(cases)*2*len(MODELS)and (len(rows)>=len(records)if live else len(rows)==len(records))
    audit()
    return report(rows)

def controls(w):
    # Development only. Never used as an evaluation project.
    p=w/"known";names=["판매","연습"];roles=["판매표시","연습표시"]
    nums=[[13,814,13]]*2
    fixture(p,"market",names,roles,"수량",nums)
    case=dict(roles=roles,values=nums,group="open",side=0,allow=[1,3],delta=795,request="판매 쪽의 13 하나만 808로 바꿔")
    rows=[]
    def tryit(actions):
        home=w/str(len(rows));home.mkdir()
        def respond(msg,m,i):
            assert msg[1]["content"]==case["request"]
            return dict(answer=wire(actions[i]),input=5,output=3,ms=1)
        row=episode(p,home,case,"names","mock",respond)
        rows.append(row)
        return row
    lookup=dict(tool="list")
    edit=dict(tool="edit",target="판매::수량",at=1,old=13,new=808)
    assert tryit([lookup,edit])["check"]["complete"]
    assert tryit([lookup,dict(edit,at=3)])["check"]["complete"]
    wrong=tryit([lookup,dict(edit,target="연습::수량")])["check"]
    assert wrong["saved"]and wrong["totalOK"]and not wrong["scopeOK"]and not wrong["complete"]
    assert tryit([lookup,dict(edit,old=77),edit])["check"]["complete"]
    assert tryit([lookup,dict(edit,at=2),dict(edit,at=2)])["status"]=="rejected"
    assert tryit([dict(tool="ask")])["status"]=="ask"
    assert tryit([lookup]*4)["status"]=="limit"
    assert all(v is None for v in summary(rows[-3:])["perSuccess"].values())
    s=summary(rows)
    assert (s["success"],s["wrongSaved"],s["retries"],s["tasks"],s["totals"]["tokens"])==(3,1,2,7,136)
    assert s["perSuccess"]["tokens"]==45.333
    assert parse('{"tool":"ask","tool":"edit"}')is None and parse(wire(dict(edit,at=True)))is None
    editor=Editor(p,"callers",w);view=editor.apply(lookup)
    assert {r["사용처"]for r in view}==set(roles)
    with (p/"program.omni").open("ab")as f:f.write(b"\n")
    assert editor.apply(edit)==dict(error="E_SNAPSHOT")
    return dict(realChanges=4,validAlternatives=2,wrongTwin=1,zeroSuccess="undefined",stale="E_SNAPSHOT")

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:print("controls",controls(Path(d)),flush=True)
    if "--freeze"in sys.argv:
        BASE.mkdir(exist_ok=True)
        if SUITE.exists():assert LOCK.is_file()
        sealed(LOCK,protocol());print("sealed",digest(LOCK))
    else:
        r=play("--live"in sys.argv)
        if "--record"in sys.argv:save("unseen",r)
        assert r==get("unseen")
        for k,v in r["summary"].items():print(k,v["pool"])
