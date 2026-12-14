"""Compare identical requests and edit authority. Only the list of offered tools changes."""
from item_actions import (ROOT,OUT as PRIOR,Path,sys,tempfile,checked,digest,read,json,driver,
                          patch,shutil,wire,key,pin,files)
import trial_unseen as old
import trial_actions as previous
import action_editor as editor
from trial_unseen import MODELS,SEED,model_trials,sealed
from collections import Counter
from time import perf_counter
from copy import deepcopy

OUT=ROOT/"output/edit-menu-0.23"
EXE=OUT/"omnis.exe"
BASE=OUT/"trial"
LOCK=BASE/"protocol.json"
SUITE=BASE/"cases.json"
LOG=BASE/"trials.jsonl"
ARMS=("always","gated")
PREVIOUS_SUITES=(old.SUITE,previous.SUITE)
with patch.object(sys,"dont_write_bytecode",True),patch.object(sys,"path",[str(OUT),*sys.path]):
    import omnis_review as review
assert review.HERE==OUT

def save(name,data):
    with patch.object(driver,"OUT",OUT):driver.save(name,data)
def get(name):return read(OUT/(name+".json"))

def protocol():
    prior=read(previous.LOCK)
    assert wire(prior)==wire(previous.protocol())
    assert digest(EXE)==digest(PRIOR/"omnis.exe")==read(PRIOR/"verification.json")["binary"]
    assert review.RULE.replace("첫 제안","첫 저장")==old.RULE and review.SCHEMA==old.SCHEMA
    assert review.TURNS==old.TURNS==4 and review.ATTEMPTS==old.ATTEMPTS==2
    assert prior["options"]=={**model_trials.OPTIONS,"seed":SEED}
    sources=dict(prior["inputs"])
    paths=[Path(__file__),ROOT/"docs/implementation/EDIT-MENU-PLAN.md",EXE,OUT/"menu.obc",
           ROOT/"experiments/ai_view/model_trials.py"]
    for name in ("omnis_review.py","편집순서.omni"):
        a=ROOT/"src/tools"/name;b=OUT/name
        assert digest(a)==digest(b)
        paths.extend((a,b))
    for p in paths:sources[p.relative_to(ROOT).as_posix()]=digest(p)
    return dict(inputs=sources,models=prior["models"],options=prior["options"],arms=ARMS,
        rule=old.RULE,schema=old.SCHEMA,turns=old.TURNS,attempts=old.ATTEMPTS,
        groups=dict(open=10,located=2,ask=4),orderSeed=8901)

def libraries(p,n):
    return [p/f"unit{i+1}.ons"for i in range(n)]

