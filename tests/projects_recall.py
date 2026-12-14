"""New projects created after freezing the trial code."""
from pathlib import Path
import trial_recall as t

DATA="""동관 별관 견학 견학비합산 센터장부 산벚나무 지평선 구름다리 꽃나비 모란꽃 2540
낮잠 야간 돌봄 돌봄누적 월말확인 방아꽃 보리이삭 이른달 돌고래별 징검돌 326
도보 자전거 완주 통과누계 공식기록 조약돌밭 석양빛 복숭아꽃 왕벚꽃 은빛모래 489
내륙 도심 집하 집하소계 발송감사 고사리잎 달뜨는길 달래밭 메추라기 돌멩이 657
좌석 입석 승차 승차정산 운영대조 은하숲 구름꽃 사잇길 아기별꽃 비취색 2580
종이 금속 수거 분리보상 전체회수 성곽길 강가집 쑥부쟁이 느티잎 분홍빛 466
동쪽 서쪽 탐험 획득총점 도전과제 까치집 오동잎 오솔길 감빛 설국화 308
근거리 장거리 이동 추가소모 출차내역 연꽃잎 솔방울새 작은연못 미풍 푸른점 824
노을 아침 비행 연료점검 시험비용 야자나무 돌산길 바람새 용담꽃 나무시계 739
원두 찻잎 포장 판매보상 출하장부 파도빛 푸른들 우산꽃 산마루길 시계바늘 534
낚시 채집 발견 성취합산 탐사일지 밤송이길 은방울새 노란나비 산열매 열매달 418
기관 개인 납품 거래총액 반품검토 둘레길 바나나잎 맑은강물 잎사귀길 개미새 379
강당 체육관 행사 행사견적 정산대조 소낙비 솔숲길 등불꽃 나무사다리 달조각 5620
통학 일반 탑승 적립집계 이용장부 민트잎 눈결정 고운들 물고기자리 감나무꽃 413
유료 무료 체험 체험점수 체험기록 흰돌밭 등대섬 들장미 별사탕길 바다나리 829
우유 두유 배달 배달비합 수량정산 얼음꽃 작은등불 봄소풍 방울새풀 모래바닥 468
야외 실내 점검 안전비용 결산항목 쇠별꽃 하얀숲 연못가 물레방아 일출봉 6430
일반 신속 인화 인화총액 촬영기록 나비구름 밀밭길 복숭아밭 흰구름길 섬하늘 567
단기 장기 임대 관리요금 입주장부 달토끼풀 아기구름 물방울꽃 고래등불 산비탈 7830
동선 서선 운행 주행합산 지출자료 은빛연못 밤열차 솔향기 봄하늘빛 수평선길 245"""


def configs():
    for i,line in enumerate(DATA.splitlines()):
        a,b,topic,root,shared,x,y,l,m,n,amount=line.split()
        size=3 if i in [0,3,5,6,9,10,16,18] else 2
        # Both packages expose the same names. Some private paths are deeper.
        branches=[[name+"기준",name+"전용합"]+([name+"기록",name+"전달값"] if (i+j)%2==1 else [])
                  for j,name in enumerate([l,m,n][:size])]
        yield dict(uid=f"recall122/{i}",roles=[a+topic,b+topic],labels=[a,b],variant=114+i,
                   names=[x,y],func=root,audit=shared,old=int(amount),rate=i%2==1,
                   shared=[i%size,i%size if size==2 else (i+1)%size],branches=[branches,branches])


if __name__=="__main__":
    if not __debug__ or t.protocol()!=t.read(t.LOCK) or t.PROJECTS.exists() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    assert not Path(__file__).with_name("requests_recall.py").exists()
    batch=list(configs())
    assert len(batch)==20
    for i,p in enumerate(batch):
        p["files"]=t.f.build(t.BASE/str(i),p)
        print(i+1,p["roles"],p["old"],p["rate"],p["shared"],flush=True)
    t.seal(t.PROJECTS,dict(protocol=t.digest(t.LOCK),builder=t.digest(Path(__file__)),projects=batch))
