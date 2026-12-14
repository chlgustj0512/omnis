"""Independent execution and scope checks for the portable goal commands."""
from regress_goals import EXE,ROOT,OUT,read,save,digest
from check_units import call,pin
from check_literals import flags,build_one
from check_probes import prepare_game
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import tempfile,sys,subprocess,json,shutil,random

PRIOR=ROOT/"output/callflow-0.23/omnis.exe"
TOOLS=ROOT/"src/tools"
def go(*args,fail=None):
    s=call(*map(str,args),exe=EXE,fail=fail)
    return s if fail else json.loads(s)
def case(entry,args,rule=None,extra=()):
    values=[v for a in args for v in ("--arg",str(a))]
    if rule in ("keep","protect"):return ["--case",entry,*values,"--"+rule]
    return ["--case",entry,*values,"--by",rule,*[v for a in extra for v in ("--with",str(a))]]
def store(p):
    p.mkdir()
    src=p/"unit1.omni";app=p/"program.omni";pkg=src.with_suffix(".ons");lock=p/"omnis.lock"
    src.write_bytes(pin((TOOLS/"보관기준.omni").read_text("utf8"),"goals/warehouse",1,True).encode())
    app.write_bytes((TOOLS/"보관목표.omni").read_bytes())
    call("pack",pkg,src,exe=PRIOR);call("lock",lock,pkg,"창고","보관",exe=PRIOR)
    return flags(p)
def game(p):
    args=prepare_game(p)
    args[0].write_bytes(args[0].read_bytes()+b"\n"+(TOOLS/"연속목표.omni").read_bytes())
    return args
def signature(p):return {s.name:digest(s)for s in p.iterdir()if s.is_file()}

def basis(a,b):
    spec=go("goals",*a,*b)
    assert spec["format"]=="omnis-goals/1"and spec["sourceSha256"]==digest(a[0])
    assert len(spec["basis"])==64 and spec["changed"]==sum(v["beforeState"]!=v["goalState"]for v in spec["cases"])
    if len(a)>1:
        assert spec["session"]==go("literals",*a)["session"]and spec["lockSha256"]==digest(a[2])
    return spec
def find(a,b,g,old,new,fail=None):
    return go("find-goals",a[0],"--basis",g["basis"],"--replace",old,new,*a[1:],*b,fail=fail)
def command(a,g,c,old,new):
    return [a[0],"--basis",g["basis"],*a[1:],"--session",g["session"],"--set",c["site"],old,new,"--at",c["position"]]
def inspect(a,b,g,old,new):
    hits=find(a,b,g,old,new)
    assert hits["format"]=="omnis-find-goals/1"and hits["basis"]==g["basis"]
    assert hits["status"]=="review"and hits["matches"]==1
    result=[]
    for x in hits["candidates"]:
        op=command(a,g,x,old,new)
        plan=go("preview-goals",*op,*b)
        assert plan["contract"]==g and plan["results"]==x["results"]
        assert x["pass"]==plan["checksPassed"]==all(y["pass"]for y in plan["results"])
        change,=plan["plan"]["changes"]
        assert all(x[n]==change[n]for n in ("position","statement","functionId","packageId","literalPath","site"))
        if x["pass"]:result.append((plan,op))
    (plan,op),=result
    return plan,op,hits

def verify_copy(a,b,plan,op,w):
    dest=w/"published"
    original=signature(a[0].parent)
    assert go("save-goals",*op,"--out",dest,"--expect",plan["ticket"],*b)==plan
    assert original==signature(a[0].parent)
    assert digest(dest/"program.obc")==plan["plan"]["imageSha256"]
    assert digest(dest/"omnis.lock")==plan["plan"]["nextLockSha256"]
    assert digest(dest/"program.omni")==digest(a[0])
    # Execute a separate, older compiler. Verify target calculations by hand
    # in the caller and directly compare the executable's real observations.
    for args,phase in ((a,"before"),(flags(dest),"actual")):
        image=w/(phase+".obc")
        call("build",args[0],image,*args[1:],exe=PRIOR)
        assert digest(image)==(plan["contract"]if phase=="before"else plan["plan"])["imageSha256"]
        for c,r in zip(plan["contract"]["cases"],plan["results"],strict=True):
            inputs=[v for n in c["args"]for v in ("--arg",n)]
            got=call("run",image,c["entry"],*inputs,exe=PRIOR)
            assert got==(c["before"]if phase=="before"else r["actual"])
    return dest

