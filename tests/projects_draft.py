"""Sealed after protocol, before writing the user requests."""
from pathlib import Path
import trial_draft as t

DATA="""악기 의상 대여 대여비합산 대여요약 은빛등대 바닷가찻집 금잔디바위 겨울갈대 봄풀향기 853 반납완료
왕복 편도 승선 뱃삯계산 항로보고서 무지개골목 보라빛새우 금붕어마루 뭉게들판 갈색다락 18750 발권완료
수채화 판화 인쇄 인쇄료계산 인쇄내역 메밀구름 옥색제비 노을우체통 버들꽃소리 창포오르막 311 출력확정
가족 개인 입장 입장료확정 입장통계 눈꽃종이 여름기적 초승달해변 조개등불 살구노래 13700 예약승인
새벽 오후 수거 수거료산출 수거명세 개나리창가 낙엽종소리 눈꽃마차 모란꽃길 산새우물 7490 수거동의
도시 농촌 모종 모종보조금 사업원장 텃밭마을 단풍장갑 여름산새 분홍버섯 자주달개비 227 검수통과
한식 양식 연회 행사준비금 예약장부 토끼풀항구 별똥별숲 청보리마루 갯버들꽃 양떼산책 68100 행사확정
동쪽 서쪽 보관 보관료정산 보관명세 달맞이들녘 파란갈대 수레국화잎 고요한노을 보리수우산 684 보관승인
과일 채소 선별 선별수당 작업장부 줄무늬참새 밤나무소풍 마당분수 노란달맞이 은색목걸이 316 정산완료
도심 외곽 견인 출동비계산 출동통계 소나기지붕 딸기호수 찔레꽃골목 청포도소풍 유리반딧불 50400 출동승낙
조조 심야 관람 관람경비 영화정산 꽃돛단배 구슬미로 박꽃도서관 민들레고개 돌담단풍 9630 예매성공
달걀 과자 배송 배송할증액 운송결산 수박다락 감귤향기 바람광장 연둣빛지붕 햇살나루 159 인수완료
어린이 어른 체험 실습재료비 체험기록 개울꽃바구니 창문옆찻집 체리돌담 부엉이골목 두루미산책 561 신청승인
국내 해외 송금 송금수수료 수수료집계 흰구름도시 가을숲길 제비꽃골짜기 복숭아나룻배 겨울새둥지 14700 송금확정
유선 무선 설치 설치비합계 설치통계 파도서점 종달새창가 햇무리방석 낙엽열차 은하수정원 32300 설치동의
종이 천 인화 인화단가합산 인화주문장 꼬리별서랍 노루귀마을 소금꽃언덕 시냇물장갑 동쪽하늘 752 인화완료"""

def configs():
    for i,line in enumerate(DATA.splitlines()):
        a,b,topic,root,shared,x,y,l,m,n,amount,condition=line.split()
        size=3 if i in (0,2,4,7,9,10) else 2
        branches=[[name+"산정",name+"반영"]+[name+s for s in ("확인","소계","전달")[:(i+2*j+1)%4]]
                  for j,name in enumerate([l,m,n][:size])]
        yield dict(uid=f"draft136/{i}",roles=[a+topic,b+topic],labels=[a,b],condition=condition,variant=500+i,
                   names=[x,y],func=root,audit=shared,old=int(amount),rate=i in (0,2,5,7,8,11,12,15),
                   shared=[(i+1)%size,(i+1)%size if size==2 else (i+2)%size],branches=[branches,branches])

if __name__=="__main__":
    if not __debug__ or t.protocol()!=t.read(t.LOCK) or t.PROJECTS.exists() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    assert not Path(__file__).with_name("requests_draft.py").exists()
    batch=list(configs())
    assert len(batch)==16
    with t.on_host():
        for i,p in enumerate(batch):
            folder=t.BASE/str(i)
            p["files"]=t.f.build(folder,p)
            print(i+1,p["roles"],p["old"],p["rate"],p["shared"],flush=True)
    t.seal(t.PROJECTS,dict(protocol=t.digest(t.LOCK),builder=t.digest(Path(__file__)),projects=batch))
