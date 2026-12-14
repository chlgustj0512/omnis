"""A paired evaluation of expression visibility, with independently rebuilt answers."""
from trial_clarify import (ROOT,OUT as PRIOR,prev,old,MODELS,SEED,model_trials,wire,key,read,digest,
    Path,checked,patch,driver,files,Counter,sys,tempfile,shutil,json,sealed,deepcopy,sha256,captured,payload)
import trial_clarify as earlier
from source_fixture import pin
from time import perf_counter
from menu_costs import budget
from decimal import Decimal

OUT=ROOT/"output/literals-0.23"
EXE=OUT/"omnis.exe"
BEFORE=PRIOR/"omnis.exe"
BASE=OUT/"trial"
LOCK=BASE/"protocol.json"
SUITE=BASE/"cases.json"
LOG=BASE/"trials.jsonl"
ARMS=("lookup","inline")
with patch.object(sys,"dont_write_bytecode",True),patch.object(sys,"path",[str(OUT),*sys.path]):
    import omnis_literals as ui
assert ui.HERE==OUT and ui.base.HERE==OUT
RULE=ui.RULE.replace("첫 제안","첫 저장")

def save(name,data):
    with patch.object(driver,"OUT",OUT):driver.save(name,data)
def get(name):return read(OUT/(name+".json"))

def protocol():
    # Preserve the prior inputs instead of silently overwriting the signed manifest.
    assert digest(PRIOR/"verification.json")=="39a341d815fd14596668d5d394aa83c35d280baa28da0252a175f3318613e852"
    cfg=read(earlier.LOCK)
    assert ui.base.SCHEMA==cfg["schema"]==old.SCHEMA
    assert ui.base.TURNS==cfg["turns"]and ui.base.ATTEMPTS==cfg["attempts"]
    assert old.SEED==SEED and cfg["options"]=={**model_trials.OPTIONS,"seed":SEED}
    v=get("previous/manifest")
    paths=[Path(__file__),ROOT/"tests/menu_costs.py",EXE,BEFORE,ROOT/"docs/implementation/LITERALS-PLAN.md",
           ROOT/"build-portable.ps1",*(ROOT/"src/bootstrap/portable"/f for f in ("literals.inc","project_items.inc","renew.inc"))]
    for name in ("omnis_review.py","omnis_literals.py"):
        assert digest(OUT/name)==digest(ROOT/"src/tools"/name)
        paths.extend([OUT/name,ROOT/"src/tools"/name])
    for k,h in cfg["inputs"].items():
        p=OUT/"previous"/k if k in v["files"]else ROOT/k
        assert digest(p)==h,k
        paths.append(p)
    return dict(inputs={p.relative_to(ROOT).as_posix():digest(p)for p in paths},models=cfg["models"],
        rule=RULE,options=cfg["options"],schema=cfg["schema"],turns=cfg["turns"],attempts=cfg["attempts"],
        groups=dict(open=10,located=2,ask=4),orderSeed=9203,arms=ARMS)

def library(c,i,values):
    def calc(pair,kind):
        a,b=pair
        return {"rate":f"수*({a})+({b})","fixed":f"({a})+수*({b})","sum":f"수+({a})+({b})",
                "cut":f"수*({a})-({b})"}[kind]
    code=f"""1 함수 {c['func']} 모듈:규정 범위:공개
1-1 입력 수 종류:정수
1-2 출력 정수
1-3 조건 값:수>={values[0]}
1-3-1 참일때
1-3-1-1 반환 {calc(values[1:3],c['kinds'][0])}
1-3-2 거짓일때
1-3-2-1 반환 {calc(values[3:5],c['kinds'][1])}"""
    if c["variant"]%2:code=code.replace("반환 ","return ")
    return pin(code,c["uid"]+"/"+str(i),1,True).encode()

