"""Sealed after protocol, before writing the user requests."""
from pathlib import Path
import trial_consent as t

DATA="""가을 봄 전시 전시가산 전시기록 은빛다락 밤별강가 한낮고개 개나리정원 먼바다길 136 관람동의
산지 해안 하역 하역항목 입하보고 새벽이슬 물안개꽃 해송다리 작은연못 은하물결 2710 화주승인
문자 전화 알림 안내요금 알림통계 단풍터널 고운방울 버섯오두막 구름우산 파도유리 58 수신동의
개인 법인 구독 월액계산 배분자료 솔바람길 여우별빛 단풍부채 자작마당 풍경언덕 3940 결제허용
밤 낮 순찰 순찰수당 근무현황 편백그늘 노란바위 맑은여울 흰색등대 물결자국 2410 활동인정
주중 주말 등산 산악보상 활동점검 종달새뜰 여름화단 종이거울 가람정원 반달햇빛 112 참가승인
일반 우등 승차 승차요금 탑승대장 이른호수 소라껍질 물방울숲 살구마을 대숲정자 5120 탑승확인
실내 야외 공연 공연정산 장부합계 붉은소나무 분홍마당 은빛옹달샘 노란노을 봄바람길 849 공연동의
동쪽 서쪽 양식 출하원가 출하통계 조약돌항구 작은버들 바닷물결 조개울림 푸른다리 466 출하승인
국산 수입 조립 조립수당 부품조회 피리소리 다람쥐길 들판햇살 오월의뜰 아침서리 3060 작업확인
반일 종일 견습 지급액산출 견습정산 모래달빛 여울목길 이슬고개 미루동산 눈빛유리 6670 근무인정
일반 특별 배식 식사비목 납품집계 풀잎바람 강변노을 눈사람숲 밤나무뜰 들국화길 154 배식확인
내륙 도서 회수 회수규정 반출기록 초롱꽃밭 해안산책 대숲바람 온새미로 아침그늘 785 회수동의
짧은 긴 녹음 녹음원가 수록대장 아카시아길 강아지풀 소금바람 가을바다 구슬방울 2220 녹음동의
오전 오후 발권 창구비용 판매기록 아침수풀 종이학길 언덕별장 솔잎나무 수풀창가 1430 결제승인
어린이 성인 도시락 도시락정산 공급기록 하얀물결 연두비늘 분수마당 바람개비길 호박꽃밭 486 신청확인"""

def configs():
    for i,line in enumerate(DATA.splitlines()):
        a,b,topic,root,shared,x,y,l,m,n,amount,condition=line.split()
        size=3 if i in (0,2,5,6,8,11) else 2
        branches=[[name+"산정",name+"반영"]+[name+s for s in ("확인","소계","전달")[:(i+2*j+1)%4]]
                  for j,name in enumerate([l,m,n][:size])]
        yield dict(uid=f"consent133/{i}",roles=[a+topic,b+topic],labels=[a,b],condition=condition,variant=364+i,
                   names=[x,y],func=root,audit=shared,old=int(amount),rate=i in (0,2,5,7,8,11,12,15),
                   shared=[(i+1)%size,(i+1)%size if size==2 else (i+2)%size],branches=[branches,branches])

if __name__=="__main__":
    if not __debug__ or t.protocol()!=t.read(t.LOCK) or t.PROJECTS.exists() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    assert not Path(__file__).with_name("requests_consent.py").exists()
    batch=list(configs())
    assert len(batch)==16
    with t.on_host():
        for i,p in enumerate(batch):
            folder=t.BASE/str(i)
            p["files"]=t.f.build(folder,p)
            print(i+1,p["roles"],p["old"],p["rate"],p["shared"],flush=True)
    t.seal(t.PROJECTS,dict(protocol=t.digest(t.LOCK),builder=t.digest(Path(__file__)),projects=batch))
