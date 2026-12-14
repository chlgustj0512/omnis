"""Independent integer witnesses, non-trivial partitions and checked ONS identity."""
from trial_segments import *
from check_literals import build_one
import subprocess

def kernel(w):
    rng=random.Random(119394)
    tally=Counter()
    def call(t,mode,lo,hi,a,b,choices,valid):
        args=[t.data(),wire(mode),str(lo),str(hi),str(a),str(b),"["+",".join(y.data()for y in choices)+"]"]
        p=prev.checked(EXE,"run",OUT/"segments.obc","구간::선택",*[v for x in args for v in ("--arg",x)])
        got=json.loads(p.stdout)
        assert got==valid,(mode,t,lo,hi,a,b,got,valid)
        tally["contracts"]+=1;tally["candidates"]+=len(choices)
    def changed(lst,i,v):
        return lst[:i]+(v,)+lst[i+1:]
    for count in (1,2,3,4,7,12,17):
        for iteration in range(6):
            huge=10**34 if iteration==0 else 1
            cuts=tuple(sorted(rng.sample(range(-15,22),count-1)))
            lines=tuple((rng.randint(-30,30)*huge,rng.randint(-40,40))for _ in range(count))
            t=app.Table(cuts,lines)
            lo=rng.randrange(count);hi=rng.randrange(lo,count)
            x,y=((1,0),(0,-7),(0,0),(-1,5),(9,12),(-12,0))[iteration]
            expected=tuple((m+x,b+y)if lo<=i<=hi else(m,b)for i,(m,b)in enumerate(lines))
            exact=app.Table(cuts,expected)
            options=[t,exact,app.Table(cuts,lines[:-1]),app.Table(cuts,expected+((0,0),)),exact]
            for j in {0,lo,hi,count-1}:
                m,b=expected[j]
                options.append(app.Table(cuts,changed(expected,j,(m+1,b-1))))
            # Exhaust the entire finite center of every partition and two
            # values in each unbounded tail. No use of the AST translator.
            def ordinal(k):return sum(k>=n for n in cuts)
            domain=range(-19,26)
            real=any(lo<=ordinal(k)<=hi and k*x+y!=0 for k in domain)
            call(t,"증감",lo+1,hi+1,x,y,options,[2,5]if real else [])
            for k in domain:
                slope,add=lines[ordinal(k)]
                assert exact.value(k)==slope*k+add+(k*x+y if lo<=ordinal(k)<=hi else 0)
                tally["observations"]+=1
            if not cuts:continue
            i=rng.randrange(len(cuts))
            old=cuts[i];new=old+rng.choice([-6,-2,-1,0,1,2,6])
            move=app.Table(changed(cuts,i,new),lines)
            valid=(tuple(sorted(set(move.cuts)))==move.cuts and any(t.value(k)!=move.value(k)for k in range(-25,30)))
            call(t,"경계",0,0,old,new,[move,t,move],[1,3]if valid else [])
    mono=app.Table((0,1),((2,5),(1,3),(4,9)))
    call(mono,"증감",2,2,5,0,[app.Table((0,1),((2,5),(6,3),(4,9)))],[])
    call(mono,"증감",2,2,0,5,[app.Table((0,1),((2,5),(1,8),(4,9)))],[1])
    for bad in (app.Table((1,1),mono.lines),app.Table((2,0),mono.lines),app.Table((1,),mono.lines)):
        call(bad,"증감",1,1,3,0,[bad,mono],[])
    for lo,hi in ((0,1),(2,1),(1,4)):
        call(mono,"증감",lo,hi,1,0,[mono],[])
    call(mono,"기타",1,2,1,1,[mono],[])
    same=app.Table((2,),((1,4),(3,0)))
    call(same,"경계",0,0,2,3,[app.Table((3,),same.lines)],[])
    call(same,"경계",0,0,2,4,[app.Table((4,),same.lines)],[1])
    return dict(tally)

def structural(w):
    body="""1 함수 계산 모듈:표 범위:공개
1-1 입력 수 종류:정수
1-2 출력 정수
1-3 조건 값:10<=수
1-3-1 참일때
1-3-1-1 조건 값:수>19
1-3-1-1-1 참일때
1-3-1-1-1-1 반환 수*4+8
1-3-1-1-2 거짓일때
1-3-1-1-2-1 반환 (수+4)*2
1-3-2 거짓일때
1-3-2-1 조건 값:3>=수
1-3-2-1-1 참일때
1-3-2-1-1-1 반환 수
1-3-2-1-2 거짓일때
1-3-2-1-2-1 반환 4+4*수"""
    source="""1 함수 동네운임 모듈:운송 범위:공개
1-1 입력 수량 종류:정수
1-2 출력 정수
1-3 반환 자료::계산(수:수량)"""
    results={}
    def example(key,src,request,expect,consumer=source):
        flags=build_one(w/key,src,consumer)
        a=app.Review(flags[0],flags[2],[flags[4]])
        result=a.run(request)
        assert result["status"]==expect,(key,result)
        assert not [x for x in a.log if x["command"]=="save-literals"]
        results[key]=[result["status"],result["result"].get("reason",""),len(a.proof)]
        return a
    q="동네 배송 4개 이상 10개 미만에서만 기본료를 4원에서 7원으로 올려 줘."
    a=example("balanced",body,q,"review")
    assert a.table.cuts==(4,10,20)and a.table.lines==((1,0),(4,7),(2,8),(4,8))
    example("product",body,"동네 10개 이상 20개 미만 기본료를 4원에서 7원으로 올려 줘.","unsupported")
    example("guard",body,"동네 구간 기준을 20개에서 25개로 바꿔 줘.","review")
    example("cross",body,"동네 구간 기준을 10개에서 21개로 바꿔 줘.","unsupported")
    example("nonlinear",body.replace("4+4*수","4+4*수*수"),q,"unsupported")
    example("unreachable",body.replace("3>=수","14>=수"),q,"unsupported")
    example("wrapper",body,q,"unsupported",source.replace("수:수량)","수:수량)+1"))
    example("multiple",body.replace("4+4*수","4+4+수"),q,"ask")
    example("either",body.replace("4+4*수","4+4+수"),q.replace("기본료를","기본료 둘 중 아무 하나를"),"review")
    return results
def integrity():
    with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as tmp:
        w=Path(tmp)
        return dict(vector=kernel(w),examples=structural(w))
def test_partitions():
    assert integrity()["vector"]["observations"]==1890
if __name__=="__main__":
    if not __debug__:raise SystemExit("no -O")
    result=integrity()
    if "--record"in sys.argv:save("relations",result)
    print("PASS",result)