def warehouse(w):
    w.mkdir()
    a=store(w/"src");original=signature(a[0].parent)
    def daily(x,y,step=6):return case("앱::냉장",(x,y),"목표::하루마다",(step,))
    def keep(x):return case("앱::입고",(x,),"protect")
    b=daily(1,1)+daily(2,3)+keep(1)
    g=basis(a,b)
    assert [(x["before"],x["goal"])for x in g["cases"]]==[("138","144"),("276","288"),("92","92")]
    plan,op,hits=inspect(a,b,g,46,52)
    assert len(hits["candidates"])==3
    assert all(r["results"][0]["pass"]for r in hits["candidates"])
    assert sorted(int(x["results"][1]["actual"])for x in hits["candidates"])==[282,288,294]
    assert plan["plan"]["changes"][0]["function"]=="계산"
    dest=verify_copy(a,b,plan,op,w)
    # A single input cannot identify a unique implementation. Never auto-save.
    weak=daily(1,1)
    weak_result=find(a,weak,basis(a,weak),46,52)
    assert weak_result["status"]=="ambiguous"and weak_result["matches"]==3
    assert find(a,b,g,46,51)["status"]=="none"
    assert find(a,b,g,18,23)["candidates"]==[]
    # A zero multiplier hides the effect on 입고. --protect blocks the
    # shared dependency despite the observation still being equal.
    count=case("앱::냉장",(2,3),"목표::상자마다",(6,))
    unguarded=count+case("앱::입고",(0,),"keep")
    assert find(a,unguarded,basis(a,unguarded),46,52)["matches"]==1
    guarded=count+keep(0)
    unsafe=basis(a,guarded)
    none=find(a,guarded,unsafe,46,52)
    hidden,=[r for r in none["candidates"]if r["results"][0]["pass"]]
    assert none["matches"]==0 and hidden["results"][1]=={"actual":"46","sameState":True,"affected":True,"pass":False}
    bad=command(a,unsafe,hidden,46,52)
    wrong=go("preview-goals",*bad,*guarded)
    rejected={}
    def reject(label,error,ed=op,spec=b,ticket=plan["ticket"]):
        target=w/"never"
        go("save-goals",*ed,"--out",target,"--expect",ticket,*spec,fail=error)
        assert not target.exists()and not list(w.glob("*.omnis-*"))
        rejected[label]=error
    reject("protected","E_PROBE",bad,guarded,wrong["ticket"])
    reject("missing example","E_GOAL_STALE",spec=b[:-5])
    reject("new amount","E_GOAL_STALE",spec=daily(1,1,8)+daily(2,3)+keep(1))
    reject("rule swapped","E_GOAL_STALE",spec=[x.replace("하루마다","상자마다")for x in b])
    reject("weaken scope","E_GOAL_STALE",spec=b[:-1]+["--keep"])
    reject("reordered","E_GOAL_STALE",spec=keep(1)+daily(1,1)+daily(2,3))
    reject("inner ticket","E_EXPECT",ticket=plan["plan"]["ticket"])
    reject("changed edit","E_EXPECT",ed=op[:-3]+[53,*op[-2:]])
    reject("missing basis","E_GOAL_ARGUMENT",ed=[op[0],*op[3:]])
    reject("wrong session","E_SNAPSHOT",ed=["0"*64 if x==g["session"]else x for x in op])
    reject("malformed case","E_GOAL_ARGUMENT",spec=b[:-1])
    reject("duplicate rule","E_GOAL_ARGUMENT",spec=b+["--keep"])
    reject("executable extra","E_ENTRY_DATA",spec=daily(1,1,"3+3"))
    reject("executable arg","E_ENTRY_DATA",spec=daily("1+1",3))
    reject("type mismatch","E_TYPE",spec=daily(1,1,"참"))
    reject("arity","E_GOAL_TYPE",spec=case("앱::냉장",(2,3),"목표::하루마다"))
    reject("empty observations","E_GOAL_ARGUMENT",spec=[])
    reject("inert","E_GOAL_INERT",ed=[op[0],"--basis",basis(a,keep(1))["basis"],*op[3:]],spec=keep(1))
    go("save-goals",*op,"--out",dest,"--expect",plan["ticket"],*b,fail="E_IO")
    go("goals",*a,*(keep(1)*129),fail="E_COUNT")
    assert len(basis(a,keep(1)*128)["cases"])==128
    changed=flags(dest)
    go("find-goals",changed[0],"--basis",g["basis"],"--replace",46,52,*changed[1:],*b,fail="E_GOAL_STALE")
    # Multiple edits in one atomic revision are allowed when the whole
    # observed relation holds, but would not be found by one-site search.
    two=case("앱::냉장",(1,1),"목표::주문마다",(12,))+daily(2,1,6)
    spec=basis(a,two)
    one,two_site=[x for x in hits["candidates"]if x["function"]=="기초"]
    edits=command(a,spec,one,46,52)+command(a,spec,two_site,46,52)[-6:]
    pair=go("preview-goals",*edits,*two)
    assert pair["checksPassed"]and len(pair["plan"]["changes"])==2
    target=w/"simultaneous"
    def publish(_):
        cmd=[EXE,"save-goals",*op,"--out",target,"--expect",plan["ticket"],*b]
        r=subprocess.run(list(map(str,cmd)),capture_output=True,timeout=30)
        if r.returncode:assert r.returncode==2 and b"E_IO"in r.stderr and not r.stdout
        else:assert json.loads(r.stdout)==plan
        return int(r.returncode==0)
    with ThreadPoolExecutor(4)as pool:assert sum(pool.map(publish,range(4)))==1
    assert signature(target)==signature(dest)and original==signature(a[0].parent)
    return dict(spec=g,plan=plan,search=hits,rejected=rejected,hidden=hidden,concurrent=[1,3],multiple=pair["ticket"])

