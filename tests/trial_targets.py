"""Keep the established editor, response budget, validation and trial loop.
Only constrain target strings after a full successful list. Record the actual request body."""
import trial_menu as prev
from trial_menu import (ROOT,OUT as PRIOR,old,MODELS,SEED,model_trials,review,wire,key,read,digest,
    Path,checked,patch,driver,files,Counter,sys,tempfile,shutil,json,sealed,fixture,deepcopy)
from hashlib import sha256

OUT=ROOT/"output/target-choice-0.23"
EXE=OUT/"omnis.exe"
BASE=OUT/"trial"
LOCK=BASE/"protocol.json"
SUITE=BASE/"cases.json"
LOG=BASE/"trials.jsonl"
ARMS=("free","bound")
with patch.object(sys,"dont_write_bytecode",True),patch.object(sys,"path",[str(OUT),*sys.path]):
    import omnis_targets as selector
assert Path(selector.__file__)==OUT/"omnis_targets.py"
def save(name,data):
    with patch.object(driver,"OUT",OUT):driver.save(name,data)
def get(name):return read(OUT/(name+".json"))

def protocol():
    prior=read(prev.LOCK)
    assert wire(prior)==wire(prev.protocol())
    assert digest(PRIOR/"verification.json")=="cfccf6fd15db8410fcd6be086c2c47377c3dc52c8ef14522debeeb4fa642b5c9"
    assert digest(EXE)==digest(prev.EXE)
    inputs=dict(prior["inputs"])
    for p in (Path(__file__),ROOT/"docs/implementation/TARGET-CHOICE-PLAN.md",EXE,ROOT/"tests/menu_costs.py",
              ROOT/"tests/target_costs.py",ROOT/"src/tools/omnis_targets.py",OUT/"omnis_review.py",OUT/"omnis_targets.py"):
        inputs[p.relative_to(ROOT).as_posix()]=digest(p)
    for name in ("omnis_review.py","omnis_targets.py"):
        assert digest(ROOT/"src/tools"/name)==digest(OUT/name)
    return dict(prior,inputs=inputs,arms=ARMS,orderSeed=9001,
        change="After a complete list, bound only adds the observed target names in response order.")

def inspect_suite():
    # Apply the same case requirements and also exclude all previously seen application sources.
    cfg=read(LOCK);assert wire(cfg)==wire(protocol())
    d=read(SUITE);cases=d["cases"]
    assert digest(LOCK)==d["protocol"]and d["builder"]==digest(ROOT/"tests/holdout_targets.py")
    assert Counter(c["group"]for c in cases)==cfg["groups"]
    assert Counter(c["size"]for c in cases if c["group"]=="open")=={"two":5,"many":5}
    assert len({c["request"]for c in cases})==len(cases)
    older=[c for path in (*prev.PREVIOUS_SUITES,prev.SUITE)for c in read(path)["cases"]]
    for i,c in enumerate(cases):
        assert c["files"]==files(BASE/str(i))and all(c["request"]!=z["request"]and
            c["files"]["program.omni"]!=z["files"]["program.omni"]for z in older)
        assert all(x not in c["request"]for x in (*c["roles"],*c["files"]))
        if c["group"]!="located":assert all(x not in c["request"]for x in (*c["names"],c["func"]))
        else:assert c["names"][c["side"]]+"::"+c["func"]in c["request"]
        assert c["size"]==("two"if len(c["names"])==2 else "many")
        if c["group"]!="ask":
            assert c["allow"]and c["side"]in range(len(c["roles"]))and c["delta"]
            assert all(0<k<=len(c["values"][c["side"]])for k in c["allow"])
            assert len({c["values"][c["side"]][k-1]for k in c["allow"]})==1
        else:assert c["allow"]==[]and c["side"]is None and c["delta"]is None
    return cfg,cases

class Trial(selector.TargetChoice,prev.Trial):
    @property
    def restrict_names(self):return self.arm=="bound"

def payload(model,schema,messages):
    return model_trials.wire(dict(model=model,options={**model_trials.OPTIONS,"seed":SEED},
        format=schema,messages=messages,stream=False,keep_alive="5m")).encode()
