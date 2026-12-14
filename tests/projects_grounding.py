"""New sources only, after protocol lock and before natural requests."""
from pathlib import Path
import trial_grounding as t

ROWS="""조조 심야 예매 인당액 검산액 단비 유채 노루 산새 치타
본관 별관 출입 고정액 공통표 토리 다인 나무 들풀 잡초
냉장 냉동 운송 단위액 집계값 소담 새봄 자작 낙우 해송
실내 야외 대관 대관액 조회표 솔비 아람 빙하 암초 수로
일반 특급 등기 낱개액 원본표 이음 하제 겨울 절기 초원
중앙 외곽 보관 설정액 기준치 까치 하람 소리 장막 기와
평면 입체 출력 재료액 측정표 희망 고운 원석 씨앗 물통
오전 오후 이용 기본액 보관표 부엉 달래 햇살 가로 계절
한강 금강 대여 대여액 기준값 호두 와송 장식 그림 벼루
종일 야간 주차 이용액 일람표 도담 이든 남쪽 해변 등대
소형 대형 탁송 운송액 집계표 여명 동백 소라 전복 홍합
성인 아동 접수 상수액 감시표 가람 지음 우편 이슬 해초
옥상 지하 보수 점검액 합산표 수국 적송 고래 구름 책갈피
소극장 대극장 입장 고정값 검토표 수련 대숲 마당 경치 줄기
시내 시외 배달 배달액 연동표 하늬 한솔 터널 솔방울 섬광
기본 특별 증명 발급액 기록값 시온 나래 울타리 버섯 미로
남문 북문 정산 정산액 공식표 금별 은별 연못 단추 무늬
창문 바닥 청소 청소액 별도표 가온 늘품 대나무 온기 태양"""


def configs():
    for i,line in enumerate(ROWS.splitlines()):
        a,b,kind,func,audit,x,y,*names=line.split()
        n=3 if i in (2,5,8,11,14,16) else 2
        branches=[[label+"값",label+"합"]+([label+"정리"] if i%3==1 else []) for label in names[:n]]
        yield dict(uid=f"grounding117/{i}",variant=i+4,roles=[a+kind,b+kind],labels=[a,b],
                   names=[x,y],func=func,audit=audit,old=610+20*i,rate=i%2==0,
                   shared=[(i//2+1)%n,(i//3)%n],branches=[branches,branches])


if __name__=="__main__":
    if not __debug__ or t.read(t.LOCK)!=t.protocol() or t.PROJECTS.exists() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    assert not Path(__file__).with_name("requests_grounding.py").exists()
    rows=list(configs())
    for i,c in enumerate(rows):
        c["files"]=t.f.build(t.BASE/str(i),c)
        print(i+1,c["roles"],c["old"],c["rate"],c["shared"],flush=True)
    t.seal(t.PROJECTS,dict(protocol=t.digest(t.LOCK),builder=t.digest(Path(__file__)),projects=rows))
