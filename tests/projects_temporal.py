"""Sealed projects. Frozen before authoring requests."""
from pathlib import Path
import trial_temporal as t

DATA="""해변 호수 순찰 순찰보상 관제대조 가시꽃 민들레씨 다홍색 펭귄 양치류 462
무인 유인 반납 반송액 회계일지 흑설탕 호밀빵 고운말 절구통 직박구리 235
야외 실내 관람 예매액 방문통계 다람쥐 해안선 하얀눈 밤송이 평행선 2750
아동 일반 대여 부가적립 대출집계 우체통 김구름 갈색곰 귤나무 목련꽃 163
유선 무선 개통 설치합산 계약목록 반달곰 고양이발 붓꽃 달맞이꽃 설탕물 4260
도서 산간 발송 배송합산 지출확인 황매화 생강차 잎새 구절초 방울토마토 365
왼쪽 오른쪽 착륙 활주점수 운항확인 봄노을 눈꽃송이 시계꽃 왕관 수리부엉이 615
새벽 한낮 예약 할인총액 상점집계 고운빛 새털구름 갈매나무 훈민 마가목 847
우편 전자 발급 수수합계 발급대조 겹벚꽃 돌단풍 길동이 오목눈이 밤하늘 1780
본선 예선 완주 합산포인트 대회장부 기러기풀 애기별꽃 푸른바람 이파리 산수유 278
시내 교외 반출 반출요금 세입기록 비파나무 동자꽃 노란우산 바람개비 나무늘보 5960
북문 남문 퇴장 보너스합 통행대조 물빛새 동쪽별 아침별 마름모 느릅나무 524
천장 벽면 도장 견적금액 작업정산 은행잎 노랑새 암벽 바위솔 산새 3640
바다 강변 청소 봉사적립 환경대조 해바라기씨 감나무잎 밤나무 새소리 수양버들 461
일반 특급 수거 수거합산 정산기록 이끼숲 노랑나비 별빛밤 수달 둥근달 7420
왕복 편도 항해 운임총액 선박기록 청개구리 다락방 달팽이자리 개울물 푸른솔 935
자동 수동 검수 검수요금 검사대조 푸른잎사귀 귤꽃 해파리 물안경 설원 2660
겨울 여름 강습 교육총액 출석합계 눈사슴 달그림자 부엉이풀 선인장 자작나무숲 418
인쇄 전송 접수 대행비용 작업대장 고드름 작은별자리 소금쟁이 노루발 산철쭉 7480
농촌 도시 체험 지급합 지급장부 포도나무 감자꽃 소나무길 딸기잼 하얀등대 675"""


def configs():
    for i,line in enumerate(DATA.splitlines()):
        a,b,topic,root,shared,x,y,l,m,n,amount=line.split()
        size=3 if i in [1,2,4,7,8,11,16,19] else 2
        # Both packages expose the same names. Some private paths are deeper.
        branches=[[name+"수치",name+"환산"]+([name+"내역",name+"전달"] if (i+j+1)%3==0 else [])
                  for j,name in enumerate([l,m,n][:size])]
        yield dict(uid=f"time121/{i}",roles=[a+topic,b+topic],labels=[a,b],variant=89+i,
                   names=[x,y],func=root,audit=shared,old=int(amount),rate=i%2==1,
                   shared=[(i//2)%size,(i+1)%size],branches=[branches,branches])


if __name__=="__main__":
    if not __debug__ or t.protocol()!=t.read(t.LOCK) or t.PROJECTS.exists() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    assert not Path(__file__).with_name("requests_temporal.py").exists()
    batch=list(configs())
    assert len(batch)==20
    for i,p in enumerate(batch):
        p["files"]=t.f.build(t.BASE/str(i),p)
        print(i+1,p["roles"],p["old"],p["rate"],p["shared"],flush=True)
    t.seal(t.PROJECTS,dict(protocol=t.digest(t.LOCK),builder=t.digest(Path(__file__)),projects=batch))
