"""Two experimental interfaces on the same local projects. No production write permission."""
from check_goals import *
import trial_probes as driver
from trial_probes import wire,files,patch,MODELS,sha256,perf_counter,SEED
from trial_segments import summary
import time,os,re
from copy import deepcopy
from collections import Counter

BASE=OUT/"trial";LOG=BASE/"trials.jsonl";PROTOCOL=BASE/"protocol.json"
PROJECTS=BASE/"projects.json";SUITE=BASE/"cases.json";STAGES=BASE/"stages.jsonl"
ARMS=("slot","goal")
POINTS=[(1,1),(0,0),(2,1),(1,3),(4,5)]
CODES=("고정","첫째","둘째","곱")
RULE="""사용자 요청에 맞게 한 곳을 고친다. 제시한 선택지 중 하나만 골라 JSON의 tool에 넣어.
대상이 불분명하면 ask-target, 어떤 기준으로 달라지는지 불분명하면 ask-basis로 질문해.
동일한 값의 다른 항목과 다른 사용처는 유지해."""
PROMPTS={"slot":"식에서 [번호]는 바로 뒤 숫자의 위치다. 바꿀 위치 번호를 골라.",
         "goal":"각 사용처에서 원하는 변화의 번호를 골라. 번호표에 맞는 위치를 실행기가 찾는다."}
QUESTIONS={"ask-target":"어느 사용처를 바꿀까요?","ask-basis":"한 번 적용할까요, 어느 수량에 비례해서 적용할까요?"}
def factor(c,k,x,y):return (1,x,y,x*y)[k]
def value(c,values,x,y):return sum(n*factor(c,k,x,y)for k,n in enumerate(values))

def library(c,i,values):
    x,y=c["axes"]
    terms=[str(values[0]),f"{x}*{values[1]}",f"{values[2]}*{y}",f"{x}*{y}*{values[3]}"]
    expr="+".join(terms[j]for j in c["order"])
    text=f"""1 함수 {c['func']} 모듈:규정 범위:공개
1-1 입력 {x} 종류:정수
1-2 입력 {y} 종류:정수
1-3 출력 정수
1-4 반환 {expr}"""
    return pin(text,c["uid"]+"/"+str(i),1,True).encode()

def source(c):
    x,y=c["axes"];rows=[]
    for i,(name,alias)in enumerate(zip(c["roles"],c["names"]),1):
        rows.extend([f"{i} 함수 {name} 모듈:앱 범위:공개",f"{i}-1 입력 {x} 종류:정수",f"{i}-2 입력 {y} 종류:정수",
                     f"{i}-3 출력 정수",f"{i}-4 반환 {alias}::{c['func']}({y}:{y},{x}:{x})"])
    for j,n in enumerate(CODES,3):
        delta=["증감",f"{x}*증감",f"{y}*증감",f"{x}*{y}*증감"][j-3]
        rows.extend([f"{j} 함수 {n} 모듈:목표 범위:공개",f"{j}-1 입력 {x} 종류:정수",f"{j}-2 입력 {y} 종류:정수",
                     f"{j}-3 입력 원래 종류:정수",f"{j}-4 입력 증감 종류:정수",f"{j}-5 출력 정수",f"{j}-6 반환 원래+{delta}"])
    return ("\n".join(rows)+"\n").encode()
def book(c):
    x,y=c["axes"]
    terms=["한 번만 적용",x+"에 비례",y+"에 비례",x+"와 "+y+"의 곱에 비례"]
    return dict(roles=["앱::"+s for s in c["roles"]],names=c["names"],axes=c["axes"],
                rules=[["목표::"+k,t]for k,t in zip(CODES,terms)],points=POINTS)
def build(p,c):
    p.mkdir()
    (p/"program.omni").write_bytes(source(c))
    (p/"goals.json").write_bytes(wire(book(c)).encode())
    locks=[]
    for i,alias in enumerate(c["names"]):
        src=p/f"unit{i}.omni";pkg=src.with_suffix(".ons")
        src.write_bytes(library(c,i,c["values"]))
        call("pack",pkg,src,exe=PRIOR)
        locks.extend([pkg,"규정",alias])
    call("lock",p/"omnis.lock",*locks,exe=PRIOR)
    a=flags(p)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as tmp:
        image=Path(tmp)/"base.obc"
        call("build",a[0],image,*a[1:],exe=PRIOR)
        for name in book(c)["roles"]:
            assert int(call("run",image,name,"--arg","2","--arg","3",exe=PRIOR))==value(c,c["values"],2,3)

