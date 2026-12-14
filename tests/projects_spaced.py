"""Sealed after protocol, before writing the user requests."""
from pathlib import Path
import trial_spaced as t

DATA="""봄 겨울 묘목 식재비용 양묘기록 소금언덕 구슬연못 느릅나루 반달소리 돌개바다 624
쌀 밀 제분 가루정산 작업대장 조약돌비 연못산책 눈꽃자락 바위마당 가을연못 3870
금 은 세공 공임조회 보석장부 노을분수 두루미길 아침나루 토끼구름 깊은항구 6920
동 서 관람석 입장계산 공연통계 책갈피숲 낙엽정원 해오름터 사계절뜰 대숲하늘 515
대면 원격 상담 상담비목 주간집계 밤빛조각 개울우체국 과수원길 작은그늘 나무다락 1710
공용 개인 사물함 보관정산 사용기록 호수자락 버들다리 은하수섬 검은산맥 산새마을 955
새벽 저녁 수영 강습비목 운동기록 돌담동네 대나무배 아지랑이길 고운비단 달팽이집 7430
기본 고급 포장 꾸밈정산 주문내역 개나리숲 사과마당 그림자길 수풀정원 담쟁이꽃 205
유아 청소년 독서 독서집계 도서기록 수련화단 소나무별 느린우편 주황지붕 설탕언덕 208
일반 대형 주차 주차금액 출차기록 향나무길 조개나루 솔잎향기 겨울뜰길 제비바위 2620
개별 단체 견학 방문비용 현장장부 은빛망토 구름나루 아침정원 보석단추 함박눈길 1180
창가 복도 좌석 지정금액 예약대장 잣나무길 들꽃축제 까치다리 이끼정원 멀리바다 4680
도심 교외 운반 운송계산 배차장부 꽃무늬섬 저녁나팔 도토리길 튤립화단 대문너머 348
야외 실내 대관 공간비용 시설내역 보랏빛비 종이호수 포도넝쿨 늘푸른집 알록달록 8570
기본 특별 검진 검진집계 병원기록 귤빛물결 호수솜털 청포도밭 꽃바람길 모래작품 3380
개인 단체 식권 식권정산 판매합계 계란꽃길 모래호수 분홍빛별 누런들판 아기자라 237"""

def configs():
    for i,line in enumerate(DATA.splitlines()):
        a,b,topic,root,shared,x,y,l,m,n,amount=line.split()
        size=3 if i in (0,3,4,7,8,10) else 2
        branches=[[name+"산정",name+"반영"]+[name+s for s in ("확인","소계","전달")[:(i+2*j+1)%4]]
                  for j,name in enumerate([l,m,n][:size])]
        yield dict(uid=f"spaced132/{i}",roles=[a+topic,b+topic],labels=[a,b],variant=331+i,
                   names=[x,y],func=root,audit=shared,old=int(amount),rate=i in (0,3,5,7,8,10,12,15),
                   shared=[(i+1)%size,(i+1)%size if size==2 else (i+2)%size],branches=[branches,branches])

if __name__=="__main__":
    if not __debug__ or t.protocol()!=t.read(t.LOCK) or t.PROJECTS.exists() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    assert not Path(__file__).with_name("requests_spaced.py").exists()
    batch=list(configs())
    assert len(batch)==16
    with t.on_host():
        for i,p in enumerate(batch):
            folder=t.BASE/str(i)
            p["files"]=t.f.build(folder,p)
            print(i+1,p["roles"],p["old"],p["rate"],p["shared"],flush=True)
    t.seal(t.PROJECTS,dict(protocol=t.digest(t.LOCK),builder=t.digest(Path(__file__)),projects=batch))