def scoreboard(w):
    w.mkdir()
    a=game(w/"src");b=[]
    for flag in ("참","거짓","논리.모름"):
        for n in (-1,3,4,7):
            b+=case("판::표시",(flag,n,100),"목표::추가보너스",(4,3))
    b+=case("판::연습",(4,100),"protect")+case("판::합계",("[3,4,7]",),"목표::합계변화",(4,3))
    g=basis(a,b)
    assert g["changed"]==3
    plan,op,hits=inspect(a,b,g,5,8)
    assert len(hits["candidates"])==6
    assert [r["actual"]for r in plan["results"]]==[
        '실패("음수 횟수")','성공(확인(있음(115)))','성공(확인(있음(128)))','성공(확인(있음(143)))',
        '실패("음수 횟수")',*['성공(확인(없음))']*3,
        '실패("음수 횟수")',*['성공(미확인("판정 대기"))']*3,"125","86"]
    verify_copy(a,b,plan,op,w)
    return dict(search=hits,plan=plan)

def exact(w):
    w.mkdir()
    m=w/"math.omni"
    m.write_bytes("""1 함수 절반
1-1 입력 수 종류:분수
1-2 출력 분수
1-3 반환 수/2
2 함수 증가
2-1 입력 수 종류:분수
2-2 입력 원래 종류:분수
2-3 입력 차이 종류:분수
2-4 출력 분수
2-5 반환 원래+차이
3 함수 목록값
3-1 입력 원본 종류:목록<정수>
3-2 출력 목록<정수>
3-3 반환 목록.추가(원본,4)
4 함수 이어쓰기
4-1 입력 원본 종류:목록<정수>
4-2 입력 직전 종류:목록<정수>
4-3 입력 값수 종류:정수
4-4 출력 목록<정수>
4-5 반환 목록.추가(직전,값수)
5 함수 문장
5-1 입력 문구 종류:글자
5-2 출력 글자
5-3 반환 문구
6 함수 교체
6-1 입력 문구 종류:글자
6-2 입력 이전 종류:글자
6-3 입력 이후 종류:글자
6-4 출력 글자
6-5 반환 이후
7 함수 다른입력
7-1 입력 가 종류:정수
7-2 입력 나 종류:분수
7-3 출력 분수
7-4 반환 나
8 함수 다른출력
8-1 입력 가 종류:분수
8-2 입력 나 종류:분수
8-3 출력 정수
8-4 반환 1""".encode())
    big=10**100+5
    quote=json.dumps('한글 "글자" \\ 경로',ensure_ascii=False)
    samples=case("절반",("2/3",),"증가",("1/6",))
    samples+=case("목록값",("[1,2,3]",),"이어쓰기",(big,))
    samples+=case("문장",(quote,),"교체",('""',))
    r=basis([m],samples)
    assert r["changed"]==3 and "session"not in r
    assert [x["goal"]for x in r["cases"]]==["1/2",f"[1, 2, 3, 4, {big}]",'""']
    assert [x["before"]for x in r["cases"]]==["1/3","[1, 2, 3, 4]",quote]
    assert r==basis([m],samples)
    for rule in ["다른입력","다른출력"]:
        go("goals",m,*case("절반",("2/3",),rule),fail="E_GOAL_TYPE")
    go("goals",m,*case("문장",('""',),"없는함수"),fail="E_NAME")
    go("goals",m,*case("절반",("절반(수:1/2)",),"keep"),fail="E_ENTRY_DATA")
    go("goals",m,*case("절반",("1/3",),"증가",("절반(수:2/3)",)),fail="E_ENTRY_DATA")
    heavy=case("목록값",("["+(",".join(["6"]*1024))+"]",),"이어쓰기",(big,))
    rr=basis([m],heavy*10)
    assert len({v["goalState"]for v in rr["cases"]})==1
    # The rule reads exactly the same constant as the edited subject.
    # Re-evaluating it on the candidate would give 24 instead of 12.
    a=build_one(w/"original","""1 함수 상수값 모듈:표 범위:공개
1-1 출력 정수
1-2 반환 6""","""1 함수 대상
1-1 출력 정수
1-2 반환 자료::상수값()
2 함수 두배
2-1 입력 기존 종류:정수
2-2 출력 정수
2-3 반환 기존+자료::상수값()""")
    b=case("대상",(),"두배")
    g=basis(a,b)
    plan,op,_=inspect(a,b,g,6,12)
    assert g["cases"][0]["goal"]=="12"and plan["results"][0]["actual"]=="12"
    verify_copy(a,b,plan,op,w)
    return dict(exact=r,originalOnly=g,largeLists=len(rr["cases"]))

