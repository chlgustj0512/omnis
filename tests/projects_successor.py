"""Held-out programs created after the reader and scoring protocol were frozen."""
from trial_successor import *
CATALOG="""순항 회항 경유지수 비행시간 지점,곳,stop 시간,hour m
저속 고속 묶음수 처리횟수 묶음,bundle 회,cycle 초
평일 주말 좌석수 관람시간 좌석,석,seat 시간,hour 원
지상 지하 센서수 채집기간 장치,대,sensor 일,하루,day Wh
동쪽 서쪽 걸음수 반복횟수 걸음,step 회,번,round cm
연습 실전 성공수 참가자수 성공,건,success 참가자,명,player 점
여름 겨울 객실수 숙박기간 객실,방,room 밤,박,night 원
직행 환승 승객수 정차횟수 승객,명,rider 정차,회,stop 분
화물 여객 편성수 운행시간 편성,train 시간,hour km
탐색 추적 구역수 시도횟수 구역,zone 시도,회,try 초
일반 특별 수강생수 수업시간 학생,명,student 시간,hour 원"""
def configs():
    rows=[]
    for i,line in enumerate(CATALOG.splitlines()):
        left,right,x,y,xs,ys,unit=line.split()
        rows.append(dict(uid="reopen/fresh/"+str(i),func="집계",roles=[left+"합계",right+"합계"],names=["솔향","바닷길"],
            axes=[x,y],labels=[xs.split(","),ys.split(",")],unit=unit,amount=48+13*i,
            order=[[1,0,3,2],[3,1,2,0],[2,0,3,1]][i%3],shape="cross"+str(i%3),shared=i%2==1,
            equal=[1,3,2,0,3,1,2,1,0,2,3][i],allow=True,preferRight=i%3==0))
    return rows
def lib(c,j,values):
    x,y=c["axes"]
    numbers=iter(values);f={}
    for k in c["order"]:
        s=[str(next(numbers)) for _ in range(prev.prev.terms(c)[k])]
        f[k]=s[0] if len(s)==1 else f"({s[0]}+{s[1]}-{s[2]})"
    assert next(numbers,None) is None
    expr=[f"({f[1]}*{x}+{f[0]})+({x}*{f[3]}+{f[2]})*{y}",
          f"({f[3]}*{y}+{f[1]})*{x}+({y}*{f[2]}+{f[0]})",
          f"({y}*{f[2]}+{f[0]})+({f[3]}*{y}+{f[1]})*{x}"][int(c["shape"][-1])]
    code=[f"1 함수 {c['func']} 모듈:규정 범위:공개",f"1-1 입력 {x} 종류:정수",f"1-2 입력 {y} 종류:정수","1-3 출력 정수",
          "1-4 상수 누계 값:"+expr,"1-5 반환 누계"]
    if j==0 and c["shared"]:
        code.extend(["","2 함수 공통 모듈:규정 범위:공개","2-1 입력 값 종류:정수","2-2 출력 정수",f"2-3 반환 값+{c['amount']}"])
    return prev.last.pin("\n".join(code),c["uid"]+"/"+str(j),1,True).encode()
def create():
    assert read(LOCK)==protocol() and not SUITE.exists() and not PROJECTS.exists()
    rows=configs()
    for i,c in enumerate(rows):
        p=BASE/str(i)
        with patch.multiple(prev,EXE=EXE,lib=lib):
            prev.prepare(p,c)
        c["setup"]=registration(p,c)
        c["files"]=signature(p)
        print(i,c["amount"],c["unit"],flush=True)
    driver.sealed(PROJECTS,dict(protocol=digest(LOCK),builder=digest(Path(__file__)),projects=rows))
if __name__=="__main__":
    assert __debug__
    create()
