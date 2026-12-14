"""Prepare and seal fresh linked apps and their project metadata before writing tasks."""
from lookup_spans import *
import successor_lab
CATALOG="""입문 심화 강좌수 수강기간 강좌,개,course 일,하루,day 원
직접 위탁 물품수 배송횟수 물품,개,item 배송,회,delivery 원
온실 노지 묘목수 살수횟수 묘목,그루,tree 살수,회,water ml
시내 교외 정류장수 운행횟수 정류장,곳,stop 운행,회,trip 초
상행 하행 계단수 회전횟수 계단,칸,stair 회전,회,turn 점
냉장 냉동 장치수 운전시간 장치,대,device 시간,hour Wh
동문 남문 차량수 주차기간 차량,대,car 일,하루,day 원
신속 정규 서류수 처리횟수 서류,장,page 처리,회,batch 분
주간 야간 구간수 주행횟수 구간,개,section 주행,회,run m
외부 내부 방수 청소횟수 방,실,room 청소,회,clean 분
단체 개인 이용자수 이용기간 이용자,명,user 일,하루,day 원"""
def configs():
    rows=[]
    for i,line in enumerate(CATALOG.splitlines()):
        a,b,x,y,s,t,u=line.split()
        rows.append(dict(uid="lookup-106/"+str(i),func="산정",roles=[a+"예상",b+"예상"],names=["은하","서리"],
                         axes=[x,y],labels=[s.split(","),t.split(",")],amount=531+13*i,unit=u,shared=i%2==0,
                         order=[[2,0,3,1],[1,0,2,3]][i%2],shape="tier" if i%2==0 else "two",
                         equal=(i+1)%4,allow=True,preferRight=i%3==0))
    return rows
def lib(c,j,values):
    x,y=c["axes"];numbers=iter(values);f={}
    for k in c["order"]:
        v=[str(next(numbers)) for _ in range(prev.prev.terms(c)[k])]
        f[k]=v[0] if len(v)==1 else f"({v[0]}+{v[1]}-{v[2]})"
    assert next(numbers,None) is None
    expr=(f"({y}*{f[2]}+{f[0]})+{x}*({f[3]}*{y}+{f[1]})" if c["order"][0]==2 else
          f"({f[1]}*{x}+{f[0]})+({f[2]}+{f[3]}*{x})*{y}")
    rows=[f"1 함수 {c['func']} 모듈:규정 범위:공개",f"1-1 입력 {x} 종류:정수",f"1-2 입력 {y} 종류:정수",
          "1-3 출력 정수","1-4 상수 사용량 값:"+expr]
    if c["shape"]=="tier":
        rows+=["1-5 조건 값:"+x+">0","1-5-1 참일때","1-5-1-1 반환 사용량+7","1-5-2 거짓일때","1-5-2-1 반환 사용량"]
    else:rows+=["1-5 반환 사용량"]
    if j==0 and c["shared"]:
        rows.extend(["","2 함수 공통 모듈:규정 범위:공개","2-1 입력 값 종류:정수","2-2 출력 정수",f"2-3 반환 값+{c['amount']}"])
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
