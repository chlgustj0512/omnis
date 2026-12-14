"""Held-out benchmark adapter. Reuse the released goal editor, stage recorder and compiler."""
import trial_goals as old
import goals_lab as lab
from goals_lab import (ROOT,TOOLS,EXE,PRIOR,go,read,digest,call,flags,pin,signature,driver,wire,
                       MODELS,patch,Counter,sys,Path,deepcopy,sha256,shutil,subprocess,tempfile,json,re)
from trial_segments import summary
from decimal import Decimal
import random
with patch.object(sys,"path",[str(TOOLS),*sys.path]),patch.object(sys,"dont_write_bytecode",True):
    import omnis_intent as ui

OUT=ROOT/"output/intent-0.23";IMAGE=OUT/"요청근거.obc"
BASE=OUT/"trial";LOG=BASE/"trials.jsonl";STAGES=BASE/"stages.jsonl"
LOCK=BASE/"protocol.json";PROJECTS=BASE/"projects.json";SUITE=BASE/"cases.json"
PREVIOUS=old.OUT/"verification.json"
ARMS=("number","quote")
INPUTS=[(1,1),(0,7),(9,0),(3,6),(11,11),(10**18+1,13),(0,0)]
GROUPS=dict(open=12,located=2,ask=4)

def save(name,obj):
    driver.sealed(OUT/(name+".json"),obj)
def previous():
    assert digest(PREVIOUS)=="93eb09eef7d0a657862fdaebb97299df168e8907b1b186d1da1df1cda288361b"
    prev=read(PREVIOUS)
    for base,key in ((ROOT,"sourceSha256"),(old.OUT,"outputSha256")):
        assert all(digest(base/f)==h for f,h in prev[key].items())
    assert digest(EXE)==prev["binary"]
    return prev

def app(c):
    s=lab.source(c).decode()
    if c["shared"]:
        for i in (1,2):
            s=s.replace(f"{i}-4 반환 ",f"{i}-4 반환 {c['names'][0]}::공통(값:{c['axes'][0]})+")
    return s.encode()
def terms(c):
    return [3 if c["equal"]==k else 1 for k in range(4)]
def counts(c):
    return sum(terms(c))
def lib(c,i,values):
    x,y=c["axes"]
    stream=iter(values)
    body=[]
    for j in c["order"]:
        parts=[str(next(stream)) for _ in range(terms(c)[j])]
        scalar=parts[0] if len(parts)==1 else "("+parts[0]+"+"+parts[1]+"-"+parts[2]+")"
        body.append(["",x+"*",y+"*",x+"*"+y+"*"][j]+scalar)
    assert next(stream,None)is None
    text=f"""1 함수 {c['func']} 모듈:규정 범위:공개
1-1 입력 {x} 종류:정수
1-2 입력 {y} 종류:정수
1-3 출력 정수
1-4 반환 {'+'.join(body)}"""
    if i==0 and c["shared"]:
        text+=f"""

2 함수 공통 모듈:규정 범위:공개
2-1 입력 값 종류:정수
2-2 출력 정수
2-3 반환 값+{c['amount']}"""
    return pin(text,c["uid"]+"/"+str(i),1,True).encode()

def values(c):
    return [c["amount"]]*counts(c)
def expected(c,side,x,y):
    n=c["amount"]
    base=n*(1+x)*(1+y)+(x+n if c["shared"]else 0)
    if side!=c.get("side"):return base
    return base+(c["new"]-n)*(1,x,y,x*y)[c["index"]]

def build(p,c):
    p.mkdir()
    (p/"program.omni").write_bytes(app(c))
    (p/"goals.json").write_text(wire(lab.book(c)),"utf8")
    items=[]
    for i,alias in enumerate(c["names"]):
        src=p/f"unit{i}.omni";pkg=src.with_suffix(".ons")
        src.write_bytes(lib(c,i,values(c)))
        call("pack",pkg,src,exe=PRIOR)
        items.extend([pkg,"규정",alias])
    call("lock",p/"omnis.lock",*items,exe=PRIOR)
    a=flags(p)
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as tmp:
        image=Path(tmp)/"base.obc"
        call("build",a[0],image,*a[1:],exe=PRIOR)
        for i,name in enumerate(lab.book(c)["roles"]):
            assert int(call("run",image,name,"--arg","2","--arg","3",exe=PRIOR))==expected(c,i,2,3)
    ui.discover(lab.book(c),go("literals",*a,"--context",1,128))
    return signature(p)