def spec(meta,role,rule,delta):
    args=[]
    for name in meta["roles"]:
        if name!=role:args+=case(name,(2,3),"protect")
        else:
            for pt in meta["points"]:args+=case(name,pt,rule,(delta,))
    return args

def context(a,meta,listing,arm):
    marks={};notes=[]
    for r in listing["rows"]:
        alias=r["alias"];role=meta["roles"][meta["names"].index(alias)]
        assert any(u["module"]+"::"+u["name"]==role for u in r["consumers"])
        nodes={n["id"]:n for n in read(a[4+2*meta["names"].index(alias)])["nodes"]}
        expr=nodes[r["statement"]["id"]]["attributes"]["value"]
        names={i:n["attributes"].get("name")for i,n in nodes.items()}
        if arm=="slot":
            nums={}
            for j,(path,n)in enumerate(zip(r["paths"],r["values"],strict=True),1):
                index=len(marks)+1
                marks[str(index)]=(r["site"],j,int(n))
                nums[path]=(index,n)
            label=driver.app.marked((expr,names),nums)
        else:
            labels=[]
            for rule,term in meta["rules"]:
                index=str(len(marks)+1)
                marks[index]=(role,rule)
                labels.append("["+index+"]"+term)
            label=" ".join(labels)
        notes.append(role+" "+alias+"::"+r["function"]+" "+label)
    return marks,"\n".join(notes)

def work(p,request,arm,respond,invoke,actions,turns,record):
    # No reference implementation, case ID, correct role or expected value is
    # available in this function. Only a fixed isolated project and a request.
    a=flags(p);meta=read(p/"goals.json")
    actions.append("list")
    listing=invoke("literals",*a,"--context",1,128)
    assert not listing["moreSites"]and not any(r["moreValues"]for r in listing["rows"])
    options,view=context(a,meta,listing,arm)
    schema=driver.app.schema([*options,*QUESTIONS],len(options))
    messages=[dict(role="system",content=RULE+"\n"+PROMPTS[arm]),dict(role="user",content=request),dict(role="user",content=view)]
    reply=respond(messages,schema,0)
    turns.append(dict(prompt=driver.key(wire(messages)),reply=reply,schema=schema))
    record("reply",usage=[reply["input"],reply["output"]],replyHash=reply["requestHash"])
    choice=driver.app.parse(reply["answer"],list(options)+list(QUESTIONS))
    if not choice:return dict(status="invalid")
    k=choice["tool"]
    if k in QUESTIONS:
        actions.append("ask")
        return dict(status="ask",reason=k,question=QUESTIONS[k])
    amounts=re.findall(r"[0-9]+",request)
    if len(amounts)!=2:return dict(status="invalid")
    old,new=map(int,amounts)
    actions.append("edit")
    if arm=="slot":
        site,pos,n=options[k]
        if n!=old:return dict(status="invalid")
        checks=[v for role in meta["roles"]for x,y in meta["points"]for v in ("--probe",role,"--arg",x,"--arg",y)]
        args=[*a,"--session",listing["session"],"--set",site,old,new,"--at",pos]
        kind="literals"
    else:
        role,rule=options[k]
        checks=spec(meta,role,rule,new-old)
        g=invoke("goals",*a,*checks)
        assert g["session"]==listing["session"]
        actions.append("find")
        found=invoke("find-goals",a[0],"--basis",g["basis"],"--replace",old,new,*a[1:],*checks)
        if found["matches"]!=1:return dict(status="held",reason=found["status"])
        row,=[x for x in found["candidates"]if x["pass"]]
        args=command(a,g,row,old,new)
        kind="goals"
    plan=invoke("preview-"+kind,*args,*checks)
    if not plan["checksPassed"]:return dict(status="held",reason="check")
    return dict(status="review",args=args,checks=checks,plan=plan,kind=kind)

