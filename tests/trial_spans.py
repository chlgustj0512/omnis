"""One trace of tool use per task. Both paired editors pay for that full trace."""
from phrases_lab import *
import trial_phrases as before
with patch.object(sys,"path",[str(TOOLS),*sys.path]),patch.object(sys,"dont_write_bytecode",True):
    import omnis_anchors as anchor
OUT=ROOT/"output/spans-0.23"
BASE=OUT/"trial"; LOCK=BASE/"protocol.json";PROJECTS=BASE/"projects.json";SUITE=BASE/"cases.json"
EXE=OUT/"omnis.exe"; LOG=BASE/"trials.jsonl";RESPONSES=BASE/"responses.jsonl"
PLAN=ROOT/"docs/implementation/SPANS-PLAN.md"
GROUPS={"single":[8,1],"located":[1,1],"ask":[2,1]}
ROUTES=["phrases","spans"]; MODEL=MODELS[0]
PREV=before.OUT/"verification.json"
PROMPT="""프로젝트 수정 도구입니다. 사용자 요청만 보고 먼저 목록을 호출해 이 프로젝트의 사용처와 연결된 함수들을 조회하세요.
목록을 받은 뒤 요청에 맞는 사용처 하나와 적용 기준 하나를 골라 수정 도구로 보내세요.
기준은 한 번만 내는 고정값, 첫 수량에 비례, 둘째 수량에 비례, 두 수량의 곱에 비례 중 하나입니다.
이름이나 기준이 불분명하면 대상질문 또는 기준질문으로 끝내세요. 임의로 고르지 마세요."""
def schema(**fields):
    return dict(type="object",properties={k:dict(type="string",enum=v) for k,v in fields.items()},
                required=list(fields),additionalProperties=False)
FIRST=schema(도구=["목록","대상질문","기준질문"])
RULES=["고정","첫째","둘째","곱"]
def protocol():
    files=[Path(__file__),TOOLS/"omnis_anchors.py",TOOLS/"omnis_phrases.py",PLAN,EXE,PREV,
           ROOT/"src/bootstrap/원문구간.omni",ROOT/"src/bootstrap/portable/spans.inc",
           IMAGE,READER,prev.EXE,*[Path(t.__file__) for t in (before,old,prev,driver,driver.old,driver.model_trials)]]
    return dict(model=MODEL,hash=read(before.LOCK)["models"][MODEL],seed=driver.SEED,options=driver.model_trials.OPTIONS,
                groups=GROUPS,order=10616,routes=ROUTES,prompt=PROMPT,responses=2,retries=0,saves=1,
                files={p.relative_to(ROOT).as_posix():digest(p) for p in files})
def data():
    import projects_spans as corpus
    import requests_spans as prompts
    with patch.multiple(before,BASE=BASE,SUITE=SUITE,PROJECTS=PROJECTS,LOCK=LOCK,GROUPS=GROUPS,protocol=protocol),\
         patch.dict(sys.modules,projects_phrases=corpus,requests_phrases=prompts):
        return before.data()
def choose(q,p,invoke,turn):
    messages=[dict(role="system",content=PROMPT),dict(role="user",content=q)]
    def ask(s):
        answer=turn(messages,s)
        messages.append(dict(role="assistant",content=answer))
        try:r=json.loads(answer,object_pairs_hook=ph.core.unique)
        except (ValueError,TypeError):return {}
        if type(r)!=dict or set(r)!=set(s["properties"]) or any(v not in s["properties"][k]["enum"] for k,v in r.items()):
            return {}
        return r
    r=ask(FIRST)
    if r.get("도구")=="목록":
        listing=invoke("literals",*ph.core.flags(p),"--context",1,128)
        meta=read(p/"goals.json");index=ph.core.discover(meta,listing)
        catalog={"사용처와 함수":index,"첫째":meta["axes"][0],"둘째":meta["axes"][1]}
        messages.append(dict(role="user",content="목록 조회 결과\n"+wire(catalog)))
        r=ask(schema(도구=["수정","대상질문","기준질문"],사용처=[*index,"모름"],기준=RULES+["모름"]))
        if r.get("도구")=="수정" and r["사용처"] in index and r["기준"] in RULES:
            return dict(status="chosen",role=r["사용처"],rule=RULES.index(r["기준"])+1)
    if r.get("도구") in ("대상질문","기준질문"):
        return ph.core.ask("ask-target" if r["도구"]=="대상질문" else "ask-basis")
    return ph.core.hold("shape")

def evaluate(i,c,case,lib,w,fetch,order):
    job,=case["steps"];q=job["request"];p=BASE/str(i)
    common=[];answers=[];start=perf_counter()
    def discover(*args):
        common.append(["search",args[0]])
        return decode(call(*map(str,args),exe=EXE))
    def turn(messages,s):
        t=fetch(i,len(answers),messages,s)
        answers.append(t)
        return t["answer"]
    choice=choose(q,p,discover,turn)
    common_ms=round(1000*(perf_counter()-start),3)
    for mode in order:
        start=perf_counter();phase="review";commands=list(common)
        def execute(*args):
            commands.append([phase,args[0]])
            return call(*map(str,args),exe=prev.EXE if phase=="grade" else EXE)
        def invoke(*args):return decode(execute(*args))
        row=dict(project=i,step=1,route=mode,group=case["group"],choice=choice,searchMs=common_ms,
                 calls=commands,retries=0,modelCalls=len(answers),complete=False,saved=False,
                 inputTokens=sum(t["input"] for t in answers),outputTokens=sum(t["output"] for t in answers))
        dest=w/mode
        fn=anchor.review if mode=="spans" else ph.review
        r=choice
        if choice["status"]=="chosen":
            r=fn(p,q,IMAGE,invoke)
            if r["status"]=="review" and any(choice[k]!=r["intent"][k] for k in ("role","rule")):
                r=ph.core.hold("disagreement")
        if r["status"]=="review":
            phase="publish"
            saved=fn(p,q,IMAGE,invoke,proof=r["proof"],out=dest)
            assert saved["status"]=="saved" and saved["review"]==r["review"]
            row.update(saved=True,review=saved["review"],proof=r["proof"],evidence=r.get("evidence"))
            if case["group"]!="ask":
                phase="grade";stage=w/(mode+"-grade");stage.mkdir()
                row.update(old.oracle(p,dest,c,stage,[r["review"]],[job],lib,execute))
        else:assert not dest.exists()
        row.update(status="saved" if row["saved"] else r["status"],reason=r.get("reason"))
        if case["group"]=="ask":
            row["answered"]=r["status"]=="ask" and job["question"]==r["reason"]
        assert signature(p)==c["files"]
        row.update(ms=round(common_ms+1000*(perf_counter()-start),3))
        yield row

