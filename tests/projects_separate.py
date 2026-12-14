"""New sources after the protocol was sealed. The task text is created separately."""
from pathlib import Path
import trial_separate as t

DATA="""사막 설원 완주 보상산출 대회기록 바람개비 수풀 노을빛 새들 구름길 320
일반 황금 채집 획득량 표본저장 실타래 푸른빛 나팔꽃 깃털 별자리 18
국내 국제 발송 운송비 별도검사 산마루 잔물결 탑재 상자끈 동굴 2700
산길 해안 이동 피로도 경로비용 파초 은사시 반달 참나리 사잇길 27
당일 예약 인쇄 준비액 표준결제 대보름 흰여울 무지개 봄비 방패 850
지상 지하 주행 보너스 경기통계 푸름 자갈밭 문양 재질 장막 45
문자 음성 알림 고정대기 기준대기 달맞이 바닷가 유리창 연못가 물소리 380
공연 전시 관람 정산액 확인대장 홍차 호박꽃 종달새 까마귀 버찌 1250
새벽 저녁 배송 별도요금 보조표 돌다리 눈꽃 물풀 연두빛 자수정 930
직선 곡선 통과 통과점수 순위판 솜사탕 옥구슬 무늬목 은방울 산길꽃 68
수중 공중 훈련 회복치 훈련표 솔잎 등잔 수련꽃 고래별 아침별 145
현장 우편 접수 발급비용 검사대장 진달래 빛결 그믐달 낙숫물 흰구름 1470
학교 직장 방문 수당합 연말표 억새 빙벽 소낙비 노란별 수레 530
빨강 파랑 연결 연장점 관측값 은박 노을산 사철 봄꽃 색연필 38
남부 북부 송신 준비시간 동기값 조약돌 달무리 아침이슬 옥수수 바람길 92
대여 판매 대금 청구합 합산검토 열매 눈송이 흑단 도토리 나라 2080
황야 숲속 탐험 모험점수 탐험대장 버들 고추잠자리 소나무 하얀돌 상록수 360
모자 신발 제작 제작비 동시계산 밤나무 느티나무 제비꽃 능금 흰나비 1720
동쪽 서쪽 통신 기본지연 전송검사 바다빛 하늘빛 메밀 창문틀 고사리 410
고급 보통 수집 점수합계 자료저장 개울가 나루터 양귀비 바위틈 비단 34"""


def configs():
    for i,line in enumerate(DATA.splitlines()):
        a,b,topic,root,shared,x,y,l,m,n,amount=line.split()
        size=3 if i in [0,2,5,7,9,10,17,18] else 2
        # Both packages expose the same names. Some private paths are deeper.
        branches=[[name+"값",name+"계산"]+([name+"합",name+"연결"] if (i+j)%3==0 else [])
                  for j,name in enumerate([l,m,n][:size])]
        yield dict(uid=f"separate119/{i}",roles=[a+topic,b+topic],labels=[a,b],variant=31+i,
                   names=[x,y],func=root,audit=shared,old=int(amount),rate=i%2==1,
                   shared=[(i//2)%size,(i+1)%size],branches=[branches,branches])


if __name__=="__main__":
    if not __debug__ or t.protocol()!=t.read(t.LOCK) or t.PROJECTS.exists() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    assert not Path(__file__).with_name("requests_separate.py").exists()
    batch=list(configs())
    assert len(batch)==20
    for i,p in enumerate(batch):
        p["files"]=t.f.build(t.BASE/str(i),p)
        print(i+1,p["roles"],p["old"],p["rate"],p["shared"],flush=True)
    t.seal(t.PROJECTS,dict(protocol=t.digest(t.LOCK),builder=t.digest(Path(__file__)),projects=batch))
