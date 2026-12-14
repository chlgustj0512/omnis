"""A natural-language proposal and the same proposal checked against scoped evidence."""
import trial_targets as prior
from trial_targets import (ROOT,OUT as PRIOR,old,prev,MODELS,SEED,model_trials,review,wire,key,read,
    digest,Path,checked,patch,driver,files,Counter,sys,tempfile,shutil,json,sealed,fixture,deepcopy,
    sha256,captured,payload)
OUT=ROOT/"output/clarify-0.23"
EXE=OUT/"omnis.exe"
BASE=OUT/"trial"
LOCK=BASE/"protocol.json"
SUITE=BASE/"cases.json"
LOG=BASE/"trials.jsonl"
ARMS=("direct","check")
with patch.object(sys,"dont_write_bytecode",True),patch.object(sys,"path",[str(OUT),*sys.path]):
    import omnis_clarify as guard
assert guard.HERE==OUT
def save(name,data):
    with patch.object(driver,"OUT",OUT):driver.save(name,data)
def get(name):return read(OUT/(name+".json"))

def protocol():
    cfg=read(prior.LOCK)
    assert wire(cfg)==wire(prior.protocol())and digest(EXE)==digest(prior.EXE)
    assert digest(PRIOR/"verification.json")=="b0c182a9cfdf13dbafd4d9cb3fb05e389130fe3ee87f50415a6a5f0c1408efef"
    inputs=dict(cfg["inputs"])
    paths=[Path(__file__),ROOT/"docs/implementation/CLARIFY-PLAN.md",EXE,ROOT/"tests/clarify_costs.py",OUT/"intent.obc"]
    for name in ("omnis_review.py","omnis_clarify.py","변경확인.omni"):
        assert digest(ROOT/"src/tools"/name)==digest(OUT/name)
        paths.extend([ROOT/"src/tools"/name,OUT/name])
    for p in paths:inputs[p.relative_to(ROOT).as_posix()]=digest(p)
    return dict(cfg,inputs=inputs,arms=ARMS,orderSeed=9101,
        change="Before a listed edit, check the request independently. Distinguish tool questions from model deferrals.")

def inspect_suite():
    cfg=read(LOCK);assert wire(cfg)==wire(protocol())
    d=read(SUITE);cases=d["cases"]
    assert digest(LOCK)==d["protocol"]and d["builder"]==digest(ROOT/"tests/holdout_clarify.py")
    assert Counter(c["group"]for c in cases)==cfg["groups"]
    assert Counter(c["size"]for c in cases if c["group"]=="open")=={"two":5,"many":5}
    assert len({c["request"]for c in cases})==len(cases)
    older=[c for path in (*prev.PREVIOUS_SUITES,prev.SUITE,prior.SUITE)for c in read(path)["cases"]]
    for i,c in enumerate(cases):
        assert c["files"]==files(BASE/str(i))and all(c["request"]!=z["request"]and
            c["files"]["program.omni"]!=z["files"]["program.omni"]for z in older)
        assert all(x not in c["request"]for x in (*c["roles"],*c["files"]))
        if c["group"]!="located":assert all(x not in c["request"]for x in (*c["names"],c["func"]))
        else:assert c["names"][c["side"]]+"::"+c["func"]in c["request"]
        assert c["size"]==("two"if len(c["names"])==2 else "many")
        if c["group"]!="ask":
            assert c["allow"]and c["side"]in range(len(c["roles"]))and c["delta"]and not c["missing"]
            assert all(0<k<=len(c["values"][c["side"]])for k in c["allow"])
            assert len({c["values"][c["side"]][k-1]for k in c["allow"]})==1
        else:
            assert c["allow"]==[]and c["side"]is None and c["delta"]is None
            assert c["missing"]in ("target","value","position")
    return cfg,cases

class Trial(guard.Clarify,prev.Trial):
    @property
    def guarded(self):return self.arm=="check"