def fixture(p,uid,names,roles,func,values,variant):
    n=len(names)
    assert 2<=n<=4 and n==len(set(names))==len(set(roles))==len(values)
    if n==2:return editor.fixture(p,uid,names,roles,func,values,variant)
    p.mkdir()
    args=[];code=[]
    for i,(alias,role,nums,pkg)in enumerate(zip(names,roles,values,libraries(p,n)),1):
        text=f"1 함수 {func} 모듈:자료 범위:공개\n1-1 출력 목록<정수>\n1-2 반환 "+wire(nums)
        src=pkg.with_suffix(".omni")
        src.write_bytes(pin(text,uid+"/"+str(i),1,True).encode())
        checked(EXE,"pack",pkg,src)
        args.extend([pkg,"자료",alias])
        code.append(f"{i} 함수 {role} 모듈:앱 범위:공개\n{i}-1 출력 목록<정수>\n{i}-2 반환 경유{i}()")
    checked(EXE,"lock",p/"omnis.lock",*args)
    for i,name in enumerate(names,1):
        j=n+i
        code.append(f"{j} 함수 경유{i} 모듈:앱 범위:공개\n{j}-1 출력 목록<정수>\n{j}-2 반환 {name}::{func}()")
    j=2*n+1
    code.extend([f"{j} 함수 주함수 모듈:앱 범위:공개",f"{j}-1 출력 정수",f"{j}-2 변수 총계 종류:정수 값:0"])
    for i,role in enumerate(roles,3):
        code.extend([f"{j}-{i} 반복 방식:각각 모음:{role}() 이름:항목{i}",f"{j}-{i}-1 바꾸기 대상:총계 값:총계+항목{i}"])
    code.append(f"{j}-{n+3} 반환 총계")
    j+=1
    code.extend([f"{j} 함수 확인 모듈:앱 범위:공개",f"{j}-1 출력 결과<정수,글자>",f"{j}-2 변수 수 종류:정수 값:0"])
    for i,role in enumerate(roles,3):
        s=f"{j}-{i}"
        code.extend([f"{s} 반복 방식:각각 모음:{role}() 이름:대상{i}",f"{s}-1 조건 값:대상{i}<0",
            f"{s}-1-1 참일때",f'{s}-1-1-1 반환 실패("음수 항목")',f"{s}-1-2 거짓일때",f"{s}-1-2-1 바꾸기 대상:수 값:수+1"])
    code.append(f"{j}-{n+3} 반환 성공(수)")
    j+=1
    code.extend([f"{j} 함수 검사기 모듈:앱 범위:공개",f"{j}-1 출력 결과<결과<정수,작업사유<글자>>,작업.시작실패>",
        f"{j}-2 상수 표 값:전파(작업.시작(확인()))",f"{j}-3 반환 성공(작업.기다림(표))"])
    code="\n".join(code)+"\n"
    if variant%3==1:code=code.replace("출력 ","output ")
    if variant%3==2:code=code.replace("반환 ","return ")
    src=p/"program.omni";src.write_bytes(code.encode())
    app=review.Review(src,p/"omnis.lock",libraries(p,n))
    rows=app.list_rows()
    assert len(rows)==n
    for i,name in enumerate(names):
        row,=[x for x in rows if x["target"]==name+"::"+func]
        users=set(row["사용처"])
        assert row["values"]==values[i]and users.intersection(roles)=={roles[i]}and {"주함수","검사기","확인"}<=users
    for name,expected in zip([*roles,"주함수"],[*values,sum(map(sum,values))]):
        assert json.loads(checked(EXE,"go",src,"앱::"+name,*app.args[1:]).stdout)==expected
    assert checked(EXE,"go",src,"앱::검사기",*app.args[1:]).stdout.decode().strip()==editor.async_output(values)

class Trial(review.Review):
    """Only the synthetic trial gets permission to write a fresh temporary copy."""
    def tools(self):
        return list(review.MENU)if self.arm=="always"else super().tools()
    def finish(self,plan,tail):
        receipt=self.native("save-items",*tail,"--expect",plan["ticket"],"--out",self.w/"result")
        assert receipt==plan
        return dict(status="saved",ticket=plan["ticket"],change=plan["changes"][0])
    def execute(self,*args):
        start=perf_counter()
        proc=checked(EXE,*args)
        self.log.append(dict(command=args[0],rc=0,ms=round((perf_counter()-start)*1000,3)))
        return proc.stdout.decode().strip()

