"""Sealed after protocol, before writing the user requests."""
from pathlib import Path
import trial_amount as t

DATA="""소포 서류 등기 발송차액 우편원장 초록우체국 하늘편지 별바다나무 장미소금 북극여행 289 등기접수
성인 청소년 요가 강좌비정산 참여대장 해바라기집 고추잠자리 장미찻집 흰구름창문 솔방울언덕 12600 수강확인
겨울 여름 캠프 활동비산출 야영내역 방울토마토 수련고개 쟁반달빛 포근한마을 레몬나룻배 773 참여확정
급행 완행 환승 환승정산 환승통계 닻별정거장 꽃구름다리 동백예술관 청록조약돌 달맞이뜨락 1580 이용승인
철도 선박 탁송 화물부담액 선적원장 감나무공원 대추나뭇잎 하얀돛단배 편백사잇길 제비오솔길 17830 탁송확정
아동 성인 대출 대출적립금 대출내역 샛별시냇가 보랏빛바위 꽃잎우체통 구름낚싯대 청포도잎 528 도서반납
오전 야간 주차 차량정액 주차통계 담쟁이계단 한밤언덕 황토오솔길 너구리우물 홍차향기 4170 주차완료
저층 고층 운반 운반산출액 운반통계 바람다래 달토끼연못 매화호숫가 소나기선물 참외우산 462 운반확인
방문 출장 세차 세척추가금 세차목록 산호항아리 봄비꽃길 갈매기마을 새벽물결 은행단풍잎 832 작업완료
실내 야외 촬영 촬영기본액 촬영결산 나팔꽃소풍 달팽이우산 다람쥐도서관 자두공방 국화방석 24100 촬영확정
단체 개인 상담 상담기초액 상담장부 석양정류장 올챙이연못 까치달력 메밀꽃산책 푸른비탈길 16940 상담인정
유리 도자기 포장 파손보험료 보장통계 파랑새서재 산딸기수풀 여름소낙비 골목등불 잣나무책방 397 보험동의
매장 배달 간식 간식비합산 간식장부 쪽빛도화지 이른단풍 바람손수건 매화찻잔 호숫가소풍 137 주문정산
가정 업소 청소 청소이용료 청소내역 흰꽃마당 물떼새나루 복숭아언덕 금빛다람쥐 파도정원길 26400 청소완료
전기 일반 자전거 자전거수당 자전거정산서 비단풍선 진주마루 꾀꼬리동산 소나무평원 이슬그림자 2460 대여승인
평일 휴일 세탁 세탁건당액 세탁기록 노을찻잔 반달편지 삼색연필 다홍비단 보리밭고개 615 세탁인수"""

def configs():
    for i,line in enumerate(DATA.splitlines()):
        a,b,topic,root,shared,x,y,l,m,n,amount,condition=line.split()
        size=3 if i in (0,3,5,7,8,10) else 2
        branches=[[name+"산정",name+"반영"]+[name+s for s in ("확인","소계","전달")[:(i+2*j+1)%4]]
                  for j,name in enumerate([l,m,n][:size])]
        yield dict(uid=f"amount135/{i}",roles=[a+topic,b+topic],labels=[a,b],condition=condition,variant=450+i,
                   names=[x,y],func=root,audit=shared,old=int(amount),rate=i in (0,2,5,7,8,11,12,15),
                   shared=[(i+1)%size,(i+1)%size if size==2 else (i+2)%size],branches=[branches,branches])

if __name__=="__main__":
    if not __debug__ or t.protocol()!=t.read(t.LOCK) or t.PROJECTS.exists() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    assert not Path(__file__).with_name("requests_amount.py").exists()
    batch=list(configs())
    assert len(batch)==16
    with t.on_host():
        for i,p in enumerate(batch):
            folder=t.BASE/str(i)
            p["files"]=t.f.build(folder,p)
            print(i+1,p["roles"],p["old"],p["rate"],p["shared"],flush=True)
    t.seal(t.PROJECTS,dict(protocol=t.digest(t.LOCK),builder=t.digest(Path(__file__)),projects=batch))
