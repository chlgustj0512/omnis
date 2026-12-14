"""Separate examples for original snapshots, chains and clarification."""
from trial_phrases import *
CATALOG="""새벽 오후 화분수 가동시간 화분,개,pot 시간,hour ml
단기 장기 인원수 체류기간 인원,명,guest 밤,박,night 원
바닥 천장 블록수 도색횟수 블록,칸,block 도색,회,coat 초
유선 무선 노드수 동작시간 노드,대,node 시간,hour Wh
수동 자동 페이지수 복사횟수 장,페이지,page 부,회,copy 원
본선 예선 고리수 시도횟수 고리,개,ring 시도,회,try 점
직선 곡선 바퀴수 주행시간 바퀴,lap 시간,hour m
보통 정밀 칩수 검사횟수 칩,개,chip 검사,회,test ms
동편 서편 선반수 대여기간 선반,칸,shelf 일,하루,day 원
민속 현대 동작수 반복횟수 동작,개,move 반복,회,round 초
육상 해상 운송수 운항시간 운송,건,trip 시간,hour km
실내 야외 수업수 참여자수 수업,회,lesson 참여자,명,person 점
초급 고급 조각수 제출횟수 조각,개,piece 제출,회,entry 점
안내 해설 방문자수 진행시간 방문자,명,guest 시간,hour 원"""
def configs():
    result=[]
    for i,line in enumerate(CATALOG.splitlines()):
        a,b,x,y,s,t,u=line.split()
        result.append(dict(uid="phrase-105/"+str(i),func="모으기",roles=[a+"예상",b+"예상"],names=["아지랑이","물보라"],
            axes=[x,y],labels=[s.split(","),t.split(",")],amount=201+i*8,unit=u,shared=i%3!=1,
            order=[[3,2,0,1],[1,3,2,0],[0,2,1,3]][i%3],shape="tier" if i%3==0 else "twice",
            equal=(i+2)%4,allow=True,preferRight=i%2==1))
    return result
def lib(c,j,values):
    x,y=c["axes"];numbers=iter(values);f={}
    for k in c["order"]:
        v=[str(next(numbers)) for _ in range(prev.prev.terms(c)[k])]
        f[k]=v[0] if len(v)==1 else f"({v[0]}+{v[1]}-{v[2]})"
    assert next(numbers,None) is None
    expr={3:f"{y}*({f[3]}*{x}+{f[2]})+({f[0]}+{f[1]}*{x})",
          1:f"({f[1]}+{f[3]}*{y})*{x}+{f[2]}*{y}+{f[0]}",
          0:f"({f[0]}+{f[2]}*{y})+{x}*({f[1]}+{y}*{f[3]})"}[c["order"][0]]
    rows=[f"1 함수 {c['func']} 모듈:규정 범위:공개",f"1-1 입력 {x} 종류:정수",f"1-2 입력 {y} 종류:정수",
          "1-3 출력 정수","1-4 상수 기본분 값:"+expr]
    if c["shape"]=="tier":
        rows+=["1-5 조건 값:"+x+"<=0","1-5-1 참일때","1-5-1-1 반환 기본분","1-5-2 거짓일때","1-5-2-1 반환 7+기본분"]
    else:rows+=["1-5 반환 기본분"]
    if j==0 and c["shared"]:
        rows.extend(["","2 함수 공통 모듈:규정 범위:공개","2-1 입력 값 종류:정수","2-2 출력 정수",f"2-3 반환 {c['amount']}+값"])
    return prev.last.pin("\n".join(rows),c["uid"]+"/"+str(j),1,True).encode()
def create():
    assert read(LOCK)==protocol() and not SUITE.exists() and not PROJECTS.exists()
    rows=configs()
    for i,c in enumerate(rows):
        p=BASE/str(i)
        with patch.multiple(prev,EXE=EXE,lib=lib):prev.prepare(p,c)
        c["setup"]=old.registration(p,c)
        c["files"]=signature(p)
        print(i,c["amount"],c["unit"],flush=True)
    driver.sealed(PROJECTS,dict(protocol=digest(LOCK),builder=digest(Path(__file__)),projects=rows))
if __name__=="__main__":
    assert __debug__
    create()