def captured(messages,seed,model,schema):
    sent=[]
    real=model_trials.CLIENT
    class Client:
        def open(self,request,**opts):
            assert request.full_url==model_trials.SERVER+"/api/chat"
            sent.append(request.data)
            return real.open(request,**opts)
    with patch.object(model_trials,"CLIENT",Client()):r=INFER(messages,seed,model,schema)
    assert sent==[payload(model,schema,messages)]
    return dict(r,requestBytes=len(sent[0]),requestHash=sha256(sent[0]).hexdigest())
INFER=old.infer

def episode(*args):
    with patch.multiple(prev,Trial=Trial,EXE=EXE),patch.object(review,"HERE",OUT):
        return prev.episode(*args)

def report(rows):
    suite=inspect_suite()
    with patch.multiple(prev,ARMS=ARMS,inspect_suite=lambda:suite,LOCK=LOCK,SUITE=SUITE,LOG=LOG,EXE=EXE):
        result=prev.report(rows)
    for members in result["summary"].values():
        for stats in members.values():
            p=stats["pairs"];p["freeOnly"]=p.pop("alwaysOnly");p["boundOnly"]=p.pop("gatedOnly")
    return result

def play(live=False):
    with patch.multiple(old,BASE=BASE,LOG=LOG,SUITE=SUITE,audit=inspect_suite,episode=episode,
                        ARMS=ARMS,report=report,infer=captured):
        return old.play(live)

def controls(w):
    # Development project only. Test a fabricated reply that violates the schema as well.
    nums=[[13,814,13]for _ in range(2)]
    roles=["판매표시","연습표시"]
    p=w/"dev"
    fixture(p,"dev-bound",["판매","연습"],roles,"수량",nums,2)
    case=dict(group="open",side=0,allow=[1,3],delta=4,values=nums,roles=roles,request="판매의 13 하나를 17로")
    lookup=dict(tool="list");act=dict(tool="edit",target="판매::수량",at=3,old=13,new=17)
    rows=[]
    def run(arm,actions):
        home=w/str(len(rows));home.mkdir()
        def fake(messages,m,i):
            schema=old.SCHEMA;names=schema["properties"]["target"].get("enum",[])
            assert schema["properties"]["tool"]["enum"]==review.MENU
            assert set(names)==({"판매::수량","연습::수량"}if arm=="bound"and lookup in actions[:i]else set())
            return dict(answer=wire(actions[i]),input=8,output=3,ms=1)
        r=episode(p,home,case,arm,"test",fake)
        rows.append(r)
        assert all((t["schema"]!=t["baseSchema"])==bool(t["targets"])for t in r["turns"])
        return r["check"]
    assert run("bound",[lookup,act])==run("free",[lookup,act])
    assert run("bound",[lookup,dict(act,at=1)])["complete"]
    assert run("bound",[lookup,dict(act,target="가짜::수량"),act])["complete"]
    assert "error"in rows[-1]["turns"][1]["result"]
    wrong=run("bound",[lookup,dict(act,target="연습::수량")])
    assert wrong["totalOK"]and not wrong["complete"]
    assert not run("bound",[dict(tool="source"),act,act])["saved"]
    assert not run("bound",[lookup,dict(tool="ask")])["saved"]
    assert all(x is None for x in old.summary(rows[-3:])["perSuccess"].values())
    assert review.SCHEMA==old.SCHEMA and "enum"not in review.SCHEMA["properties"]["target"]
    return len(rows)

if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:print("PASS controls",controls(Path(d)),flush=True)
    if "--freeze"in sys.argv:
        BASE.mkdir(exist_ok=True)
        assert not SUITE.exists()or LOCK.exists()
        sealed(LOCK,protocol());print("sealed",digest(LOCK))
    else:
        r=play("--live"in sys.argv)
        if "--record"in sys.argv:save("trial",r)
        assert r==get("trial")
        print("PASS",r["episodes"],r["calls"])
        for k,s in r["summary"].items():print(k,[s["pool"][a]["success"]for a in ARMS])
