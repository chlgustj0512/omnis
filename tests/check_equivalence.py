"""Independent arithmetic, identity and no-write checks for compare-literals."""
from equivalence_lab import *

def expression_set(p,exprs):
    p.mkdir()
    text="\n".join(f"""{i} 함수 항목{i} 모듈:검토 범위:공개
{i}-1 입력 인수 종류:정수
{i}-2 출력 정수
{i}-3 반환 {expr}""" for i,expr in enumerate(exprs,1))
    src=p/"unit0.omni";pkg=src.with_suffix(".ons")
    src.write_bytes(pin(text,"comparison/base",len(exprs),True).encode())
    (p/"program.omni").write_bytes("1 함수 실행 모듈:앱 범위:공개\n1-1 출력 정수\n1-2 반환 계산::항목1(인수:4)\n".encode())
    call("pack",pkg,src,exe=PRIOR)
    call("lock",p/"omnis.lock",pkg,"검토","계산",exe=PRIOR)
    return flags(p)

def exact(w):
    rng=random.Random(3101)
    exprs=["인수*(7+7-7)","인수*7+7","(7+7)*0+7*0","(7+7)*(7-7)",
           "인수*(7+7+7)","7+(1+인수*(인수-1)*(인수-2)*(인수-3)*(인수-5))*7","-7+(-7)"]
    cases=[]
    for _ in range(36):
        a,b,c,d=[rng.randrange(-30,31)for j in range(4)]
        num=10**70+rng.randint(35,60)
        change=-(num+10)
        exprs.append(f"({a})*({num}+({c}))+({b})*({num}-({d}))")
        def f(x,y):return a*(x+c)+b*(y-d)
        xs=[f(change,num),f(num,change)]
        cases.append((len(exprs),num,change,f(num,num),xs))
    exprs+=["+".join(["7"]*32),"+".join(["7"]*33)]
    a=expression_set(w/"tests",exprs)
    sig=signature(w/"tests")
    inv=invoke("literals",*a,"--context",1,128)
    rows={int(r["function"][2:]):r for r in inv["rows"]}
    assert len(rows)==len(exprs)
    def edit(row,pos,old=7,new=11):
        return ["--set",row["site"],old,new,"--at",pos]
    base=["compare-literals",*a,"--session",inv["session"]]
    def compare(i,positions,old=7,new=11):
        row=rows[i]
        r=invoke(*base,*[z for pos in positions for z in edit(row,pos,old,new)])
        assert r["session"]==inv["session"]and r["site"]["statement"]==row["statement"]
        assert r["site"]["functionId"]==row["functionId"]
        assert [q["path"]for q in r["alternatives"]]==[row["paths"][j-1]for j in positions]
        return r
    assert compare(1,[1,2])["status"]=="same-value"
    assert compare(1,[1,3])["status"]=="distinct-values"
    assert compare(2,[1,2])["status"]=="unproven"
    assert compare(3,[1,4])["status"]=="inert"
    assert compare(4,[1,3])["status"]=="distinct-values"
    assert compare(5,[3,1,2])["status"]=="same-value"
    # All six example inputs are among 0,1,2,3,5. They cannot distinguish
    # (1+vanishing)*7 from 7 once the two coefficients are made identical.
    assert compare(6,[1,7])["status"]=="unproven"
    for point in (0,1,2,3,5,4):
        factor=1+point*(point-1)*(point-2)*(point-3)*(point-5)
        assert (11+7*factor==7+11*factor)==(point!=4)
    assert compare(7,[1,2],-7,-11)["status"]=="same-value"
    for i,n,m,before,expected in cases:
        r=compare(i,[2,5],n,m)
        assert int(r["before"])==before and [int(e["after"])for e in r["alternatives"]]==expected
        assert r["status"]==("distinct-values"if expected[0]!=expected[1]else "inert"if before==expected[0]else "same-value")
    assert compare(len(exprs)-1,list(range(1,33)))["status"]=="same-value"
    one=edit(rows[1],1);two=edit(rows[1],2)
    rejected=[]
    for code,args in [
        ("E_COMPARE_ARGUMENT",one),("E_COMPARE_DUPLICATE",one+one),
        ("E_COMPARE_ARGUMENT",sum([edit(rows[len(exprs)],i+1)for i in range(33)],[])),
        ("E_COMPARE_SCOPE",one+edit(rows[2],1)),("E_COMPARE_SCOPE",one+edit(rows[1],2,7,9)),
        ("E_COMPARE_STALE",edit(rows[1],1,8)+edit(rows[1],2,8)),
        ("E_COMPARE_INERT",edit(rows[1],1,7,7)+edit(rows[1],2,7,7)),
        ("E_INDEX",one+edit(rows[1],4)),("E_INDEX",one+two[:-2])]:
        invoke(*base,*args,fail=code);rejected.append(code)
    invoke(*base[:-1],"0"*64,*one,*two,fail="E_SNAPSHOT")
    assert sig==signature(w/"tests")
    return dict(crossChecked=len(cases),rejected=rejected+["E_SNAPSHOT"],limit=32,unknown=compare(2,[1,2]))

