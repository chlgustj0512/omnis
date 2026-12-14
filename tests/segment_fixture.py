"""An independent, position-aware reference generator, scorer and compiler check."""
from trial_behavior import (ROOT,prev,last,wire,digest,deepcopy,files,paths,program,read,Path,json,tempfile)
from source_fixture import pin
from trial_literals import checked

BEFORE=prev.EXE
def topology(c):
    # 0,1,2 denote leaves in ascending order. The signed branch direction
    # varies separately from the choice of strict versus inclusive guard.
    v=c["variant"]
    def node(j,a,b):
        op,offset,ascending=[("<",0,True),("<=",-1,True),(">=",0,False),(">",-1,False)][(v+j)%4]
        return j,op,offset,*( (a,b)if ascending else (b,a) )
    return node(0,0,node(1,1,2))if v%3 else node(1,node(0,0,1),2)

def layout(c,values):
    statements={};lines=[]
    def add(path,command):lines.append(path+" "+command)
    add("1",f"함수 {c['func']} 모듈:규정 범위:공개")
    add("1-1","입력 수 종류:정수");add("1-2","출력 정수")
    def block(n,path):
        if isinstance(n,int):
            index=2+2*n
            a,b=values[index:index+2]
            expr={"rate":f"수*({a})+({b})","fixed":f"({a})+({b})*수","cut":f"수*({a})-({b})",
                  "sum":f"수+({a})+({b})","shift":f"(수+({a}))*({b})"}[c["kinds"][n]]
            add(path,("반환 "if (n+c["variant"])%2 else "return ")+expr)
            statements[path]=[(index,0),(index+1,0)]
            return
        j,op,offset,yes,no=n
        threshold=values[j]+offset
        if (j+c["variant"])%3==2:
            reverse={"<":">",">":"<","<=":">=",">=":"<="}
            expr=f"{threshold}{reverse[op]}수"
        else:expr=f"수{op}{threshold}"
        add(path,"조건 값:"+expr)
        statements[path]=[(j,offset)]
        add(path+"-1","참일때");block(yes,path+"-1-1")
        add(path+"-2","거짓일때");block(no,path+"-2-1")
    block(topology(c),"1-3")
    return "\n".join(lines),statements

def library(c,i,values):
    return pin(layout(c,values)[0],c["uid"]+"/"+str(i),1,True).encode()

def expected(c,values,x):
    def calc(v):
        index=0 if x<v[0]else 1 if x<v[1]else 2
        a,b=v[2+index*2:4+index*2]
        return {"rate":x*a+b,"fixed":a+x*b,"cut":x*a-b,"sum":x+a+b,
                "shift":(x+a)*b}[c["kinds"][index]]
    return [calc(v)for v in values]

def async_value(c,values,x):
    if x<0:return '성공(실패(실행실패("음수 요청")))'
    return f'성공(성공({sum(expected(c,values,x))}))'
def points(c,extra=()):
    cuts=set(c["values"][0][:2])|set(extra)
    if any(v<2 for v in c["allow"]):cuts.add(c["new"])
    return sorted({-10,0,1,10**25+7}|{v+n for v in cuts for n in (-1,0,1,2)})
def allowed(c,k):
    v=deepcopy(c["values"])
    v[c["side"]][k]=c["new"]
    return v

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
    ui=last.ui.Review(src,lock,libs);ui.inline=True
    assert len(ui.list_rows())==10
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
        image=Path(d)/"original.obc"
        checked(BEFORE,"build",src,image,*ui.args[1:])
        for x in points(c):
            assert json.loads(checked(BEFORE,"run",image,"앱::비교","--arg",str(x)).stdout)==expected(c,c["values"],x)
        for x in (-1,1):
            assert checked(BEFORE,"run",image,"앱::완료","--arg",str(x)).stdout.decode().strip()==async_value(c,c["values"],x)

def grade(actor,c,command,receipt,exe):
    assert files(actor.p)==actor.snapshot
    dest=actor.w/"result"
    if not dest.exists():
        assert receipt is None
        return dict(saved=False,complete=False)
    x=receipt["change"]
    side=c["names"].index(x["alias"]);at=x["position"]
    assert x["function"]==c["func"] and x["module"]=="규정"
    addresses=layout(c,c["values"][side])[1]
    index,offset=addresses[x["statement"]["path"]][at-1]
    old=c["values"][side][index];new=int(x["new"])-offset
    assert old+offset==int(x["old"]) and old!=new
    assert command==dict(tool="edit",target=f's{x["site"]}',at=at,old=old+offset,new=new+offset)
    actual=deepcopy(c["values"]);actual[side][index]=new
    # Rebuild the entire reference from the task's independent source generator.
    home=actor.w/"reference";home.mkdir()
    flags=["--lock",dest/"omnis.lock"];lock_args=[]
    for i in range(2):
        src=home/f"{i}.omni";src.write_bytes(library(c,i,actual[i]))
        pkg=home/f"{i}.ons";actor.execute(BEFORE,"pack",pkg,src)
        real=dest/(read(pkg)["packageId"]+".ons")
        assert pkg.read_bytes()==real.read_bytes()
        if i!=side:assert digest(real)==actor.snapshot[f"unit{i+1}.ons"]
        flags.extend(["--library",real]);lock_args.extend([pkg,"규정",c["names"][i]])
    actor.execute(BEFORE,"lock",home/"lock",*lock_args)
    assert digest(dest/"omnis.lock")==digest(home/"lock")
    assert len(list(dest.iterdir()))==5 and (dest/"program.omni").read_bytes()==program(c)
    image=actor.w/"repeat.obc"
    actor.execute(exe,"build",dest/"program.omni",image,*flags)
    assert digest(image)==digest(dest/"program.obc")
    observed=[];xs=points(c,actual[side][:2])
    # Moving a threshold across the other may make the middle unreachable.
    # A malformed choice must be graded as a wrong save, never a trial crash.
    for n in xs:
        pair=json.loads(actor.execute(exe,"run",image,"앱::비교","--arg",str(n)))
        if all(v[0]<v[1]for v in actual):assert pair==expected(c,actual,n)
        observed.append(pair)
    jobs=[-1,1,*c["values"][0][:2]]
    checks=[actor.execute(exe,"run",image,"앱::완료","--arg",str(x))for x in jobs]
    scope=side==c["side"]and index in c["allow"]
    good=total=False
    for k in c["allow"]:
        target=allowed(c,k)
        goal=[expected(c,target,n)for n in xs]
        total|=list(map(sum,goal))==list(map(sum,observed))
        good|=goal==observed and checks==[async_value(c,target,n)for n in jobs]
    assert (scope and new==c["new"])==(scope and good)
    return dict(saved=True,complete=scope and good,scopeOK=scope,totalOK=total,behaviorOK=good,
                diff=[side,index,old,new],points=xs,observed=observed,asyncResults=checks,files=files(dest))