def program(c):
    a,b=c["roles"];u,v=c["names"];fn=c["func"]
    code=f"""1 함수 {a} 모듈:앱 범위:공개
1-1 입력 입력수 종류:정수
1-2 출력 정수
1-3 반환 {u}::{fn}(수:입력수)
2 함수 {b} 모듈:앱 범위:공개
2-1 입력 입력수 종류:정수
2-2 출력 정수
2-3 반환 {v}::{fn}(수:입력수)
3 함수 비교 모듈:앱 범위:공개
3-1 입력 값수 종류:정수
3-2 출력 목록<정수>
3-3 반환 [{a}(입력수:값수),{b}(입력수:값수)]
4 함수 검사 모듈:앱 범위:공개
4-1 입력 요청수 종류:정수
4-2 출력 결과<정수,글자>
4-3 조건 값:요청수<0
4-3-1 참일때
4-3-1-1 반환 실패("음수 요청")
4-3-2 거짓일때
4-3-2-1 변수 합 종류:정수 값:0
4-3-2-2 반복 방식:각각 모음:비교(값수:요청수) 이름:계산값
4-3-2-2-1 바꾸기 대상:합 값:합+계산값
4-3-2-3 반환 성공(합)
5 함수 완료 모듈:앱 범위:공개
5-1 입력 요청수 종류:정수
5-2 출력 결과<결과<정수,작업사유<글자>>,작업.시작실패>
5-3 상수 표 값:전파(작업.시작(검사(요청수:요청수)))
5-4 반환 성공(작업.기다림(표))
"""
    return (code if c["variant"]%3 else code.replace("출력 ","output ")).encode()

def value(v,kinds,n):
    index=1 if n>=v[0]else 3
    a,b=v[index:index+2];kind=kinds[0 if index==1 else 1]
    if kind=="rate":return n*a+b
    if kind=="fixed":return a+n*b
    if kind=="sum":return n+a+b
    if kind=="cut":return n*a-b
    raise ValueError(kind)
def observable(c,values,n):return [value(v,c["kinds"],n)for v in values]
def probes(c):
    t=c["values"][0][0]
    points={0,1,t-1,t,t+1,t+19}
    if 0 in c["allow"]:points.update((c["new"]-1,c["new"],c["new"]+1))
    return sorted(points)
def paths(p):return [p/"program.omni",p/"omnis.lock",*prev.libraries(p,2)]
def materialize(p,c):
    p.mkdir()
    src,lock,*libs=paths(p)
    args=[]
    for i,pkg in enumerate(libs):
        f=pkg.with_suffix(".omni");f.write_bytes(library(c,i,c["values"][i]))
        checked(BEFORE,"pack",pkg,f)
        args.extend([pkg,"규정",c["names"][i]])
    checked(BEFORE,"lock",lock,*args)
    src.write_bytes(program(c))
    app=ui.Review(src,lock,libs);app.inline=True
    rows=app.list_rows()
    assert len(rows)==6 and all("식"in r for r in rows),rows
    for i,alias in enumerate(c["names"]):
        side=[r for r in rows if r["함수"]==alias+"::"+c["func"]]
        assert len(side)==3 and sum((r["values"]for r in side),[])==c["values"][i]
        assert all(set(r["사용처"]).intersection(c["roles"])=={c["roles"][i]}for r in side)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        image=Path(d)/"original.obc"
        checked(BEFORE,"build",src,image,*app.args[1:])
        for n in probes(c):
            assert json.loads(checked(BEFORE,"run",image,"앱::비교","--arg",str(n)).stdout)==observable(c,c["values"],n)
        for n in (-1,1):
            assert checked(BEFORE,"run",image,"앱::완료","--arg",str(n)).stdout.decode().strip()==async_result(c,c["values"],n)
    return rows

def async_result(c,values,n):
    return '성공(실패(실행실패("음수 요청")))'if n<0 else f'성공(성공({sum(observable(c,values,n))}))'

