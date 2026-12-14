"""New projects created after freezing the trial code."""
from pathlib import Path
import trial_repeat as t

DATA="""연습 본선 참가 경기누적 리그기록 참빗나무 대추야자 강빛길 초승별 저녁뜰 216
정기 일일 보관 보관견적 입고점검 찔레나무 왕겹꽃 수박씨 들풀잎 귤향기 3470
유리 종이 분류 분류합계 반입대장 달팽이집 멧비둘기 부엉이숲 치자꽃 오렌지빛 173
방문 우편 발급 발급비용 문서통계 푸른가지 고운햇살 연분홍빛 꽃차밭 수국길 1380
유선 무선 설치 설치총액 수납대장 달무리길 뻐꾸기집 다홍잎 햇빛샘 연필꽃 4820
오전 오후 강좌 수강합계 출결대조 모과나무 새벽고개 바다노을 잔물결길 이슬비꽃 843
주간 심야 충전 요금산정 기록검토 분홍연못 작은고래 자갈소리 단풍그늘 오디나무 237
단체 개인 입장 입장합계 방문자수 옥수수밭 분꽃동산 달맞이길 햇무리꽃 솔가지길 1920
남부 북부 제설 작업점수 지역집계 버들잎새 푸른사슴 잔디언덕 과수원길 휘파람새 624
단편 장편 출품 접수비용 참여기록 구슬물빛 노을다리 한라봉꽃 안갯길 참꽃나무 3140
현장 원격 교육 교육보상 평가기록 노랑부리 별숲길 금붕어집 소나기빛 들국화잎 432
버스 열차 환승 환승요금 노선확인 잔별무리 반딧불길 흰모래길 그늘나무 귀뚜라미 1150
화물 여객 선적 선적비용 운송기록 자전거길 밀짚모자 돌고래섬 은빛잎새 고운마루 5730
실내 야외 촬영 촬영점수 사진통계 검은고양이 풀잎아침 이슬구슬 새벽기차 은행잎길 362
한글 영문 교정 교정비용 문서대장 솔방울길 홍시나무 여울소리 온새미로 쪽빛마을 705
수동 자동 반납 반납적립 창구집계 들판노을 겨울오리 노란지붕 꽃잎그늘 민들레길 985
국내 해외 등록 등록비용 결제합산 흐린새벽 열매바구니 고운물결 먼바다길 맑은노을 3570
우편 방문 제출 제출단가 수령확인 나뭇잎새 구름바다 푸른참새 낮달빛 물소리길 734
동쪽 서쪽 발굴 발굴점수 탐색기록 바닷바람 들녘소리 돌담아래 대나무길 제비꽃잎 677
일반 특급 수선 수선비용 작업기록 멜론나무 불빛호수 레몬나무 진주모래 옥색물결 258"""

def configs():
    for i,line in enumerate(DATA.splitlines()):
        a,b,topic,root,shared,x,y,l,m,n,amount=line.split()
        size=3 if i in [1,2,4,7,8,11,16,18] else 2
        # Both packages expose the same names. Some private paths are deeper.
        branches=[[name+"기본값",name+"계산"]+[name+s for s in ["집계","전달","세부합"][:(i+j)%4]]
                  for j,name in enumerate([l,m,n][:size])]
        yield dict(uid=f"repeat123/{i}",roles=[a+topic,b+topic],labels=[a,b],variant=175+i,
                   names=[x,y],func=root,audit=shared,old=int(amount),rate=i in [0,2,5,6,8,10,13,14,17,19],
                   shared=[i%size,i%size if size==2 else (i+1)%size],branches=[branches,branches])


if __name__=="__main__":
    if not __debug__ or t.protocol()!=t.read(t.LOCK) or t.PROJECTS.exists() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    assert not Path(__file__).with_name("requests_repeat.py").exists()
    batch=list(configs())
    assert len(batch)==20
    for i,p in enumerate(batch):
        p["files"]=t.f.build(t.BASE/str(i),p)
        print(i+1,p["roles"],p["old"],p["rate"],p["shared"],flush=True)
    t.seal(t.PROJECTS,dict(protocol=t.digest(t.LOCK),builder=t.digest(Path(__file__)),projects=batch))