def episode(*args):
    with patch.multiple(prev,Trial=Trial,EXE=EXE),patch.object(review,"HERE",OUT):
        return prev.episode(*args)

def report(rows):
    cfg,cases=inspect_suite()
    with patch.multiple(prev,ARMS=ARMS,inspect_suite=lambda:(cfg,cases),LOCK=LOCK,SUITE=SUITE,LOG=LOG,EXE=EXE):
        result=prev.report(rows)
    for group,members in result["summary"].items():
        for model,stats in members.items():
            pairs=stats["pairs"]
            pairs["directOnly"]=pairs.pop("alwaysOnly");pairs["checkOnly"]=pairs.pop("gatedOnly")
            for arm in ARMS:
                rr=[r for r in rows if r["arm"]==arm and model in (r["model"],"pool") and
                    (r["group"]==group or r["group"]=="open"and cases[r["index"]]["size"]==group)]
                asks=[(r["index"],r["turns"][-1]["result"])for r in rr if r["status"]=="ask"]
                questions=[(i,t)for i,t in asks if t.get("origin")=="omnis"]
                stats[arm].update(modelHeld=len(asks)-len(questions),systemHeld=len(questions),
                    rightField=sum(t["field"]==cases[i]["missing"]for i,t in questions),
                    checks=sum(x["command"]=="intent"for r in rr for x in r["commands"]))
                assert len(rr)==stats[arm]["tasks"]and len(asks)==stats[arm]["held"]
    return result
def play(live=False):
    with patch.multiple(old,BASE=BASE,LOG=LOG,SUITE=SUITE,audit=inspect_suite,episode=episode,
                        ARMS=ARMS,report=report,infer=captured):
        return old.play(live)

def controls(w):
    nums=[[13,814,13]for _ in range(2)]
    roles=["판매표시","연습표시"]
    p=w/"dev"
    fixture(p,"dev-check",["판매","연습"],roles,"수량",nums,2)
    lookup=dict(tool="list");act=dict(tool="edit",target="판매::수량",at=3,old=13,new=17)
    rows=[]
    def run(arm,text,actions,missing=None,allow=None):
        case=dict(group="ask"if missing else"open",side=None if missing else 0,allow=[]if missing else allow or [3],
                  delta=None if missing else 4,values=nums,roles=roles,request=text,missing=missing)
        home=w/str(len(rows));home.mkdir()
        def fake(messages,m,i):
            assert old.SCHEMA==review.SCHEMA
            return dict(answer=wire(actions[i]),input=8,output=3,ms=1)
        r=episode(p,home,case,arm,"test",fake)
        rows.append(r)
        if missing and arm=="check":
            t=r["turns"][-1]["result"]
            assert t["field"]==missing and r["status"]=="ask"and t["question"]and not r["check"]["saved"]
        return r
    clear="판매 마지막 13을 17로 바꿔 줘"
    assert run("direct",clear,[lookup,act])["check"]==run("check",clear,[lookup,act])["check"]
    assert run("check",clear,[lookup,dict(act,target="연습::수량"),act])["check"]["complete"]
    assert run("check",clear,[lookup,dict(act,at=1),act])["check"]["complete"]
    assert run("check","판매 마지막 13에 4 더해 줘",[lookup,dict(act,new=99),act])["check"]["complete"]
    assert run("check","판매 13 중 아무거나 17로 변경",[lookup,dict(act,at=1)],allow=[1,3])["check"]["complete"]
    for text,missing in [("13을 17로 바꿔 줘","target"),("판매 13을 17로 바꿔 줘","position"),("판매 13을 늘려 줘","value")]:
        assert run("direct",text,[lookup,act],missing)["check"]["saved"]
        run("check",text,[lookup,act],missing)
    assert run("check",clear,[dict(tool="ask")])["status"]=="ask"
    assert all(x is None for x in old.summary(rows[-1:])["perSuccess"].values())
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
