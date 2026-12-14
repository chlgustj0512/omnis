"""Fresh requests, written only after locking the projects."""
from pathlib import Path
import trial_separate as t

REQUESTS=[
 (0,370,"사막 완주 때 한 번만 받는 전용 보상 중 320점짜리를 하나만 370점으로 올려 줘."),
 (1,22,"황금 채집에서만 개당 따로 주는 18점을 22점으로 늘려 줘."),
 (1,3000,"국제 발송 시 한 번 부과하는 전용 요금 한 항목만 3000원으로 바꿔 줘."),
 (0,24,"산길 이동 때 한 칸마다 따로 드는 수치를 24로 낮춰 줘. 한 항목만 고쳐 줘."),
 (1,790,"인쇄비 중 처음에 한 번 붙는 850원 항목을 790원으로 내리자. 예약 쪽에만 쓰는 걸 바꿔 줘."),
 (0,52,"한 바퀴마다 따로 주는 점수를 52점으로 올려 줘. 지상 주행에만 쓰는 항목 하나면 돼."),
 (0,340,"알림을 보내기 전에 한 번 기다리는 시간을 조정하고 싶어. 문자 전용 항목 하나를 340으로 줄여 줘."),
 (1,1400,"관람객 한 명당 별도로 더하는 1250원을 1400원으로 올려 줘. 전시에서만 쓰는 것 하나를 골라 줘."),
 (1,980,"새벽 배송은 유지하고 저녁 배송에만 한 번 붙는 930원 항목을 980원으로 올려 줘."),
 (0,75,"직선 구간 통과 때마다 받는 전용 점수 한 곳을 75점으로 바꿔 줘. 곡선 구간은 유지해."),
 (1,155,"수중 훈련은 그대로 두고 공중 훈련에서만 한 번 채워 주는 145를 한 곳만 155로 올려 줘."),
 (0,1350,"현장 접수 전용으로 건당 받는 항목을 1350원으로 낮춰 줘. 우편 접수 금액은 유지해."),
 (0,570,"학교 방문 때 한 번 주는 수당을 조정하자. 억새::노란별값에서 530원을 570원으로 바꿔 줘."),
 (1,40,"노을산::봄꽃값 안에 파랑 연결 한 번당 주는 38점을 40점으로 올려 줘."),
 (1,85,"북부 송신 시작 전에 한 번 기다리는 시간을 달무리::아침이슬값에서 92에서 85로 줄여 줘."),
 (0,2200,"대여 한 건당 붙는 2080원을 열매::흑단값에서 2200원으로 조정해 줘."),
 (None,390,"탐험을 마치면 한 번 주는 360점짜리 전용 보상을 한 지역에서만 390점으로 올려 줘."),
 (None,1650,"제품 한 개를 만들 때마다 따로 드는 1720원을 한 종류에서만 1650원으로 낮춰 줘."),
 (None,450,"통신 시작 때 한 번 기다리는 410을 450으로 늘리자. 한 방향에만 쓰는 항목 한 곳만 고치면 돼."),
 (None,39,"수집 한 개당 별도로 받는 34점을 39점으로 올려 줘. 한 등급에만 적용해.")]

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