def limits(w):
    w.mkdir()
    for n in (32,33):
        a=build_one(w/str(n),"1 함수 전체 모듈:표 범위:공개\n1-1 출력 정수\n1-2 반환 "+"+".join(["4"]*n),"""1 함수 합계
1-1 출력 정수
1-2 반환 자료::전체()
2 함수 목표
2-1 입력 원래 종류:정수
2-2 출력 정수
2-3 반환 원래+1""")
        b=case("합계",(),"목표");g=basis(a,b)
        if n==33:find(a,b,g,4,5,fail="E_COUNT")
        else:
            result=find(a,b,g,4,5)
            assert result["matches"]==32 and result["status"]=="ambiguous"
            assert [r["position"]for r in result["candidates"]]==list(range(1,33))
    # Reject an effect even on a branch the chosen arguments would not take.
    base=ROOT/"output/callflow-0.23/호출실습"
    a=flags(base)
    go("goals",*a,*case("앱::완료",(1,),"keep"),fail="E_PROBE_EFFECT")
    source=(base/"program.omni").read_bytes()+"""
6 함수 중간 모듈:앱
6-1 입력 입력수 종류:정수
6-2 출력 정수
6-3 대조 값:완료(요청수:입력수)
6-3-1 경우 패턴:실패(첫실패)
6-3-1-1 반환 0
6-3-2 경우 패턴:성공(내용)
6-3-2-1 대조 값:내용
6-3-2-1-1 경우 패턴:실패(다음실패)
6-3-2-1-1-1 반환 1
6-3-2-1-2 경우 패턴:성공(수)
6-3-2-1-2-1 반환 수
7 함수 부작용 모듈:앱 범위:공개
7-1 입력 입력수 종류:정수
7-2 입력 원래 종류:정수
7-3 출력 정수
7-4 조건 값:입력수<0
7-4-1 참일때
7-4-1-1 반환 중간(입력수:입력수)
7-4-2 거짓일때
7-4-2-1 반환 원래
""".encode()
    m=w/"side.omni";m.write_bytes(source)
    go("goals",m,*a[1:],*case("앱::정규반수강료",(1,),"앱::부작용"),fail="E_PROBE_EFFECT")
    return dict(candidates=32,overflow=33,effects=2)

def tests(w):
    return dict(binary=digest(EXE),warehouse=warehouse(w/"store"),game=scoreboard(w/"game"),
                exact=exact(w/"exact"),limits=limits(w/"limits"))

if __name__=="__main__":
    assert __debug__
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:result=tests(Path(d))
    if "--record"in sys.argv:save("proof",result)
    assert result==read(OUT/"proof.json")
    print("PASS",len(result["warehouse"]["rejected"]),len(result["game"]["plan"]["results"]))
