"""Fresh source variants, issued after the reviewer and protocol were fixed."""
from pathlib import Path
import trial_guide as t

DATA="""객실 별채 투숙 숙박액 참조표 나팔 만월 호박 제비 지붕
성수기 비수기 출항 선박비 확인액 연두 말미잘 우물 기둥 수조
강당 운동장 개방 입장료 기준합 이삭 노을 목화 에움 연기
자필 인쇄 청첩장 초대비 정상표 물결 여울 새벽 쇠비름 해질녘
국산 수입 검품 분류액 기록합 초승 남실 꽃잎 잣나무 가을
구내 출장 식사 배식액 최종표 벌판 풍선 찻잔 빗방울 샘터
좌석 입석 공연 관람료 교차표 참새 물새 밤길 밤하늘 천장
시승 정비 예약 방문액 목록표 지평 바위 골목 물약 직선
딸기 포도 수확 체험료 조회액 북극 한라 매듭 먼지 볕살
도보 차량 진입 통행료 교통표 모래 남산 배추 대추 단풍
유선 무선 연결 전송액 사본표 처마 수풀 꽃씨 해님 박하
가족 개인 등록 회원비 외부표 참숯 황토 창틀 서리 낱말
교실 강좌 신청 참여비 별도합 수달 자갈 두루미 너울 땅콩
산촌 어촌 체험 하루액 기록표 석양 배꽃 철새 양초 꼬리
신문 잡지 구독 발송액 정산표 보리 종이 방울 홍시 등불
정기 임시 노선 이동비 감시액 레몬 대리석 사과 물레 누리
노랑 초록 도색 재료비 미리값 마을 달빛 날개 벽돌 벌집
인물 풍경 촬영 촬영료 외부합 낙엽 빗물 지도 조각 물감
버스 택시 환승 승차액 대조합 마루 옥돌 보석 오솔길 잎새
기차 여객선 여행 운임액 관찰표 순록 달팽이 별똥별 기와집 한낮"""


def configs():
    for i,row in enumerate(DATA.splitlines()):
        a,b,kind,fn,audit,x,y,*labels=row.split()
        size=3 if i in (0,3,5,6,8,11,16,18) else 2
        branches=[[key+"값",key+"차례"]+([key+"전달"] if (i+j)%2 else [])
                  for j,key in enumerate(labels[:size])]
        yield dict(uid=f"guide118/{i}",roles=[a+kind,b+kind],labels=[a,b],variant=9+i,
                   names=[x,y],func=fn,audit=audit,old=1140+i*30,rate=i%2==1,
                   shared=[(i+1)%size,(i//2)%size],branches=[branches,branches])


if __name__=="__main__":
    if not __debug__ or t.read(t.LOCK)!=t.protocol() or t.PROJECTS.exists() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    assert not Path(__file__).with_name("requests_guide.py").exists()
    batch=list(configs())
    assert len(batch)==20
    for i,p in enumerate(batch):
        p["files"]=t.f.build(t.BASE/str(i),p)
        print(i+1,p["roles"],p["old"],p["rate"],p["shared"],flush=True)
    t.seal(t.PROJECTS,dict(protocol=t.digest(t.LOCK),builder=t.digest(Path(__file__)),projects=batch))
