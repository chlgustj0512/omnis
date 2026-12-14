"""The projects and all alternatives are created without receiving requests."""
from trial_goals import *
PIN="b359555cc7b645a02a5a78d4591b26564e6fd188bd908fbee3dbd1859628d4c2"
DATA=[
("우물 강물","농장관수량 화원관수량","구역수 가동분수","급수예측",23,[3,0,2,1]),
("금빛 바람빛","일반전투점수 협동전투점수","연속수 처치수","정산치",15,[2,1,3,0]),
("창가 복도","음향실예약액 영상실예약액","인원수 대관시간","이용총액",52,[0,3,1,2]),
("도토리 밤송이","북부배송비 남부배송비","구간수 상자수","배송견적",64,[1,2,0,3]),
("달력 공책","주간연산비 야간연산비","장치수 가동시간","작업액",41,[2,3,0,1]),
("미풍 강풍","산책길조명량 광장조명량","조명수 점등시간","총전력량",32,[1,3,2,0]),
("초록 회색","단편필름분량 장편필름분량","장면수 촬영일수","누적분량",19,[3,2,0,1]),
("무지개 하늘길","열차운행비 선박운행비","승객수 정차수","운영금",66,[0,1,3,2]),
("물레 방울","청소년교실점수 성인교실점수","참가수 정답수","진도합",37,[3,0,1,2]),
("구름산 모래산","모험던전보상 탐험던전보상","층수 보석수","경험값",71,[1,2,3,0]),
("작은길 넓은길","골목청소비 도로청소비","면적 인원수","예산총액",54,[0,2,3,1]),
("겨자 들깨","해안경비액 내륙경비액","주행거리 체류일수","계산합",11,[2,0,1,3])]
def tasks():
    for i,(names,roles,axes,fn,v,order)in enumerate(DATA):
        yield dict(uid="goal-compare/"+str(i),names=names.split(),roles=roles.split(),axes=axes.split(),
                   func=fn,values=[v]*4,order=order)
def create():
    assert digest(PROTOCOL)==PIN and protocol()==read(PROTOCOL)
    data=[]
    for i,c in enumerate(tasks()):
        p=BASE/str(i)
        if p.exists():
            with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as d:
                q=Path(d)/"copy";build(q,c)
                assert signature(q)==signature(p)
        else:build(p,c)
        data.append(dict(**c,files=signature(p)))
    driver.sealed(PROJECTS,dict(protocol=PIN,builder=digest(Path(__file__)),projects=data))
    projects()
if __name__=="__main__":
    assert __debug__
    create()
    print("PASS projects",digest(PROJECTS))
