"""Registration data, independent of requests. Deliberately reuse the surface words 대, 권, 장."""
from trial_choices import *
CATALOG="""반납 연장 도서수 연체일수 도서,책,권,book 일,하루,day
창가 복도 운행수 고객수 운행,회,trip 고객,승객,명,person
방문 택배 작업시간 출력물수 시간,hour 출력물,장,print
긴급 정기 기계수 점검수 기계,대,machine 점검,회,check
온라인 현장 입장권수 행사일수 입장권,권,ticket 일,하루,day
성수기 비수기 이용일수 천막수 일,하루,day 천막,동,tent
주중 주말 강좌수 강의시간 강좌,과목,course 시간,hour
국내 해외 사진수 배송거리 사진,장,photo 거리,킬로미터,km
지상 지하 주차일수 자동차수 일,하루,day 자동차,대,car
개인 단체 보드수 사용주수 보드,대,board 주,week
일회 정액 상영시간 관람객수 시간,hour 관람객,명,visitor
노지 온실 묘목수 관리일수 묘목,나무,그루,tree 일,하루,day
서류 소포 구간수 봉투수 구간,segment 봉투,장,bag
창작 감상 활동수 참가자수 활동,회,session 참가자,명,person
심야 주간 탁자수 대여시간 탁자,식탁,table 시간,hour
일찍 늦게 사용월수 보관함수 달,개월,month 보관함,칸,locker
신규 기존 건물수 거주기간 건물,동,building 달,개월,month
버스 기차 유아수 이용거리 유아,명,child 거리,킬로미터,km
북쪽 남쪽 장비수 이용시간 장비,대,device 시간,hour
내륙 도서 소화물수 운송횟수 소화물,상자,box 회,운송,trip
교육 상업 영상수 길이 영상,편,video 분,minute
전시 판매 강당수 개최일수 강당,곳,hall 일,하루,day"""
def configs():
    rows=[];rng=random.Random(44291)
    for i,line in enumerate(CATALOG.splitlines()):
        a,b,x,y,xs,ys=line.split()
        shape=("factor","tier","mirror")[i%3]
        order={"factor":[0,1,3,2],"mirror":[2,3,0,1],"tier":rng.sample(range(4),4)}[shape]
        rows.append(dict(uid="choices-fresh/"+str(i),func="산정",roles=[a+"요금",b+"요금"],names=["보라빛","노을빛"],
            axes=[x,y],labels=[xs.split(","),ys.split(",")],amount=302+11*i,shape=shape,order=order,
            shared=i%4==2,equal=[3,2,None,1,0][i%5],allow=i%7!=6,preferRight=i%2==0))
    return rows
def create():
    assert read(LOCK)==protocol()and not SUITE.exists()and not PROJECTS.exists()
    result=[]
    for i,c in enumerate(configs()):
        p=BASE/str(i)
        result.append(build(p,c))
        if i%5==4:print(i+1,flush=True)
    driver.sealed(PROJECTS,dict(protocol=digest(LOCK),builder=digest(Path(__file__)),projects=result))
    print("PASS",len(projects()[1]),digest(PROJECTS))
if __name__=="__main__":
    assert __debug__
    create()
