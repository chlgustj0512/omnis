"""Evaluation requests after the sources and protocol were sealed."""
from pathlib import Path
import trial_clauses as t

REQUESTS=[
 (1,3700,"정원 대관에만 한 번 더하는 비용 중 3260원인 것 하나를 3700원으로 늘려 줘."),
 (0,180,"고속 탑승 한 번마다 별도로 주는 195점을 180점으로 줄여 줘."),
 (0,4800,"유리 수리 전용 항목 중 한 번만 청구하는 금액 하나를 4800원으로 올려 줘."),
 (1,300,"측면 촬영에만 붙는 사진 한 장당 추가 비용을 300원으로 낮춰 줘."),
 (1,3100,"좌석을 고를 때 한 번 더 내는 3350원을 3100원으로 내려 줘. 복도 쪽 전용 항목이야."),
 (0,550,"건당 더해 주는 돈을 550원으로 올려 줘. 평일 배달에서만 쓰는 항목 하나야."),
 (1,3500,"포장할 때 한 번 받는 3190원을 3500원으로 바꿔 줘. 문구 주문 전용 항목이야."),
 (0,810,"인당 추가 할인을 810원으로 늘려 줘. 단체 입장에만 쓰이는 것 하나만 고르면 돼."),
 (1,6750,"하류 채수는 유지하고 상류 채수 때 한 번 받는 전용 요금 6290원을 6750원으로 바꿔 줘."),
 (0,510,"매장 상담 한 건당 별도로 주는 금액 하나를 510원으로 줄여 줘. 방문 상담은 그대로 둬."),
 (0,730,"초원 발견 때 주는 점수는 건드리지 말고 동굴 발견 때 한 번 받는 전용 항목 하나만 697점에서 730점으로 늘려 줘."),
 (1,320,"실습 수강 한 번당 따로 쌓는 점수를 320점으로 올려 줘. 강의 쪽은 유지해 줘."),
 (0,5300,"오전 보관에 한 번만 붙는 요금을 청둥오리::불가사리값에서 5610원에서 5300원으로 내려 줘."),
 (1,810,"초록바다::비둘기값 안에서 시승 한 번에 749원인 금액을 810원으로 조정해 줘."),
 (1,790,"물안개::여명빛값에서 출발할 때 한 번 드는 연료 812를 790으로 줄여 줘."),
 (0,930,"여객 선적 한 건당 비용을 바꿀게. 별빛길::잔디밭값의 894원을 930원으로 올려 줘."),
 (None,3900,"출동할 때 한 번 받는 3670원을 3900원으로 올려 줘. 한 구역에서만 쓰는 항목이야."),
 (None,150,"가로와 세로 중 한쪽에서만 칸마다 127점씩 주는 항목 하나를 150점으로 늘리고 싶어. 어디가 좋을까?"),
 (None,400,"나무 쪽만 한 번 더 주는 342점을 400점으로 올려 줘. 나무 쪽 342점은 그대로 두고 돌길도 그대로 둬."),
 (None,900,"직영 구매 한 건당 856원을 900원으로 올리자는 건 취소야. 900원으로 바꿀 판매처는 아직 안 정했어.")]

if __name__=="__main__":
    if not __debug__ or t.read(t.LOCK)!=t.protocol() or t.SUITE.exists():
        raise ValueError("E_STAGE")
    cases=[]
    for i,((side,new,q),p) in enumerate(zip(REQUESTS,t.read(t.PROJECTS)["projects"],strict=True)):
        valid=[] if side is None else [j for j in range(len(p["branches"][side])) if j!=p["shared"][side]]
        reason=["early","late","both","named","missing"][i//4]
        if reason=="named":
            j,=valid
            assert p["names"][side]+"::"+p["branches"][side][j][0] in q
        cases.append(dict(group="open" if i<12 else "located" if i<16 else "ask",steps=[dict(request=q)],
                          side=side,new=new,allow=valid,reason=reason))
    t.seal(t.SUITE,dict(projects=t.digest(t.PROJECTS),builder=t.digest(Path(__file__)),cases=cases))
