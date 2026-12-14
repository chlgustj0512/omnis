"""New projects created after freezing the trial code."""
from pathlib import Path
import trial_condition as t

DATA="""새벽 저녁 대관 대관내역 예약집계 아기수달 푸른자두 얼음호수 초록찻잔 여름마루 1650
어린이 성인 관람 관람요금 발권검토 들꽃이랑 수정계곡 다람쥐굴 가람누리 무지개문 383
북행 남행 출차 출차총액 차량대조 풀씨주머니 거북섬 대나무숲 소금언덕 마을학교 2740
천연 합성 염색 염색비용 주문장부 구름항구 모래시계 비단폭포 노을마당 파인나무 615
해안 내륙 조사 조사보상 운영보고 두더지굴 두루미별 산딸기잎 해님마루 그루터기 374
아동 청소년 수영 등록규정 강습기록 물개바위 황금잔디 흑진주빛 물장구꽃 돌배나무 5210
방문 택배 회수 회수단가 매입감사 북두별빛 과일상자 파란고무 으뜸마을 해바람꽃 832
초급 상급 등반 등반점수 등급장부 호박넝쿨 바다조각 별빛자갈 여우구름 자운영잎 765
초록 보라 광산 채굴누적 도감기록 개울가집 금빛초승 소나무숲 조개껍질 은방울꽃 159
국산 수입 가공 가공단가 제조대장 초록방울 아침이슬 대리석길 하얀산호 호두나무 184
전화 인터넷 접수 접수총액 수납감사 복숭아잎 조각달빛 바람언덕 호수공원 포도잎새 3780
새집 헌집 이사 출동정산 배차확인 도토리별 단풍잎새 잿빛비늘 돌계곡길 그린마루 8460
학급 개인 견학 견학보상 누적기록 연두바다 바람골짜기 구름날개 물가버들 멧돼지굴 486
농촌 도시 출장 출장경비 지점보관 청포도밭 분홍조각 여름소리 아기여우 나팔꽃잎 6150
흑백 컬러 스캔 스캔정산 영수장부 연꽃수면 편백향기 자두나무 무늬소라 여름안개 278
종이 전자 발권 발권금액 매표집계 망고나무 은빛시내 개울풍경 모닥불빛 시골마당 1870"""

def configs():
    for i,line in enumerate(DATA.splitlines()):
        a,b,topic,root,shared,x,y,l,m,n,amount=line.split()
        size=3 if i in [0,3,5,6,8,10] else 2
        # Both packages expose the same names. Some private paths are deeper.
        branches=[[name+"기준치",name+"계산"]+[name+s for s in ["집계","전달","세부합"][:(i+j)%4]]
                  for j,name in enumerate([l,m,n][:size])]
        yield dict(uid=f"condition124/{i}",roles=[a+topic,b+topic],labels=[a,b],variant=240+i,
                   names=[x,y],func=root,audit=shared,old=int(amount),rate=i in [1,3,4,6,8,9,12,14],
                   shared=[i%size,i%size if size==2 else (i+1)%size],branches=[branches,branches])


if __name__=="__main__":
    if not __debug__ or t.protocol()!=t.read(t.LOCK) or t.PROJECTS.exists() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    assert not Path(__file__).with_name("requests_condition.py").exists()
    batch=list(configs())
    assert len(batch)==16
    for i,p in enumerate(batch):
        p["files"]=t.f.build(t.BASE/str(i),p)
        print(i+1,p["roles"],p["old"],p["rate"],p["shared"],flush=True)
    t.seal(t.PROJECTS,dict(protocol=t.digest(t.LOCK),builder=t.digest(Path(__file__)),projects=batch))