def schedule(cfg,cases):
    rng=random.Random(cfg["order"])
    for i in rng.sample(range(len(cases)),len(cases)):
        yield i,rng.sample(ROUTES,len(ROUTES))
def play(live):
    cfg,projects,cases,lib=data()
    records=before.lines(LOG);replies=before.lines(RESPONSES)
    entries={(t["project"],t["turn"]):t for t in replies}
    def fetch(i,j,msg,schema):
        key=(i,j)
        if key not in entries:
            assert live
            reply=driver.captured(msg,driver.SEED,MODEL,schema)
            entry=dict(project=i,turn=j,messages=list(msg),schema=schema,reply=reply,suite=digest(SUITE))
            before.append(RESPONSES,entry);entries[key]=entry
        e=entries[key]
        assert e["messages"]==msg and e["schema"]==schema and e["suite"]==digest(SUITE)
        assert e["reply"]["requestHash"]==sha256(driver.payload(MODEL,schema,msg)).hexdigest()
        return e["reply"]
    offset=0
    with driver.old.server() if live else before.nullcontext() as tags:
        if live:
            assert tags[MODEL]==cfg["hash"]
            t=perf_counter()
            driver.model_trials.api("/api/generate",dict(model=MODEL,prompt="",stream=False,keep_alive="10m",options=cfg["options"]))
            before.append(BASE/"loads.jsonl",dict(ms=round(1000*(perf_counter()-t),3)))
        for i,order in schedule(cfg,cases):
            if live and offset+2<=len(records):
                assert [(r["route"],r["project"])for r in records[offset:offset+2]]==[(k,i)for k in order]
                offset+=2;continue
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
                for r in evaluate(i,projects[i],cases[i],lib,Path(d),fetch,order):
                    if offset<len(records):
                        prevrow=records[offset]
                        assert dict(r,ms=prevrow["ms"],searchMs=prevrow["searchMs"])==prevrow,i
                    else:
                        assert live
                        before.append(LOG,r)
                    offset+=1
                    print(i,r["route"],r["status"],r["complete"],flush=True)
    assert offset==22
def report():
    cfg,projects,cases,lib=data()
    rows=before.lines(LOG);answers=before.lines(RESPONSES)
    assert [(r["project"],r["route"])for r in rows]==[(i,k)for i,order in schedule(cfg,cases)for k in order]
    assert sum(r["modelCalls"] for r in rows)==len(answers)*2
    for i,case in enumerate(cases):
        pair=[r for r in rows if r["project"]==i]
        turns=[a for a in answers if a["project"]==i]
        assert turns[0]["messages"]==[dict(role="system",content=PROMPT),dict(role="user",content=case["steps"][0]["request"])]
        assert [a["turn"]for a in turns]==list(range(len(turns))) and len(turns) in (1,2)
        for r in pair:
            assert r["group"]==case["group"] and r["choice"]==pair[0]["choice"]
            assert r["ms"]>=r["searchMs"]>0 and not r["retries"]
            assert r["calls"].count(["publish","save-linked"])==int(r["saved"])
            for k,v in (("inputTokens","input"),("outputTokens","output")):
                assert r[k]==sum(a["reply"][v]for a in turns)
            if r["complete"]:
                assert r["saved"] and r["scope"] and r["observed"]==r["target"] and len(r["target"])==14
                assert r["calls"].count(["grade","run"])==14 and r["review"]["checksPassed"]
    return dict(episodes=len(rows),actualModelCalls=len(answers),protocol=digest(LOCK),projects=digest(PROJECTS),
                suite=digest(SUITE),log=digest(LOG),responses=digest(RESPONSES),
                summary={g:{a:before.stats([r for r in rows if (r["group"],r["route"])==(g,a)],projects)
                            for a in ROUTES}for g in GROUPS})
if __name__=="__main__":
    assert __debug__
    if "--freeze" in sys.argv:
        assert digest(PREV)=="4418c5ca50f627ade1e0db5148d8a7f9699a991c70b69645f7130f3ac1fed5b1"
        BASE.mkdir(exist_ok=True)
        assert not PROJECTS.exists() and not SUITE.exists()
        driver.sealed(LOCK,protocol());print("FROZEN",digest(LOCK))
    else:
        if "--live" in sys.argv:play(True)
        if "--replay" in sys.argv:play(False)
        result=report()
        if "--live" in sys.argv:driver.sealed(OUT/"trial.json",result)
        assert result==read(OUT/"trial.json")
        print("PASS",result["episodes"],result["actualModelCalls"])
