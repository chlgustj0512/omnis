"""New projects after freezing 116. No prompts or answers."""
import trial_reach as t
import reach_fixture as f
from pathlib import Path

ROWS="""산간배송 해안배송 상자비 검표액 이삭 여울 평탄 경유 곁길
서관인쇄 동관인쇄 인쇄값 기준표 다솔 늘봄 유리 구름 들꽃
음원보관 사진보관 보관료 검산표 맑음 파랑 성벽 기둥 빗물
풀밭대여 모래밭대여 시설값 교차값 백합 동백 밀물 풍경 장미
평일촬영 주말촬영 장면값 대조값 한울 바람 낙엽 정원 목재
정문충전 후문충전 충전액 통합표 남빛 자운 여름 가을 겨울
호수운반 숲길운반 운반료 실적액 다래 모래 연필 잉크 수첩
종이검수 필름검수 검사비 집계표 단풍 솔잎 참새 까치 제비
초급신청 중급신청 등록액 산출표 달빛 햇빛 파도 물결 모퉁이
포장주문 매장주문 접수비 조회표 오솔 수풀 회랑 담장 누각
전시관입장 공연장입장 표값 할인표 강물 새벽 지붕 처마 옥상
과일세척 채소세척 세척비 관측표 홍시 청포도 평야 대지 하늘"""

if __name__=="__main__":
    if not __debug__ or t.read(t.LOCK)!=t.protocol() or t.PROJECTS.exists() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    assert not Path(__file__).with_name("requests_reach.py").exists()
    projects=[]
    for i,s in enumerate(ROWS.splitlines()):
        a,b,fn,audit,x,y,*labels=s.split()
        size=3 if i in (2,3,6,7) else 2
        paths=[[z+"값",z+"합"]+([z+"묶음"] if i%4 in (1,3) else []) for z in labels[:size]]
        c=dict(uid=f"reach116/{i}",variant=i+1,roles=[a,b],names=[x,y],func=fn,audit=audit,
               old=260+30*i,rate=i%4 in (0,3),shared=[(i//2)%size,(i+1)%size],branches=[paths,paths])
        c["files"]=f.build(t.BASE/str(i),c)
        projects.append(c)
        print(i+1,c["old"],c["rate"],c["shared"],flush=True)
    t.seal(t.PROJECTS,dict(protocol=t.digest(t.LOCK),builder=t.digest(Path(__file__)),projects=projects))