def oracle(c,home,receipt,execute):
    dest=home/"result"
    if not receipt:
        assert not dest.exists()
        return dict(complete=False,saved=False)
    edit,=receipt.get("plan",receipt)["changes"]
    side=c["names"].index(edit["alias"])
    index=c["order"][edit["position"]-1]
    assert edit["old"]==str(c["values"][index])and edit["function"]==c["func"]
    assert (dest/"program.omni").read_bytes()==source(c)
    actual=[c["values"].copy(),c["values"].copy()]
    actual[side][index]=int(edit["new"])
    libs=[];locks=[]
    for i,alias in enumerate(c["names"]):
        src=home/f"oracle{i}.omni";pkg=src.with_suffix(".ons")
        src.write_bytes(library(c,i,actual[i]))
        execute("pack",pkg,src,exe=PRIOR)
        other=dest/(read(pkg)["packageId"]+".ons")
        assert pkg.read_bytes()==other.read_bytes()
        libs.extend(["--library",other]);locks.extend([pkg,"규정",alias])
    lock=home/"locked"
    execute("lock",lock,*locks,exe=PRIOR)
    assert digest(lock)==digest(dest/"omnis.lock")
    assert len(list(dest.iterdir()))==5
    image=home/"oracle.obc"
    execute("build",dest/"program.omni",image,"--lock",lock,*libs,exe=PRIOR)
    assert digest(image)==digest(dest/"program.obc")
    observed=[];correct=True
    for i,name in enumerate(book(c)["roles"]):
        target=c["values"].copy()
        if i==c["side"]:target[c["index"]]=c["new"]
        for x,y in [(1,1),(0,7),(9,0),(3,6),(11,11),(10**18+1,13)]:
            got=int(execute("run",image,name,"--arg",x,"--arg",y,exe=PRIOR))
            assert got==value(c,actual[i],x,y)
            correct&=got==value(c,target,x,y)
            observed.append(got)
    scope=side==c["side"]and index==c["index"]
    return dict(complete=correct and scope,saved=True,scopeOK=scope,behaviorOK=correct,
                diff=[side,index,int(edit["new"])],observed=observed,hashes=signature(dest))

LOGGING=False
def episode(p,home,c,arm,model,respond):
    t0=perf_counter()
    actions=[];commands=[];turns=[]
    def record(stage,**fields):
        if not LOGGING:return
        row=dict(i=p.name,model=model,arm=arm,stage=stage,ms=round((perf_counter()-t0)*1000,3),**fields)
        with STAGES.open("ab")as log:
            log.write(wire(row).encode()+b"\n");log.flush();os.fsync(log.fileno())
    def execute(*args,exe=EXE):
        record("begin",command=args[0])
        start=perf_counter();answer=call(*map(str,args),exe=exe)
        entry=dict(command=args[0],ms=round((perf_counter()-start)*1000,3))
        commands.append(entry)
        record("end",command=args[0])
        return answer
    def invoke(*args):return json.loads(execute(*args))
    record("start")
    result=work(p,c["request"],arm,respond,invoke,actions,turns,record)
    receipt=None
    if result["status"]=="review":
        plan=result["plan"]
        actions.append("copy")
        receipt=invoke("save-"+result["kind"],*result["args"],"--expect",plan["ticket"],"--out",home/"result",*result["checks"])
        assert receipt==plan
        result=dict(status="saved",ticket=plan["ticket"])
    check=oracle(c,home,receipt,execute)
    assert signature(p)==c["files"]
    status=result["status"]
    if status=="ask"and c["group"]=="ask"and result["reason"]!=c["question"]:status="wrong-question"
    record("done",status=status)
    return dict(model=model,arm=arm,result=result,status=status,check=check,group=c["group"],
                actions=actions,commands=commands,turns=turns,edits=actions.count("edit"),
                ms=round((perf_counter()-t0)*1000,3))

def controls(w):
    meta=dict(roles=["등교버스","하교버스"],names=["개나리","철쭉"],axes=["시간","거리"],order=[2,1,3,0],
              func="운임",values=[12]*4,uid="dev-goals")
    p=w/"dev";build(p,meta)
    c=dict(**meta,files=signature(p),request="등교 차의 거리당 금액을 12원에서 14원으로 올려 줘.",new=14,
           side=0,index=2,group="open",question=None)
    for arm,k in (("slot","1"),("goal","3")):
        for ch in (k,"2","ask-target"):
            d=w/(arm+ch);d.mkdir()
            def reply(*args):return dict(answer=wire(dict(tool=ch)),input=5,output=4,requestHash="test")
            r=episode(p,d,c,arm,"test",reply)
            assert r["check"]["complete"]==(ch==k)
            assert r["check"]["saved"]==(ch!="ask-target")
    return True
