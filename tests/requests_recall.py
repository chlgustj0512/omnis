"""Written after the unseen packages were generated and sealed."""
from pathlib import Path
import trial_recall as t

REQUESTS=[
 (1,2700,"별관 견학을 신청할 때 한 번 받는 2540원짜리 전용 요금 하나만 2700원으로 올려 줘."),
 (0,350,"낮잠 돌봄 쪽에서만 아이 한 명당 더 주는 금액을 350원으로 늘려 줘."),
 (1,450,"자전거 완주에만 한 번 더 주는 보너스 489점을 450점으로 낮춰 줘."),
 (0,620,"내륙 집하에서만 상자마다 더 내는 항목 하나를 620원으로 내려 줘."),
 (1,2750,"승차할 때 한 번 더 내는 금액을 2750원으로 올려 줘. 입석 전용 항목이야."),
 (0,510,"킬로당 추가 보상 중 하나를 466원에서 510원으로 바꿔 줘. 종이 수거에만 쓰는 항목으로."),
 (1,350,"탐험을 마치면 한 번만 주는 점수 하나를 350점으로 올려 줘. 서쪽 탐험 전용이야."),
 (0,790,"한 칸 이동할 때 더 쓰는 에너지를 824에서 790으로 줄여 줘. 근거리 이동에만 쓰이는 부분이야."),
 (0,700,"아침 비행은 그대로 두고 노을 비행에만 한 번 더 쓰는 연료 739를 700으로 낮춰 줘."),
 (1,580,"찻잎 포장 한 봉당 별도 보상 하나를 580원으로 올려 줘. 원두 포장은 유지해 줘."),
 (1,480,"낚시 발견 점수는 유지하고 채집 발견에만 한 번 주는 전용 항목 하나를 418점에서 480점으로 늘려 줘."),
 (0,365,"기관 납품 한 개당 추가 금액을 365원으로 바꿔 줘. 개인 납품은 건드리지 말고."),
 (0,5900,"강당 행사에 한 번 받는 요금을 소낙비::나무사다리기준에서 5620원에서 5900원으로 올려 줘."),
 (1,445,"일반 탑승 때 인당 주는 추가 포인트를 눈결정::고운들기준에서 445점으로 바꿔 줘."),
 (1,850,"등대섬::별사탕길기준에서 무료 체험 한 번에 주는 829점을 850점으로 조정해 줘."),
 (0,440,"얼음꽃::봄소풍기준 쪽 우유 배달 한 병당 받는 추가 비용을 440원으로 내려 줘."),
 (None,6700,"점검을 시작할 때 한 번 받는 비용 중 6430원인 항목 하나만 6700원으로 올려 줘. 한 장소에만 적용해 줘."),
 (None,545,"신속 인화에만 적용되도록 나비구름::복숭아밭기준에서 사진 한 장당 567원을 545원으로 낮춰 줘."),
 (None,7950,"장기 임대 항목 하나를 7950원으로 올리자는 건 취소야. 어느 계약을 바꿀지 아직 정하지 않았어."),
 (None,280,"운임표를 변경할 때 서선 운행 한 번당 245원을 280원으로 올려 줘. 운임표 변경 시점은 미정이야.")]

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
