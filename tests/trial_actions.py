"""Freeze first, build unseen cases next, run once and replay without new model calls."""
from item_actions import *
import trial_unseen as old
import action_editor as editor
from action_editor import ARMS,SCHEMAS,RULES
from trial_unseen import MODELS,SEED,model_trials,sealed
from collections import Counter
BASE=OUT/"trial"
LOCK=BASE/"protocol.json"
SUITE=BASE/"cases.json"
LOG=BASE/"trials.jsonl"
def protocol():
    prior=read(old.LOCK)
    sources={k:digest(ROOT/k)for k in prior["inputs"]}
    assert sources==prior["inputs"]
    for k in ["tests/item_actions.py","tests/action_editor.py","tests/trial_actions.py",
              "docs/implementation/ITEM-ACTIONS-PLAN.md",EXE.relative_to(ROOT).as_posix(),"src/bootstrap/portable/project_items.inc"]:
        sources[k]=digest(ROOT/k)
    return dict(inputs=sources,models=prior["models"],options=prior["options"],arms=ARMS,
        rules=RULES,schemas=SCHEMAS,turns=old.TURNS,attempts=old.ATTEMPTS,
        groups=dict(open=12,located=2,ask=2),orderSeed=8801)

def inspect_suite():
    cfg=read(LOCK);assert wire(cfg)==wire(protocol())
    d=read(SUITE);cases=d["cases"]
    assert digest(LOCK)==d["protocol"]and d["builder"]==digest(ROOT/"tests/holdout_actions.py")
    assert Counter(r["group"] for r in cases)==cfg["groups"]
    assert Counter(r["intent"]for r in cases if r["group"]=="open")=={"amount":8,"value":4}
    assert len({r["request"]for r in cases})==len(cases)
    for i,c in enumerate(cases):
        assert c["files"]==files(BASE/str(i))
        assert all(x not in c["request"]for x in (*c["roles"],*c["files"]))
        if c["group"]!="located":assert all(x not in c["request"]for x in (*c["names"],c["func"]))
        if c["group"]!="ask":assert c["allow"]and c["side"]in (0,1)and c["delta"]
        else:assert c["allow"]==[]and c["side"]is None and c["delta"]is None
    return cfg,cases

def report(data):
    cfg,cases=inspect_suite()
    assert len(data)==len({(r["model"],r["index"],r["arm"])for r in data})==64
    result={}
    for group in [*cfg["groups"],"amount","value"]:
        result[group]={}
        for m in [*MODELS,"pool"]:
            items=[r for r in data if m in (r["model"],"pool") and (r["group"]==group or
                (r["group"]=="open"and cases[r["index"]]["intent"]==group))]
            stats={};outcomes=[]
            for arm in ARMS:
                rows=[r for r in items if r["arm"]==arm]
                stats[arm]=old.summary(rows)
                sent=[t["action"]for r in rows for t in r["turns"]if "delta"in(t["action"]or{})]
                used=[r for r in rows if r["check"]["saved"]and "delta"in r["turns"][-1]["action"]]
                stats[arm].update(deltaTries=len(sent),deltaSaves=len(used),deltaComplete=sum(r["check"]["complete"]for r in used))
                outcomes.append({(r["model"],r["index"]):r["status"]=="ask"if group=="ask"else r["check"]["complete"]for r in rows})
            a,b=outcomes
            assert a.keys()==b.keys()and 2*len(a)==len(items)
            stats["pairs"]={k:sum((a[i],b[i])==v for i in a)for k,v in
                dict(both=(True,True),setOnly=(True,False),choiceOnly=(False,True),neither=(False,False)).items()}
            result[group][m]=stats
    return dict(protocol=digest(LOCK),suite=digest(SUITE),raw=digest(LOG),binary=digest(EXE),summary=result,
        episodes=len(data),calls=sum(len(r["turns"])for r in data))
def play(live=False):
    def respond(messages,seed,m,unused):
        arm,=[a for a in ARMS if RULES[a]==messages[0]["content"]]
        return editor.base.infer(messages,seed,m,SCHEMAS[arm])
    with patch.multiple(old,BASE=BASE,LOG=LOG,SUITE=SUITE,audit=inspect_suite,episode=editor.episode,
                        ARMS=ARMS,report=report,infer=respond):
        return old.play(live)

def controls(w):
    nums=[[13,814,13]]*2
    roles=["판매표시","연습표시"]
    p=w/"known";editor.fixture(p,"market",["판매","연습"],roles,"수량",nums,2)
    case=dict(group="open",side=0,allow=[1,3],delta=-17,values=nums,roles=roles,request="판매 쪽의 13 한 곳만 17 줄여 줘")
    edit=dict(tool="edit",target="판매::수량",old=13,at=3)
    assert editor.parse("choice",wire(dict(edit,new=-4,delta=-17)))is None
    assert editor.parse("set",wire(dict(edit,delta=-17)))is None
    assert editor.parse("choice",wire(dict(edit,delta=True)))is None
    runs=[]
    for i,(a,v)in enumerate([("set",dict(edit,new=-4)),("choice",dict(edit,delta=-17)),
          ("choice",dict(edit,delta=-17,at=1)),("choice",dict(edit,delta=-17,target="연습::수량")),
          ("choice",dict(edit,delta=-18)),("choice",dict(edit,delta=-7))]):
        tmp=w/str(i);tmp.mkdir()
        def fake(messages,m,j):
            assert messages[1]["content"]==case["request"]
            return dict(input=20,output=6,ms=1,answer=wire([dict(tool="list"),v][j]))
        r=editor.episode(p,tmp,case,a,"test",fake)
        runs.append(r["check"])
    assert runs[0]==runs[1]and [r["complete"]for r in runs]==[True]*3+[False]*3
    assert runs[3]["totalOK"]and not runs[3]["scopeOK"]
    assert runs[5]["asyncResult"]=="성공(성공(6))"and "음수 항목"in runs[0]["asyncResult"]
    return runs
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    copy()
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:print("PASS controls",len(controls(Path(d))),flush=True)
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
