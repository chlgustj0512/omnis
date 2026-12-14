"""Independent project fixtures. No requested changes here."""
from trial_intent import *
PIN="e9094bd6d8645de91a57887cc3e84a1a0228e3fc0ce465501dc11aca90fcb4fb"
DATA=[
("실내요금 실외요금","분필 잉크","코트수 대여시간","공간계산",38,True,None),
("원격비용 방문비용","방울새 뱁새","기기수 작업일수","점검액",53,False,0),
("근해지급 원양지급","해초 산호","선박수 항해일수","운항계산",72,True,None),
("교육점수 실전점수","속도 높이","적중수 생존시간","등급산정",18,False,1),
("아침금액 저녁금액","유자 자몽","식판수 인원수","식당계산",68,True,None),
("법인비용 개인비용","보리 수수","계정수 개월수","고객계산",47,False,None),
("우편요금 특송요금","민들레 나리","봉투수 무게","발송합산",32,True,3),
("일반지급 긴급지급","미풍 훈풍","작업시간 작업자수","급여산정",97,False,None),
("저온비용 상온비용","포도 참외","상자수 기간","창고정산",45,True,2),
("북쪽계산 남쪽계산","노송 느티","관측시간 장치수","측정합산",87,False,None),
("오전정산 오후정산","구두 샌들","강의수 학생수","교실정산",39,True,None),
("FestivalFee TheaterFee","Grove Lane","booth day","rentSum",57,False,None),
("등록요금 연장요금","백로 솔개","수량 사용시간","통행계산",63,True,None),
("프리미엄가격 표준가격","서리 이슬","화면수 인원수","배정계산",35,False,0),
("가족합계 성인합계","비취 수정","일수 사람수","캠핑금액",92,False,None),
("고급요금 보통요금","장미 백합","페이지수 인쇄수","출판액",43,True,1),
("해외정산 국내정산","별빛 달무리","건수 파일수","전송합산",84,True,None),
("연속지급 단발지급","홍옥 청옥","참가자수 완주수","대회산정",69,False,None)]
def create():
    assert read(LOCK)==protocol()and digest(LOCK)==PIN
    rng=random.Random(120541)
    projects=[]
    for i,(roles,names,axes,func,n,shared,equal)in enumerate(DATA):
        c=dict(uid="motion-independent-101-"+str(i),roles=roles.split(),names=names.split(),axes=axes.split(),
               func=func,amount=n,shared=shared,equal=equal,order=rng.sample(list(range(4)),4))
        p=BASE/str(i)
        with tempfile.TemporaryDirectory(dir=ROOT/"tmp")as w:
            folder=Path(w)/"project"
            c["files"]=build(folder,c)
            if not p.exists():shutil.copytree(folder,p)
            assert c["files"]==signature(p)
        projects.append(c)
    data=dict(protocol=PIN,builder=digest(Path(__file__)),projects=projects)
    if not PROJECTS.exists():assert not SUITE.exists()
    driver.sealed(PROJECTS,data)
    return data
if __name__=="__main__":
    assert __debug__
    print(len(create()["projects"]),digest(PROJECTS))
