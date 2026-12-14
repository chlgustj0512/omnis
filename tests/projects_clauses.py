"""New sources after the protocol was sealed. The task text is created clausesly."""
from pathlib import Path
import trial_clauses as t

DATA="""옥상 정원 대관 시설정산 집계검토 능선 옥빛 미리내 유채 해국 3260
고속 완행 탑승 마일합 운송대장 송아지 마중물 토끼풀 패랭이 시냇물 195
유리 목재 수리 방문합가 공구정산 길벗 매화잎 청포도 너울빛 벌판 4520
정면 측면 촬영 보정료 자료합계 들판 산호초 도마뱀 휘파람 풀잎 337
창가 복도 좌석 가산비용 발행기록 등대길 이슬비 자두꽃 하늬바람 돛단배 3350
평일 주말 배달 운임합 집하대장 모래알 바위빛 비단길 눈사람 강아지풀 483
서점 문구 주문 포장합 적립정산 새벽길 강물결 노랫말 잣나무 종이배 3190
단체 개별 입장 할인합 발권합계 반딧불 시월빛 섬마을 동백꽃 다래 748
하류 상류 채수 채수합 표본검토 모과나무 새솔 갯바위 무당벌레 벚나무 6290
매장 방문 상담 상담합 일지정산 검은별 달구름 무화과나무 나팔소리 사과꽃 586
동굴 초원 발견 경험합 관측기록 고요빛 이른봄 동산길 파란하늘 땅콩 697
강의 실습 수강 추가적립 출결정산 모퉁이 보랏빛 가을길 첫눈 구슬비 284
오전 심야 보관 신청합 월별합산 청둥오리 맑은날 단풍잎 불가사리 흰여우 5610
청소년 성인 시승 체험단가 체험대조 부채꼴 초록바다 여울목 비둘기 계곡물 749
평지 고원 출발 연료총량 항로검사 푸른숲 물안개 여명빛 강바람 석류 812
여객 화물 선적 합계금액 항구통계 별빛길 붉은꽃 잔디밭 메아리 봉우리 894
관내 관외 출동 소요합 현장기록 청솔모 칠월밤 수선화 능소화 조롱박 3670
가로 세로 배치 칸점수 누적검사 매미소리 흰수염 분수대 흩날림 바위섬 127
나무 돌길 개방 기본적립 지도기록 온누리 들꽃길 고래등 황토길 별사탕 342
직영 제휴 구매 매입합 세금계산 참새떼 장미빛 빗소리 잔별 하늘채 856"""


def configs():
    for i,line in enumerate(DATA.splitlines()):
        a,b,topic,root,shared,x,y,l,m,n,amount=line.split()
        size=3 if i in [0,2,5,7,9,10,17,18] else 2
        # Both packages expose the same names. Some private paths are deeper.
        branches=[[name+"값",name+"계산"]+([name+"합",name+"연결"] if (i+j)%3==0 else [])
                  for j,name in enumerate([l,m,n][:size])]
        yield dict(uid=f"clauses120/{i}",roles=[a+topic,b+topic],labels=[a,b],variant=63+i,
                   names=[x,y],func=root,audit=shared,old=int(amount),rate=i%2==1,
                   shared=[(i//2)%size,(i+1)%size],branches=[branches,branches])


if __name__=="__main__":
    if not __debug__ or t.protocol()!=t.read(t.LOCK) or t.PROJECTS.exists() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    assert not Path(__file__).with_name("requests_clauses.py").exists()
    batch=list(configs())
    assert len(batch)==20
    for i,p in enumerate(batch):
        p["files"]=t.f.build(t.BASE/str(i),p)
        print(i+1,p["roles"],p["old"],p["rate"],p["shared"],flush=True)
    t.seal(t.PROJECTS,dict(protocol=t.digest(t.LOCK),builder=t.digest(Path(__file__)),projects=batch))