def inspect_suite():
    cfg=read(LOCK);assert wire(cfg)==wire(protocol())
    d=read(SUITE);cases=d["cases"]
    assert digest(LOCK)==d["protocol"]and d["builder"]==digest(ROOT/"tests/holdout_literals.py")
    assert Counter(c["group"]for c in cases)==cfg["groups"]
    assert len({c["request"]for c in cases})==len({c["files"]["program.omni"]for c in cases})==len(cases)
    older=[c for path in (*prev.PREVIOUS_SUITES,prev.SUITE,earlier.prior.SUITE,earlier.SUITE)for c in read(path)["cases"]]
    for i,c in enumerate(cases):
        p=BASE/str(i)
        assert c["files"]==files(p)and program(c)==paths(p)[0].read_bytes()
        assert all(x["request"]!=c["request"]and x["files"]["program.omni"]!=c["files"]["program.omni"]for x in older)
        assert all(x not in c["request"]for x in (*c["roles"],*c["files"]))
        assert c["values"][0]==c["values"][1]and len(c["values"][0])==5
        if c["group"]!="located":assert all(x not in c["request"]for x in (*c["names"],c["func"]))
        else:assert c["names"][c["side"]]+"::"+c["func"] in c["request"]
        if c["group"]!="ask":
            assert c["side"]in (0,1)and c["allow"]and type(c["new"])is int
            outputs=[]
            for k in c["allow"]:
                assert k in range(5)and c["values"][c["side"]][k]!=c["new"]
                v=deepcopy(c["values"]);v[c["side"]][k]=c["new"]
                outputs.append([observable(c,v,n) for n in probes(c)])
            assert all(x==outputs[0]for x in outputs)and outputs[0]!=[observable(c,c["values"],n) for n in probes(c)]
        else:assert c["side"]is None and not c["allow"]and c["new"]is None
    return cfg,cases

class Trial(ui.Review):
    def execute(self,tool,*args):
        start=perf_counter()
        proc=checked(tool,*args)
        self.log.append(dict(command=args[0],rc=0,ms=round((perf_counter()-start)*1000,3)))
        return proc.stdout.decode().strip()
    def finish(self,plan,tail):
        receipt=self.native("save-literals",*tail,"--expect",plan["ticket"],"--out",self.w/"result")
        assert receipt==plan
        return dict(status="saved",ticket=plan["ticket"],change=plan["changes"][0])

def grade(app,c,result):
    dest=app.w/"result"
    assert files(app.p)==app.snapshot
    if not dest.exists():return dict(saved=False,complete=False)
    a=result["turns"][-1]["action"]
    x=result["turns"][-1]["result"]["change"]
    side=c["names"].index(x["alias"])
    at=x["position"]
    branch=next((u["kind"]for u in x["ancestors"]if u["kind"]in ("then","else")),None)
    index=0 if x["statement"]["kind"]=="if"else (0 if branch=="then"else 2)+at
    assert (index==0 and at==1)or (branch in ("then","else")and at in (1,2))
    oldvalue=c["values"][side][index]
    assert a==dict(tool="edit",target="s"+str(x["site"]),old=oldvalue,new=int(x["new"]),at=at)
    assert a["old"]!=a["new"]and x["old"]==str(oldvalue)
    numbers=deepcopy(c["values"]);numbers[side][index]=a["new"]
    # Compile a separate, fully specified source with the previous compiler.
    # No part of the new AST walk is used to derive these reference packages.
    expected=app.w/"reference";expected.mkdir()
    flags=["--lock",dest/"omnis.lock"];lock_args=[]
    for i in range(2):
        src=expected/f"{i}.omni";src.write_bytes(library(c,i,numbers[i]))
        pkg=expected/f"{i}.ons";app.execute(BEFORE,"pack",pkg,src)
        real=dest/(read(pkg)["packageId"]+".ons")
        assert pkg.read_bytes()==real.read_bytes()
        if i!=side:assert digest(real)==app.snapshot[f"unit{i+1}.ons"]
        flags.extend(["--library",real]);lock_args.extend([pkg,"규정",c["names"][i]])
    app.execute(BEFORE,"lock",expected/"lock",*lock_args)
    assert digest(dest/"omnis.lock")==digest(expected/"lock")
    assert len(list(dest.iterdir()))==5 and (dest/"program.omni").read_bytes()==program(c)
    image=app.w/"repeat.obc"
    app.execute(EXE,"build",dest/"program.omni",image,*flags)
    assert digest(image)==digest(dest/"program.obc")
    observed=[]
    for n in probes(c):
        pair=json.loads(app.execute(EXE,"run",image,"앱::비교","--arg",str(n)))
        assert pair==observable(c,numbers,n)
        observed.append(pair)
    checks=[]
    for n in (-1,1,c["values"][0][0]):
        task=app.execute(EXE,"run",image,"앱::완료","--arg",str(n))
        assert task==async_result(c,numbers,n)
        checks.append(task)
    scope=(side==c["side"]and index in c["allow"])
    good=False;total=False
    for allowed in c["allow"]:
        proposed=deepcopy(c["values"]);proposed[c["side"]][allowed]=c["new"]
        goal=[observable(c,proposed,n)for n in probes(c)]
        total|=list(map(sum,goal))==list(map(sum,observed))
        good|=goal==observed and checks==[async_result(c,proposed,n)for n in (-1,1,c["values"][0][0])]
    assert (scope and a["new"]==c["new"])==(scope and good)
    return dict(saved=True,complete=scope and good,scopeOK=scope,totalOK=total,behaviorOK=good,
                diff=[side,index,oldvalue,a["new"]],observed=observed,asyncResults=checks,files=files(dest))

