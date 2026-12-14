"""Read-only comparison changes the model context, never the authorization policy."""
from run_spans import t
from trial_spans import *
import run_spans
import explore_spans
import lookup_spans
import check_contrast as checks
import successor_lab
from contextlib import nullcontext
from types import SimpleNamespace
with patch.object(sys,"path",[str(TOOLS),*sys.path]),patch.object(sys,"dont_write_bytecode",True):
    import omnis_examples as reader

OUT=ROOT/"output/contrast-0.23";EXE=OUT/"omnis.exe"
BASE=OUT/"trial";LOCK=BASE/"protocol.json";PROJECTS=BASE/"projects.json";SUITE=BASE/"cases.json"
LOG=BASE/"trials.jsonl";RESPONSES=BASE/"responses.jsonl"
PLAN=ROOT/"docs/implementation/CONTRAST-PLAN.md";PREV=t.OUT/"verification.json"
ARMS=("names","examples")
GROUPS={"single":[12,1],"located":[2,1],"ask":[2,1]}
lines=before.lines
append=before.append
def protocol():
    cfg=run_spans.protocol()
    assert reader.PROMPT==explore_spans.PROMPT
    cfg.update(groups=GROUPS,order=10703,routes=list(ARMS),prompt=reader.PROMPT,model=MODEL,examples=reader.SAMPLES)
    paths=[Path(__file__),PREV,PLAN,EXE,OUT/"checks.json",TOOLS/"omnis_examples.py",
           checks.KERNEL,checks.ENGINE,ROOT/"src/bootstrap/portable/contrast.inc",
           *[Path(m.__file__)for m in (run_spans,t,explore_spans,lookup_spans,checks,successor_lab)]]
    cfg["files"].update({f.relative_to(ROOT).as_posix():digest(f)for f in paths})
    return json.loads(wire(cfg))
def data():
    import projects_contrast as corpus,requests_contrast as prompts
    cfg=protocol()
    with patch.multiple(before,BASE=BASE,SUITE=SUITE,PROJECTS=PROJECTS,LOCK=LOCK,GROUPS=GROUPS,protocol=lambda:cfg),\
         patch.dict(sys.modules,projects_phrases=corpus,requests_phrases=prompts):
        _,projects,cases,lib=before.data()
    extra={step["request"]for case in read(lookup_spans.SUITE)["cases"] for step in case["steps"]}
    assert not any(a["steps"][0]["request"]in extra for a in cases)
    earlier={h for p in read(lookup_spans.PROJECTS)["projects"]for n,h in p["files"].items() if n.endswith(".omni")}
    assert not any(h in earlier for p in projects for n,h in p["files"].items() if n.endswith(".omni"))
    return cfg,projects,cases,lib
def schedule(cfg,cases):
    rng=random.Random(cfg["order"])
    for j,i in enumerate(rng.sample(range(len(cases)),len(cases))):
        for a in ARMS[::(-1 if j%2 else 1)]:yield i,a

def evaluate(i,c,case,lib,w,fetch,arm):
    trace={}
    def choose(q,p,invoke,turn):
        return reader.choose(q,p,invoke,turn,arm=="examples",trace)
    def review(*args,**kw):
        result=anchor.review(*args,**kw)
        if result["status"] in ("review","saved"):
            assert result["review"]["plan"]["session"]==trace["session"]
        return result
    with patch.multiple(t,BASE=BASE,EXE=EXE,choose=choose,anchor=SimpleNamespace(review=review)):
        r,=t.evaluate(i,c,case,lib,w,fetch,["spans"])
    r.update(route=arm,trace=trace,identity=f"{i}.{arm}")
    return r

