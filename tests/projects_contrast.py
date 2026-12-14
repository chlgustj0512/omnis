"""The unseen linked projects use new factorizations with different consumer names."""
from trial_contrast import *
CATALOG="""소매 도매 봉지수 납품횟수 봉지,개,bag 납품,회,delivery 원
기초 응용 문항수 응시횟수 문항,개,item 응시,회,try 점
하늘 바다 인쇄물수 배포횟수 인쇄물,부,sheet 배포,회,print 원
포장 방문 용기수 세척횟수 용기,개,box 세척,회,wash ml
냉각 가열 모터수 가동시간 모터,대,motor 시간,hour Wh
산책 달리기 코스수 완주횟수 코스,개,course 완주,회,lap 점
경제 특급 좌석수 예약기간 좌석,석,seat 일,하루,day 원
과수 채소 구획수 관개횟수 구획,개,plot 관개,회,cycle ml
반납 연장 도서수 대출기간 도서,권,book 일,하루,day 원
광장 골목 간판수 점등시간 간판,개,sign 시간,hour Wh
표준 맞춤 배지수 제작횟수 배지,개,badge 제작,회,batch 초
완행 쾌속 운반수 이동거리 운반,건,load 거리,킬로미터,km 원
도심 교외 거점수 배송횟수 거점,곳,base 배송,회,send 원
나무 강철 부품수 검사횟수 부품,개,part 검사,회,test 초
매장 출장 품목수 작업횟수 품목,개,item 작업,회,work 원
대형 소형 차량수 대여기간 차량,대,car 일,하루,day 원"""
def configs():
    rows=[]
    for i,line in enumerate(CATALOG.splitlines()):
        a,b,x,y,s,t,u=line.split()
        rows.append(dict(uid="contrast-107/"+str(i),func="합산",roles=[a+"예상",b+"예상"],names=["달빛","해솔"],
                         axes=[x,y],labels=[s.split(","),t.split(",")],amount=123+7*i,unit=u,shared=i%3!=2,
                         order=[[1,3,0,2],[3,2,1,0],[0,2,3,1],[2,3,1,0]][i%4],shape="tier" if i%2 else "ordinary",
                         equal=(i//2)%4,allow=True,preferRight=i%3==1))
    return rows
def lib(c,j,values):
    x,y=c["axes"];numbers=iter(values);f={}
    for k in c["order"]:
        v=[str(next(numbers)) for _ in range(prev.prev.terms(c)[k])]
        f[k]=v[0] if len(v)==1 else f"({v[0]}+{v[1]}-{v[2]})"
    assert next(numbers,None) is None
    expr={1:f"({f[1]}+{y}*{f[3]})*{x}+({f[0]}+{y}*{f[2]})",
          3:f"(({x}*{f[3]}+{f[2]})*{y}+{f[1]}*{x})+{f[0]}",
          0:f"{f[0]}+({f[2]}*{y}+({y}*{f[3]}+{f[1]})*{x})",
          2:f"({f[2]}+{f[3]}*{x})*{y}+({x}*{f[1]}+{f[0]})"}[c["order"][0]]
    rows=[f"1 함수 {c['func']} 모듈:규정 범위:공개",f"1-1 입력 {x} 종류:정수",f"1-2 입력 {y} 종류:정수",
          "1-3 출력 정수","1-4 상수 산출값 값:"+expr]
    if c["shape"]=="tier":
        rows+=["1-5 조건 값:"+x+"<=0","1-5-1 참일때","1-5-1-1 반환 산출값","1-5-2 거짓일때","1-5-2-1 반환 7+산출값"]
    else:rows+=["1-5 반환 산출값"]
    if j==0 and c["shared"]:
        rows.extend(["","2 함수 공통 모듈:규정 범위:공개","2-1 입력 값 종류:정수","2-2 출력 정수",f"2-3 반환 {c['amount']}+값"])
    return prev.last.pin("\n".join(rows),c["uid"]+"/"+str(j),1,True).encode()
def create():
    assert read(LOCK)==protocol() and not SUITE.exists() and not PROJECTS.exists()
    rows=configs()
    for i,c in enumerate(rows):
        p=BASE/str(i)
        with patch.multiple(prev,EXE=EXE,lib=lib):prev.prepare(p,c)
        with patch.object(successor_lab,"EXE",EXE):c["setup"]=old.registration(p,c)
        c["files"]=signature(p)
        print(i,c["amount"],c["unit"],flush=True)
    driver.sealed(PROJECTS,dict(protocol=digest(LOCK),builder=digest(Path(__file__)),projects=rows))
if __name__=="__main__":
    assert __debug__
    create()