def test(w):
    image=w/"control.obc"
    assert (OUT/"근거확장.omni").read_bytes()==(TOOLS/"요청근거.omni").read_bytes()+b"\n"+(TOOLS/"대안선택.omni").read_bytes()
    call("build",OUT/"근거확장.omni",image,exe=EXE)
    assert digest(image)==digest(IMAGE)
    numeric=exact(w)
    p=w/"policy";c=dev();c["files"]=build(p,c)
    args=flags(p);meta=read(p/"goals.json")
    def select(q=MULTI,mode="proof",phrase=""):
        return policy.inspect(p,q,IMAGE,invoke,[],mode,lambda *a:wire(dict(phrase=phrase)))
    assert select(mode="baseline")["status"]=="held"
    good=select()
    assert good["status"]=="review"
    change,=good["plan"]["plan"]["changes"]
    assert change["position"]==5 and good["proof"]["status"]=="same-value"
    assert select(DEVQ)["status"]=="review"
    assert select(PHRASE)["status"]=="ask"
    assert select(PHRASE,"clauses")["status"]=="review"
    assert select(PHRASE,"model","인원이 한 명 늘어날 때마다")["status"]=="review"
    for invented in ("","인원","거리당","인원당 27","한 명 늘어날 때마다"):
        assert select(PHRASE,"model",invented)["status"]!="review"
    for q in (PHRASE.replace("인원이","거리와 인원이"),PHRASE.replace("퇴근","단풍::공통"),MULTI.replace("출근","퇴근 말고 출근")):
        assert select(q,"clauses")["status"]!="review",q
    old=read(p/"alternatives.json")
    group=next(g for g in old["groups"]if g["statementId"]==change["statement"]["id"])
    for key,value in (("session","bad"),("groups",[]),("groups",[group,group]),("groups",[dict(group,order=group["order"][:1])])):
        (p/"alternatives.json").write_bytes(wire(dict(old,**{key:value})).encode())
        assert select()["status"]=="held"
    (p/"alternatives.json").write_bytes(wire(old).encode())
    assert signature(p)==c["files"]
    for status,declared,candidates,expected in [
        ("same-value",["A","B"],["B","A"],[2,1]),("same-value",["B","A"],["B","A"],[1,2]),
        ("same-value",["A","A"],["A","B"],[]),("same-value",["A","B"],["A","A"],[]),
        ("same-value",["A","C"],["A","B"],[]),("unproven",["A","B"],["A","B"],[])]:
        assert ui.native(invoke,IMAGE,"우선순위",status,declared,candidates)==expected
    def mock(messages,schema,j):return dict(answer=wire(dict(phrase="인원이 한 명 늘어날 때마다")),input=1,output=1,requestHash="mock")
    results=[]
    for mode,q,index,side,n in [("proof",MULTI,0,0,31),("model",PHRASE,1,1,34)]:
        sample=dict(c,request=q,index=index,side=side,new=n,group="open",question=None)
        with tempfile.TemporaryDirectory(dir=w)as temp:
            row=episode(p,Path(temp),sample,mode,"dev",mock)
            assert row["check"]["complete"]
            results.append(row["check"])
    return dict(binary=digest(EXE),image=digest(IMAGE),numeric=numeric,proof=good["proof"],review=change,
                accepted=results,files=c["files"])
if __name__=="__main__":
    assert __debug__
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as tmp:
        result=test(Path(tmp))
    if "--record"in sys.argv:save("checks",result)
    assert result==read(OUT/"checks.json")
    print("PASS",result["numeric"]["crossChecked"])