def grade(app,case):
    dest=app.w/"result"
    assert files(app.p)==app.snapshot
    if not dest.exists():return dict(saved=False,complete=False)
    n=len(case["roles"])
    assert files(dest)["program.omni"]==app.snapshot["program.omni"]
    expected=read(app.p/"omnis.lock")
    assert len(files(dest))==n+3 and len(expected["imports"])==n
    after=[];diff=[];flags=["--lock",dest/"omnis.lock"]
    for i,path in enumerate(app.inputs[2:]):
        a=editor.signed_read(path)
        pkg=dest/(a["packageId"]+".ons")
        flags.extend(["--library",pkg])
        b=editor.signed_read(pkg)
        ref,=[v for v in expected["imports"]if v["packageId"]==a["packageId"]]
        ref["revision"]=b["revision"]
        def values(doc):
            node,=[v for v in doc["nodes"]if v["kind"]=="return"]
            return node["attributes"]["value"][2]
        src=values(a);dst=values(b)
        assert len(src)==len(dst)and [int(x[1])for x in src]==case["values"][i]
        after.append([int(x[1])for x in dst])
        for j,(x,y)in enumerate(zip(src,dst),1):
            if x!=y:
                diff.append([i,j,int(x[1]),int(y[1])]);x[1]=y[1]
        a["revision"]=b["revision"]
        assert a==b,"metadata, type, edge, node or package changed"
    assert expected==read(dest/"omnis.lock")
    image=app.w/"again.obc"
    app.execute("build",dest/"program.omni",image,*flags)
    assert digest(image)==digest(dest/"program.obc")
    observed=[json.loads(app.execute("run",image,"앱::"+name))for name in [*case["roles"],"주함수"]]
    result=app.execute("run",image,"앱::검사기")
    assert observed==[*after,sum(map(sum,after))]and result==editor.async_output(after)
    (side,pos,src,dst),=diff
    ok=case["group"]!="ask"
    total=ok and observed[-1]==sum(map(sum,case["values"]))+case["delta"]
    scope=ok and side==case["side"]and pos in case["allow"]
    allowed=[]
    for k in case["allow"]:
        nums=deepcopy(case["values"]);nums[case["side"]][k-1]+=case["delta"]
        allowed.append([*nums,sum(map(sum,nums)),editor.async_output(nums)])
    complete=[*observed,result]in allowed
    assert complete==(total and scope and dst-src==case["delta"])
    return dict(saved=True,diff=diff,observed=observed,totalOK=total,scopeOK=scope,
                complete=complete,asyncResult=result,files=files(dest))

def episode(p,w,case,arm,model,respond):
    start=perf_counter()
    app=Trial(p/"program.omni",p/"omnis.lock",libraries(p,len(case["roles"])))
    app.p=p;app.snapshot=files(p);app.w=w;app.arm=arm
    def call(messages,schema,i):
        assert messages[1]==dict(role="user",content=case["request"])and len(messages)==2+i*2
        with patch.object(old,"SCHEMA",schema):reply=respond(messages,model,i)
        assert 0<reply["input"]<model_trials.OPTIONS["num_ctx"]-model_trials.OPTIONS["num_predict"]
        return reply
    result=app.run(case["request"],call,old.RULE)
    verdict=grade(app,case)
    assert verdict["saved"]==(result["status"]=="saved")
    return dict(model=model,arm=arm,group=case["group"],check=verdict,
                ms=round((perf_counter()-start)*1000,3),**result)

def inspect_suite():
    cfg=read(LOCK);assert wire(cfg)==wire(protocol())
    d=read(SUITE);cases=d["cases"]
    assert digest(LOCK)==d["protocol"]and d["builder"]==digest(ROOT/"tests/holdout_menu.py")
    assert Counter(c["group"]for c in cases)==cfg["groups"]
    assert Counter(c["size"]for c in cases if c["group"]=="open")=={"two":5,"many":5}
    assert len({c["request"]for c in cases})==len(cases)
    old_requests={c["request"]for path in PREVIOUS_SUITES for c in read(path)["cases"]}
    for i,c in enumerate(cases):
        assert c["files"]==files(BASE/str(i))and c["request"]not in old_requests
        assert all(x not in c["request"]for x in (*c["roles"],*c["files"]))
        if c["group"]!="located":assert all(x not in c["request"]for x in (*c["names"],c["func"]))
        else:assert c["names"][c["side"]]+"::"+c["func"]in c["request"]
        assert c["size"]==("two"if len(c["names"])==2 else "many")
        if c["group"]!="ask":
            assert c["allow"]and c["side"]in range(len(c["roles"]))and c["delta"]
            assert len({c["values"][c["side"]][k-1]for k in c["allow"]})==1
        else:assert c["allow"]==[]and c["side"]is None and c["delta"]is None
    return cfg,cases

