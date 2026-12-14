"""Independent project registration; no operation, side or new value."""
from trial_quantities import *
CATALOG="""아침야영 저녁야영 텐트수 숙박수 텐트,tent 박,night
수거 배달 봉투수 구간수 봉투,bag 구간,segment
산악 해안 자전거수 이용일수 자전거,bike 일,하루,day
급속 완속 차량수 대기시간 차량,자동차,차,car 시간,hour
입실 퇴실 객실수 예약일수 객실,방,room 일,하루,day
시내 외곽 팩수 방문수 팩,묶음,pack 방문,visit
단기 장기 의자수 대여주수 의자,chair 주,week
아동 성인 독자수 구독월수 독자,reader 달,개월,month
무인 유인 기기수 사용시간 기기,장비,device 시간,hour
점심 저녁 식탁수 회차수 식탁,테이블,table 회,회차,round
제주 육지 화물수 이동거리 화물,cargo 거리,킬로미터,km
일반 특급 통수 이용일수 통,용기,can 일,하루,day
자율 지정 자리수 이용주수 자리,좌석,seat 주,week
녹음 편집 파일수 소요시간 파일,file 시간,hour
봄학기 가을학기 교실수 수업일수 교실,classroom 일,하루,day
실외 실내 차양수 대여월수 차양,awning 달,개월,month
동편 서편 창고수 사용주수 창고,warehouse 주,week
정문 후문 방문자수 주차시간 방문자,visitor 시간,hour
오전 오후 침대수 이용일수 침대,bed 일,하루,day
장내 장외 의류수 보관주수 의류,옷,suit 주,week"""
def register():
    assert read(LOCK)==protocol()and not SUITE.exists()and not PROJECTS.exists()
    rng=random.Random(937122)
    result=[]
    for i,line in enumerate(CATALOG.splitlines()):
        a,b,x,y,xs,ys=line.split()
        c=dict(uid="quantity-series/"+str(i),func="산출값"+chr(44032+28*i),
               roles=[a+"요금",b+"요금"],names=["도토리","솔방울"],axes=[x,y],amount=101+i*7,
               shared=i%4==1,equal=[None,3,2,0,1][i%5],allow=i%6!=4,preferRight=i%2==0,
               order=rng.sample(range(4),4),labels=[xs.split(","),ys.split(",")])
        p=BASE/str(i)
        last.build(p,c)
        c["setup"]=bind(p,c["labels"])
        c["files"]=signature(p)
        result.append(c)
        if i%5==4:print(i+1,flush=True)
    driver.sealed(PROJECTS,dict(protocol=digest(LOCK),builder=digest(Path(__file__)),projects=result))
    print("PASS",len(projects()[1]),digest(PROJECTS))
if __name__=="__main__":
    assert __debug__
    register()
