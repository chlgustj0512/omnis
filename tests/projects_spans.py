"""Prepare and seal fresh linked apps and their project metadata before writing tasks."""
from trial_spans import *
import successor_lab
CATALOG="""중앙 외곽 구역수 순찰횟수 구역,칸,zone 순찰,회,round m
일반 특송 봉투수 발송횟수 봉투,장,bag 발송,회,send 원
새싹 나무 모종수 분무횟수 모종,포기,plant 분무,회,spray ml
도보 차량 지점수 경유횟수 지점,곳,stop 경유,회,visit 분
강의 실습 교재수 인원수 교재,권,book 인원,명,person 원
정상 절전 센서수 계측횟수 센서,개,sensor 계측,회,read Wh
연습 대회 표적수 시합횟수 표적,개,target 시합,회,game 점
저속 급속 배터리수 충전횟수 배터리,개,cell 충전,회,cycle 초
겨울 여름 자전거수 사용기간 자전거,대,bike 일,하루,day 원
햇빛 그늘 화단수 관수횟수 화단,개,bed 관수,회,watering ml
가정 기업 회선수 설치횟수 회선,개,line 설치,회,setup 원"""
def configs():
    rows=[]
    for i,line in enumerate(CATALOG.splitlines()):
        a,b,x,y,s,t,u=line.split()
        rows.append(dict(uid="spans-106/"+str(i),func="환산",roles=[a+"예상",b+"예상"],names=["여울","등대"],
                         axes=[x,y],labels=[s.split(","),t.split(",")],amount=362+11*i,unit=u,shared=i%2==0,
                         order=[[2,0,3,1],[1,0,2,3]][i%2],shape="tier" if i%2==0 else "two",
                         equal=(i+1)%4,allow=True,preferRight=i%3==0))
    return rows
def lib(c,j,values):
    x,y=c["axes"];numbers=iter(values);f={}
    for k in c["order"]:
        v=[str(next(numbers)) for _ in range(prev.prev.terms(c)[k])]
        f[k]=v[0] if len(v)==1 else f"({v[0]}+{v[1]}-{v[2]})"
    assert next(numbers,None) is None
    expr=(f"({f[2]}*{y}+{f[0]})+({y}*{f[3]}+{f[1]})*{x}" if c["order"][0]==2 else
          f"({x}*{f[1]}+{f[0]})+{y}*({f[2]}+{x}*{f[3]})")
    rows=[f"1 함수 {c['func']} 모듈:규정 범위:공개",f"1-1 입력 {x} 종류:정수",f"1-2 입력 {y} 종류:정수",
          "1-3 출력 정수","1-4 상수 적용량 값:"+expr]
    if c["shape"]=="tier":
        rows+=["1-5 조건 값:"+x+">0","1-5-1 참일때","1-5-1-1 반환 적용량+7","1-5-2 거짓일때","1-5-2-1 반환 적용량"]
    else:rows+=["1-5 반환 적용량"]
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
