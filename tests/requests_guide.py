"""Natural requests authored after the projects were fixed."""
from pathlib import Path
import trial_guide as t

REQUESTS=[
 (1,1200,"별채 투숙 때만 한 번 붙는 1140원짜리 항목이 있어. 그중 공용이 아닌 한 곳을 1200원으로 올려 줘."),
 (0,1100,"성수기 출항에만 따로 받는 승객 한 명당 추가 금액을 1170원에서 1100원으로 내려 줘."),
 (1,1350,"운동장 개방 때 전용 기본료 한 항목만 1350원으로 바꿔 줘."),
 (0,1250,"자필 청첩장 한 장당 따로 책정한 1230원 항목 하나만 1250원으로 조정해 줘."),
 (1,1210,"검품비를 정리하고 있어. 수입 검품 전용으로 한 번 붙는 항목을 1260원에서 1210원으로 수정해."),
 (0,1400,"식사 한 끼에 따로 붙는 1290원을 1400원으로 올려야 해. 구내 쪽 전용 항목 한 곳만 변경해 줘."),
 (0,1300,"예매할 때 한 번 받는 금액 중 좌석 공연에만 따로 붙는 한 항목을 1320원에서 1300원으로 내려 줘."),
 (1,1420,"예약 한 건당 따로 받는 돈을 손봐야 해. 정비 전용인 항목만 1420원으로 올려 줘."),
 (1,1480,"딸기는 유지하고 포도 수확 때만 한 번 내는 1380원 항목 한 곳을 1480원으로 올려 줘."),
 (0,1300,"도보 진입할 때 한 사람당 내는 전용 요금을 1410원에서 1300원으로 낮춰 줘. 차량은 그대로 두고."),
 (0,1600,"무선은 손대지 말고 유선 연결에만 청구하는 기본 비용 1440원을 1600원으로 수정해 줘."),
 (1,1450,"개인 등록 시 인당 책정한 1470원짜리 전용 항목 하나만 1450원으로 바꿔. 가족 등록은 유지해."),
 (0,1580,"수달::두루미값 안에 적혀 있는 신청 기본료 1500원을 1580원으로 조정해 줘."),
 (1,1500,"어촌 체험의 인당 단가를 바꾸자. 배꽃::양초값 함수에서 1530원을 1500원으로 고쳐 줘."),
 (1,1660,"잡지 구독료에서 한 번만 청구하는 종이::방울값 쪽의 1560원을 1660원으로 올려 줘."),
 (0,1490,"레몬::물레값에서 승객 한 명당 1590원 받던 걸 1490원으로 내려 줘."),
 (None,1700,"도색할 때 한 번 붙는 전용 항목 중 한 곳만 1620원에서 1700원으로 올려 줘. 한 색에만 적용할 거야."),
 (None,1600,"촬영 한 장당 따로 매기는 1650원을 한 종류에서만 1600원으로 내리고 싶어."),
 (None,1780,"환승할 때 한 번만 받는 1680원짜리 전용 항목을 1780원으로 고쳐 줘. 두 교통수단 중 한쪽만."),
 (None,1800,"여행 인원 한 명당 추가로 내는 전용 단가가 1710원인데, 한쪽에서만 1800원으로 올려 줘.")]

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