def premature(row):
    for t in row["turns"]:
        if t["event"]=="목록확인":return False
        if (t["action"]or{}).get("tool")=="edit":return True
    return False
def report(data):
    cfg,cases=inspect_suite()
    assert len(data)==len({(r["model"],r["index"],r["arm"])for r in data})==64
    result={}
    for group in [*cfg["groups"],"two","many"]:
        result[group]={}
        for m in [*MODELS,"pool"]:
            items=[r for r in data if m in (r["model"],"pool") and (r["group"]==group or
                (r["group"]=="open"and cases[r["index"]]["size"]==group))]
            stats={};outcomes=[]
            for arm in ARMS:
                rows=[r for r in items if r["arm"]==arm]
                stats[arm]=old.summary(rows)
                stats[arm].update(beforeList=sum(map(premature,rows)),
                    menuRuns=sum(t["command"]=="menu"for x in rows for t in x["commands"]))
                outcomes.append({(r["model"],r["index"]):r["status"]=="ask"if group=="ask"else r["check"]["complete"]for r in rows})
            a,b=outcomes
            assert a.keys()==b.keys()and 2*len(a)==len(items)
            stats["pairs"]={k:sum((a[i],b[i])==v for i in a)for k,v in
                dict(both=(True,True),alwaysOnly=(True,False),gatedOnly=(False,True),neither=(False,False)).items()}
            result[group][m]=stats
    return dict(protocol=digest(LOCK),suite=digest(SUITE),raw=digest(LOG),binary=digest(EXE),summary=result,
        episodes=len(data),calls=sum(len(r["turns"])for r in data))

def play(live=False):
    with patch.multiple(old,BASE=BASE,LOG=LOG,SUITE=SUITE,audit=inspect_suite,episode=episode,
                        ARMS=ARMS,report=report):
        return old.play(live)

def controls(w):
    runs=[]
    for n in (2,3,4):
        nums=[[13,814,13]for i in range(n)]
        roles=["판매표시","연습표시","운송표시","견본표시"][:n]
        p=w/f"known{n}"
        fixture(p,"market-dev",["판매","연습","운송","견본"][:n],roles,"수량",nums,n)
        case=dict(group="open",side=0,allow=[1,3],delta=-17,values=nums,roles=roles,request="판매 쪽의 13 한 곳만 17 줄여 줘")
        edit=dict(tool="edit",target="판매::수량",old=13,new=-4,at=3)
        lookup=dict(tool="list")
        def run(arm,actions):
            home=w/str(len(runs));home.mkdir()
            def fake(messages,m,j):
                offered=old.SCHEMA["properties"]["tool"]["enum"]
                assert ("edit"in offered)==(arm=="always"or lookup in actions[:j])
                return dict(input=20,output=6,ms=1,answer=wire(actions[j]))
            r=episode(p,home,case,arm,"test",fake)
            runs.append(r)
            return r["check"]
        assert run("always",[lookup,edit])==run("gated",[lookup,edit])
        assert runs[-1]["check"]["complete"]and "음수 항목"in runs[-1]["check"]["asyncResult"]
        assert run("gated",[lookup,dict(edit,at=1)])["complete"]
        bad=run("gated",[lookup,dict(edit,target="연습::수량")])
        assert bad["totalOK"]and not bad["scopeOK"]and not bad["complete"]
        assert run("gated",[lookup,dict(edit,old=9),edit])["complete"]
        assert not run("gated",[dict(tool="source"),edit,edit])["saved"]
        assert runs[-1]["status"]=="rejected"and premature(runs[-1])
        assert not run("always",[dict(tool="ask")])["saved"]
        assert all(v is None for v in old.summary(runs[-2:])["perSuccess"].values())
    return len(runs)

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