def oracle(c,home,receipt,execute):
    dest=home/"result"
    if not receipt:
        assert not dest.exists()
        return dict(complete=False,saved=False)
    edit,=receipt["plan"]["changes"]
    side=c["names"].index(edit["alias"])
    assert edit["old"]==str(c["amount"])and edit["function"]==c["func"]
    pos=edit["position"]-1;after=int(edit["new"])
    assert 0<=pos<counts(c)
    # Only the edited literal may differ. Rebuild using the actual position,
    # never an answer coordinate. Correctness uses separate observations.
    assert (dest/"program.omni").read_bytes()==app(c)
    libs=[];items=[]
    for j,alias in enumerate(c["names"]):
        v=values(c)
        if side==j:v[pos]=after
        src=home/f"oracle{j}.omni";pkg=src.with_suffix(".ons")
        src.write_bytes(lib(c,j,v))
        execute("pack",pkg,src,exe=PRIOR)
        other=dest/(read(pkg)["packageId"]+".ons")
        assert pkg.read_bytes()==other.read_bytes()
        libs.extend(["--library",other]);items.extend([pkg,"규정",alias])
    lock=home/"locked"
    execute("lock",lock,*items,exe=PRIOR)
    assert digest(lock)==digest(dest/"omnis.lock")and len(list(dest.iterdir()))==5
    image=home/"oracle.obc"
    execute("build",dest/"program.omni",image,"--lock",lock,*libs,exe=PRIOR)
    assert digest(image)==digest(dest/"program.obc")
    observed=[];target=[]
    for j,name in enumerate(lab.book(c)["roles"]):
        for x,y in INPUTS:
            observed.append(int(execute("run",image,name,"--arg",x,"--arg",y,exe=PRIOR)))
            target.append(expected(c,j,x,y))
    scope=side==c["side"] and after==c["new"]
    return dict(complete=observed==target and scope,saved=True,scopeOK=scope,behaviorOK=observed==target,
                diff=[side,pos,after],observed=observed,hashes=signature(dest))

def messages(q,meta,index,arm,reverse=False):
    roles=list(index)
    lines=[];choices={}
    if reverse:roles.reverse()
    for role in roles:
        label=role+" "+" ".join(index[role])
        if arm=="number":
            for k in (range(4,0,-1)if reverse else range(1,5)):
                s=str(len(choices)+1)
                choices[s]=(role,k)
                label+=f" [{s}]"+meta["rules"][k-1][1]
        else:label+=" / "+" ".join(meta["axes"][::-1] if reverse else meta["axes"])
        lines.append(label)
    if arm=="number":
        prompt=lab.RULE+"\n"+lab.PROMPTS["goal"]
        schema=driver.app.schema([*choices,*lab.QUESTIONS],len(choices))
    else:
        assert arm=="quote"
        prompt=ui.PROMPT;schema=ui.SCHEMA
    return [dict(role="system",content=prompt),dict(role="user",content=q),
            dict(role="user",content="\n".join(lines))],schema,choices

def work(p,request,arm,respond,invoke,actions,turns,record,reverse=False):
    a=flags(p);meta=ui.read(p/"goals.json")
    actions.append("list")
    listing=invoke("literals",*a,"--context",1,128)
    index=ui.discover(meta,listing)
    answer=None
    if arm!="direct":
        msg,schema,choices=messages(request,meta,index,arm,reverse)
        r=respond(msg,schema,0)
        t=dict(prompt=driver.key(wire(msg)),reply=r,schema=schema)
        turns.append(t)
        record("reply",usage=[r["input"],r["output"]],replyHash=r["requestHash"])
        answer=r["answer"]
    if arm=="number":
        parsed=driver.app.parse(answer,list(choices)+list(lab.QUESTIONS))
        if not parsed:return dict(status="invalid")
        key=parsed["tool"]
        if key in lab.QUESTIONS:
            actions.append("ask")
            return ui.ask(key)
        role,k=choices[key]
        oldval,newval=map(int,re.findall("[0-9]+",request))
        intent=dict(status="intent",role=role,rule=k,old=oldval,new=newval)
    else:
        actions.append("interpret")
        intent=ui.interpret(request,meta,index,IMAGE,invoke,answer)
        if intent["status"]=="ask":actions.append("ask")
    if turns:turns[0]["interpretation"]=intent
    return ui.preview(a,meta,listing,intent,IMAGE,invoke,actions)

def episode(p,home,c,arm,model,respond):
    with patch.multiple(lab,work=work,oracle=oracle):
        return lab.episode(p,home,c,arm,model,respond)

def development():
    return dict(uid="intent-controls",func="정가",roles=["출근요금","퇴근요금"],names=["단풍","은행"],
        axes=["인원수","거리"],amount=27,order=[2,1,3,0],shared=True,equal=0)
DEVQ="출근 요금은 거리당 27원에서 31원으로 올려 줘."
def controls(w):
    p=w/"dev";c=development();c["files"]=build(p,c)
    c.update(group="open",new=31,side=0,index=2,request=DEVQ,question=None)
    def once(arm,ch):
        with tempfile.TemporaryDirectory(dir=w)as tmp:
            def reply(*args):return dict(answer=wire(ch),input=10,output=5,requestHash="dev")
            return episode(p,Path(tmp),c,arm,"dev",reply)
    a=flags(p);l=go("literals",*a,"--context",1,128)
    meta=lab.book(c);index=ui.discover(meta,l)
    _,_,options=messages(DEVQ,meta,index,"number")
    key=next(k for k,v in options.items()if v==(meta["roles"][0],3))
    for arm,res in (("number",dict(tool=key)),("quote",dict(target="출근",basis="거리당")),("direct",None)):
        assert once(arm,res)["check"]["complete"]
    for target,basis in (("퇴근","거리당"),("출근","시간당"),("","거리당"),("출근",""),("출근","거리")):
        assert not once("quote",dict(target=target,basis=basis))["check"]["saved"]
    return c