def play(live):
    cfg,projects,cases,lib=data()
    history=lines(LOG);turns=lines(RESPONSES)
    keys={(r["project"],r["route"],r["turn"]):r for r in turns}
    assert len(keys)==len(turns)
    with driver.old.server() if live else nullcontext() as tags:
        if live:
            assert tags[MODEL]==cfg["hash"]
            start=perf_counter()
            driver.model_trials.api("/api/generate",dict(model=MODEL,prompt="",stream=False,keep_alive="10m",options=cfg["options"]))
            append(BASE/"loads.jsonl",dict(ms=round(1000*(perf_counter()-start),3)))
        for pos,(i,arm) in enumerate(schedule(cfg,cases)):
            if live and pos<len(history):
                assert history[pos]["identity"]==f"{i}.{arm}"
                continue
            def fetch(project,j,msg,schema):
                assert project==i and j in (0,1)
                key=(project,arm,j)
                if key not in keys:
                    assert live
                    reply=driver.captured(msg,driver.SEED,MODEL,schema)
                    entry=dict(project=i,route=arm,turn=j,messages=list(msg),schema=schema,reply=reply,suite=digest(SUITE))
                    append(RESPONSES,entry)
                    keys[key]=entry
                entry=keys[key]
                assert entry["messages"]==msg and entry["schema"]==schema and entry["suite"]==digest(SUITE)
                assert entry["reply"]["requestHash"]==sha256(driver.payload(MODEL,schema,msg)).hexdigest()
                return entry["reply"]
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
                row=evaluate(i,projects[i],cases[i],lib,Path(d),fetch,arm)
            if pos<len(history):
                ref=history[pos]
                assert dict(row,ms=ref["ms"],searchMs=ref["searchMs"])==ref,row["identity"]
            else:
                assert live
                append(LOG,row)
            print(pos+1,row["identity"],row["status"],row["complete"],flush=True)

def report():
    cfg,projects,cases,lib=data()
    rows=lines(LOG);turns=lines(RESPONSES)
    assert [(r["project"],r["route"])for r in rows]==list(schedule(cfg,cases))
    assert [(a["project"],a["route"],a["turn"])for a in turns]==[
        (r["project"],r["route"],j)for r in rows for j in range(r["modelCalls"])]
    for r in rows:
        i,a=r["project"],r["route"]
        case=cases[i];job,=case["steps"]
        history=[h for h in turns if h["project"]==i and h["route"]==a]
        assert history[0]["messages"]==[dict(role="system",content=reader.PROMPT),dict(role="user",content=job["request"])]
        assert r["group"]==case["group"] and r["ms"]>=r["searchMs"]>0 and not r["retries"]
        assert r["modelCalls"] in (1,2)
        expected=["literals"]+(["build","contrast"] if a=="examples" else [])
        assert [cmd for phase,cmd in r["calls"]if phase=="search"]==(expected if len(history)==2 else [])
        assert r["calls"].count(["publish","save-linked"])==int(r["saved"])
        for turn in history:
            assert turn["suite"]==digest(SUITE)
            assert turn["reply"]["requestHash"]==sha256(driver.payload(MODEL,turn["schema"],turn["messages"])).hexdigest()
        for k,v in (("inputTokens","input"),("outputTokens","output")):
            assert r[k]==sum(h["reply"][v]for h in history)
        if len(history)==2:
            data0=r["trace"]
            assert wire(data0["catalog"]) in history[1]["messages"][-1]["content"]
            if a=="examples":
                d=data0["evidence"]
                assert d["selectorSha256"]==digest(checks.ENGINE) and d["selected"]==[2,3] and not d["unresolved"]
            else:assert data0["evidence"] is None
        if r["saved"]:
            assert r["trace"]["session"]==r["review"]["plan"]["session"]
        if r["complete"]:
            assert r["saved"] and r["observed"]==r["target"] and len(r["target"])==14 and r["scope"]
            assert r["calls"].count(["grade","run"])==14 and r["review"]["checksPassed"]
    summary={}
    ids={}
    for g in GROUPS:
        summary[g]={};ids[g]={}
        for arm in ARMS:
            part=[r for r in rows if r["route"]==arm and r["group"]==g]
            summary[g][arm]=before.stats(part,projects)
            ids[g][arm]=sorted(r["project"]for r in part if r["complete"])
    return dict(episodes=len(rows),actualModelCalls=len(turns),summary=summary,done=ids,
                protocol=digest(LOCK),suite=digest(SUITE),projects=digest(PROJECTS),log=digest(LOG),responses=digest(RESPONSES))
if __name__=="__main__":
    assert __debug__
    if "--freeze"in sys.argv:
        assert digest(PREV)=="7df38fc04b3d4d56cb7494c022f5f70b5a2253a2943616f6bba34623d52a4b9c"
        assert not PROJECTS.exists() and not SUITE.exists()
        BASE.mkdir(exist_ok=True)
        driver.sealed(LOCK,protocol())
        print("FROZEN",digest(LOCK))
    else:
        if "--live"in sys.argv:play(True)
        if "--replay"in sys.argv:play(False)
        result=report()
        if "--live"in sys.argv:driver.sealed(OUT/"trial.json",result)
        assert result==read(OUT/"trial.json")
        print("PASS",result["episodes"],result["actualModelCalls"],result["done"])
