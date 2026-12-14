"""Sealed after protocol, before writing the user requests."""
from pathlib import Path
import trial_approval as t

DATA="""일반 특급 세탁 세탁내역 인수대장 푸른실타래 빨간장화 빗방울길 보름달터 봄냇가 1420
시내 외곽 배송 배달원가 배송보고 잠자리채 가로등길 나뭇잎배 참새둥지 안개숲길 2160
주간 야간 간병 간병금액 활동기록 수선화밭 공작단풍 초록새싹 이른안개 소나기길 5340
동쪽 서쪽 채집 채집수당 연구자료 서리꽃길 까치동산 솔잎무늬 구름연못 겨울자락 347
가족 단체 체험 이용액확인 정산보관 자두나루 가을정원 겨울초원 홍시나무 조약돌숲 273
유리 캔 분리수거 수거보상 환경분석 서쪽노을 고래마을 물의노래 햇빛다리 산들보리 826
주말 평일 빌림 대여규정 대여장부 호두정원 햇살조각 여백의숲 연두지붕 느티언덕 4110
실내 야외 촬영 촬영금액 정산확인 벚꽃뜰길 가을볕길 고양이섬 방울소리 푸른항로 6820
자동 수동 번역 환산결과 작업현황 구리나팔 호박마차 나비정원 우유구름 한낮바다 317
서양 동양 그림 평가합계 작품보관 귤빛하늘 벽돌우물 작은도서관 물빛세상 민들레길 114
평면 입체 인쇄 인쇄금액 인쇄내역 새하얀별 별똥별길 양떼초원 비단잉어 강변꽃밭 372
온라인 현장 강연 강연정산 운영장부 여름안개 겨울호수 산수유길 푸른산맥 해저왕국 9210
일반 냉장 보관 보관항목 입출고표 능소화길 복숭아꽃 나팔장미 가을그늘 모과바람 531
남부 북부 출동 출동보상 정리내역 코스모스밭 노란풍선 물망초길 오솔길끝 감나무숲 3450
유선 무선 점검 점검비목 검사비용 이른하늘 들판우체국 잠든고래 바위계곡 벚꽃향기 4730
기초 심화 실습 강좌계산 수강기록 온누리뜰 연꽃언덕 하늘자락 줄무늬별 나뭇가지 931"""

def configs():
    for i,line in enumerate(DATA.splitlines()):
        a,b,topic,root,shared,x,y,l,m,n,amount=line.split()
        size=3 if i in (0,2,4,7,9,10) else 2
        branches=[[name+"산정",name+"반영"]+[name+s for s in ("확인","소계","전달")[:(i+2*j+1)%4]]
                  for j,name in enumerate([l,m,n][:size])]
        yield dict(uid=f"approval131/{i}",roles=[a+topic,b+topic],labels=[a,b],variant=310+i,
                   names=[x,y],func=root,audit=shared,old=int(amount),rate=i in (0,2,3,4,5,8,10,12,15),
                   shared=[(i+1)%size,(i+1)%size if size==2 else (i+2)%size],branches=[branches,branches])

if __name__=="__main__":
    if not __debug__ or t.protocol()!=t.read(t.LOCK) or t.PROJECTS.exists() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    assert not Path(__file__).with_name("requests_approval.py").exists()
    batch=list(configs())
    assert len(batch)==16
    with t.on_host():
        for i,p in enumerate(batch):
            folder=t.BASE/str(i)
            p["files"]=t.f.build(folder,p)
            print(i+1,p["roles"],p["old"],p["rate"],p["shared"],flush=True)
    t.seal(t.PROJECTS,dict(protocol=t.digest(t.LOCK),builder=t.digest(Path(__file__)),projects=batch))
