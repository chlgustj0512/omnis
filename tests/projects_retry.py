"""Sealed after protocol, before writing the user requests."""
from pathlib import Path
import trial_retry as t

DATA="""수동 자동 포장 포장추가금 포장원장 유자나룻배 석류화단 귀뚜라미길 피아노건반 단풍엽서 174 포장요청
성수기 비수기 체험 체험기본액 체험결산 튤립가로수 망고다락 옥색산호 겨울비늘 소라고둥 4580 참여허가
유리 종이 재활용 자원환급 자원연보 고요한숲길 노을꽃길 바람탑길 패랭이동산 양털들판 63 검수통과
동부 서부 방문 방문비합산 방문정산서 장구소리 우유빙수 산수유마당 동백온실 비누그림 7150 방문확정
방문 택배 수선 수선기본료 수선장부 능소화계단 둥근거울 부채꼴등대 진달래화분 등꽃누각 2580 수선승인
새벽 저녁 배송 배달가산액 배송손익 방울나비 달걀바위 이끼계곡 푸른바람개비 복숭아과수원 319 인수확정
단체 개인 투어 투어접수액 투어현황 라일락언덕 안갯빛다리 나무연필 귀리이삭 별빛등불 5310 예약승낙
저온 상온 보관 창고부과액 물류기록 남쪽풍차 서쪽모닥불 상록바람 담쟁이창가 조각단추 581 입고허가
흑백 컬러 인쇄 인쇄단가액 인쇄결산 호두공방 구리단지 산새깃털 뻐꾸기시계 대나무계단 84 인쇄확정
소형 대형 가구 가구운송비 가구운송장 황금모래톱 코스모스들판 쇠구슬놀이 유리종탑 단호박산장 9870 운송확인
온라인 현장 통역 통역기본액 통역배정표 나비풍경 달구지길 분홍벚나무 초승달마루 겨울빗방울 32800 통역완료
일반 긴급 현상 필름가산액 필름정산 박하나무 돌담쟁이 도토리화단 은하수노래 햇살찻집 342 현상허용
단기 장기 대여 장비부과금 장비기록부 유채꽃항구 루비나팔 감귤초원 솜털나무 양떼구름길 963 대여확정
실습 이론 강의 강의준비금 강사기록 귤빛등불 보리참새 강물거울 꿀벌오솔길 튤립정거장 6890 출석확인
유료 무료 관람 관람지원금 전시결산서 파란등불 오렌지소나기 느릅나무길 담비오두막 금빛파도 1830 입장인정
북쪽 남쪽 수거 자원가산액 수거현황 나뭇잎편지 민들레성곽 별꽃방울 산딸기산책길 굴뚝새집 529 수거인정"""

def configs():
    for i,line in enumerate(DATA.splitlines()):
        a,b,topic,root,shared,x,y,l,m,n,amount,condition=line.split()
        size=3 if i in (1,3,4,7,9,10) else 2
        branches=[[name+"산정",name+"반영"]+[name+s for s in ("확인","소계","전달")[:(i+2*j+1)%4]]
                  for j,name in enumerate([l,m,n][:size])]
        yield dict(uid=f"retry134/{i}",roles=[a+topic,b+topic],labels=[a,b],condition=condition,variant=400+i,
                   names=[x,y],func=root,audit=shared,old=int(amount),rate=i in (0,2,5,7,8,11,12,15),
                   shared=[(i+1)%size,(i+1)%size if size==2 else (i+2)%size],branches=[branches,branches])

if __name__=="__main__":
    if not __debug__ or t.protocol()!=t.read(t.LOCK) or t.PROJECTS.exists() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    assert not Path(__file__).with_name("requests_retry.py").exists()
    batch=list(configs())
    assert len(batch)==16
    with t.on_host():
        for i,p in enumerate(batch):
            folder=t.BASE/str(i)
            p["files"]=t.f.build(folder,p)
            print(i+1,p["roles"],p["old"],p["rate"],p["shared"],flush=True)
    t.seal(t.PROJECTS,dict(protocol=t.digest(t.LOCK),builder=t.digest(Path(__file__)),projects=batch))