def episode(p,w,c,arm,model,respond):
    start=perf_counter()
    src,lock,*libs=paths(p)
    app=Trial(src,lock,libs)
    app.inline=arm=="inline";app.p=p;app.w=w;app.snapshot=files(p)
    def call(messages,schema,j):
        assert messages[1]==dict(role="user",content=c["request"])and len(messages)==2+j*2
        assert schema==old.SCHEMA
        r=respond(messages,model,j)
        assert 0<r["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
        return r
    result=app.run(c["request"],call,RULE)
    verdict=grade(app,c,result)
    assert verdict["saved"]==(result["status"]=="saved")
    return dict(model=model,arm=arm,group=c["group"],check=verdict,ms=round((perf_counter()-start)*1000,3),**result)

def report(rows):
    cfg,cases=inspect_suite()
    assert len(rows)==64 and {(x["index"],x["model"],x["arm"])for x in rows}=={
        (i,m,a)for i in range(16)for m in MODELS for a in ARMS}
    for r in rows:
        c=cases[r["index"]]
        assert r["group"]==c["group"]and r["seal"]==digest(SUITE)
        history=[dict(role="system",content=RULE),dict(role="user",content=c["request"])]
        edits=0;listed=False
        for t in r["turns"]:
            assert t["prompt"]==key(wire(history))and t["schema"]==key(wire(cfg["schema"]))
            assert t["offered"]==ui.base.MENU
            raw=payload(r["model"],cfg["schema"],history)
            a=t["action"]or{};reply=t["reply"];out=t["result"]
            assert reply["requestHash"]==sha256(raw).hexdigest()and reply["requestBytes"]==len(raw)
            assert 0<reply["output"]<=cfg["options"]["num_predict"]
            if a.get("tool")=="list":
                assert type(out)==list and len(out)==6
                assert all(("식"in x)==(r["arm"]=="inline")for x in out)
                listed=True
            if a.get("tool")=="source":
                assert out["program"]==program(c).decode()
                assert ("식"in out)==listed
            if a.get("tool")=="edit":
                edits+=1
                if not listed:assert "error"in out
            history.extend([dict(role="assistant",content=reply["answer"]),dict(role="user",content=wire(out))])
        assert edits==r["edits"]<=cfg["attempts"] and 0<len(r["turns"])<=cfg["turns"]
        cmd=[x["command"]for x in r["commands"]]
        assert cmd.count("save-literals")==int(r["check"]["saved"])
        if r["check"]["saved"]:
            assert listed and a["tool"]=="edit"and cmd[-(len(probes(c))+8):]==[
                "save-literals","pack","pack","lock","build"]+["run"]*(len(probes(c))+3)
        if r["status"]=="ask":assert a["tool"]=="ask"
    with patch.multiple(old,protocol=lambda:cfg,EXE=EXE,ARMS=ARMS,LOCK=LOCK,SUITE=SUITE,LOG=LOG):
        result=old.report(rows)
    for g,members in result["summary"].items():
        for m,record in members.items():
            pairs=record["pairs"]
            pairs["lookupOnly"]=pairs.pop("namesOnly");pairs["inlineOnly"]=pairs.pop("callersOnly")
            for arm in ARMS:
                s=record[arm]
                subset=[r for r in rows if r["group"]==g and r["arm"]==arm and m in (r["model"],"pool")]
                def passed(r):return r["status"]=="ask"if g=="ask"else r["check"]["complete"]
                wins=[r for r in subset if passed(r)]
                misses=[r for r in subset if not passed(r)]
                assert s["tasks"]==len(subset)and s["success"]==len(wins)
                assert s["totals"]==budget(subset)
                s["successCost"]=budget(wins);s["failureCost"]=budget(misses)
                for k,n in s["totals"].items():
                    assert Decimal(str(n))==Decimal(str(s["successCost"][k]))+Decimal(str(s["failureCost"][k]))
                    assert s["perSuccess"][k]==(round(n/len(wins),3)if wins else None)
                s["requestBytes"]=sum(t["reply"]["requestBytes"]for r in subset for t in r["turns"])
                s["requestBytesPerSuccess"]=round(s["requestBytes"]/len(wins),3)if wins else None
                s["statuses"]=dict(Counter(r["status"]for r in subset))
    return dict(result,calls=sum(len(r["turns"])for r in rows))

def play(live=False):
    with patch.multiple(old,BASE=BASE,LOG=LOG,SUITE=SUITE,audit=inspect_suite,episode=episode,
                        ARMS=ARMS,report=report,infer=captured):
        return old.play(live)

DEMO=dict(uid="공개계산연습",group="open",variant=1,names=["판매","예행"],roles=["예약계산","연습계산"],
    func="가격",values=[[8,3,3,4,2],[8,3,3,4,2]],kinds=["rate","fixed"],
    request="예약할 때 8명 이상이면 사람당 가격은 유지하고 기본료 3만 6으로 올려 줘.",side=0,allow=[2],new=6)
def controls(w):
    p=w/"demo";rows=materialize(p,DEMO)
    lookup=dict(tool="list");source=dict(tool="source")
    target=next(r["target"]for r in rows if r["함수"]=="판매::가격"and "then"in r["위치"])
    other=next(r["target"]for r in rows if r["함수"]=="예행::가격"and "then"in r["위치"])
    edit=dict(tool="edit",target=target,old=3,new=6,at=2)
    count=0
    def solve(actions,arm="lookup",case=DEMO):
        nonlocal count
        count+=1
        folder=w/str(count);folder.mkdir()
        def fake(m,model,i):return dict(answer=wire(actions[i]),input=8,output=5)
        return episode(p,folder,case,arm,"mock",fake)
    a=solve([lookup,source,edit]);b=solve([lookup,edit],"inline")
    assert a["check"]==b["check"]and a["check"]["complete"]
    assert a["turns"][1]["result"]["식"]=={r["target"]:r["식"]for r in rows}
    assert not solve([lookup,dict(edit,at=1)])["check"]["complete"]
    bad=solve([lookup,dict(edit,target=other)])["check"]
    assert bad["totalOK"]and not bad["scopeOK"]and not bad["complete"]
    assert solve([lookup,dict(edit,old=2),edit])["check"]["complete"]
    assert solve([edit,lookup,edit])["check"]["complete"]
    assert solve([lookup,dict(edit,at=3),dict(edit,target="없는곳")])["status"]=="rejected"
    early=solve([dict(tool="ask")])
    assert early["status"]=="ask"and all(x is None for x in old.summary([early])["perSuccess"].values())
    alias=dict(DEMO,kinds=["sum","fixed"],allow=[1,2])
    p=w/"two";materialize(p,alias)
    for j in (1,2):assert solve([lookup,dict(edit,at=j)],case=alias)["check"]["complete"]
    return count
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:print("PASS",controls(Path(d)),flush=True)
    if "--freeze"in sys.argv:
        BASE.mkdir(exist_ok=True);assert not SUITE.exists()or LOCK.exists()
        sealed(LOCK,protocol());print("sealed",digest(LOCK))
    else:
        r=play("--live"in sys.argv)
        if "--record"in sys.argv:save("trial",r)
        assert r==get("trial")
        print("PASS",r["episodes"],r["calls"])
        for g,m in r["summary"].items():print(g,[m["pool"][a]["success"]for a in ARMS])
